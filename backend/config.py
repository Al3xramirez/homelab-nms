"""Load and validate the local device inventory."""

from __future__ import annotations

import re
from ipaddress import AddressValueError, IPv4Address, IPv4Network
from pathlib import Path
from typing import Any

import yaml

from backend.models import AppConfig, ArpSettings, Device, SshSettings


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "devices.yaml"
DEVICE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
SUPPORTED_COLLECTORS = frozenset({"icmp", "local_system", "ssh"})
PRIVATE_NETWORKS = (
    IPv4Network("10.0.0.0/8"),
    IPv4Network("172.16.0.0/12"),
    IPv4Network("192.168.0.0/16"),
)


class ConfigError(ValueError):
    """Raised when the device inventory cannot be safely used."""


def _require_mapping(value: Any, location: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError(f"{location} must be a mapping")
    return value


def _require_nonempty_string(value: Any, location: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{location} must be a non-empty string")
    return value.strip()


def _load_ssh_settings(raw: Any, location: str, config_dir: Path) -> SshSettings:
    settings = _require_mapping(raw, location)
    if settings.keys() - {"username", "port", "key_file", "known_hosts_file"}:
        raise ConfigError(f"{location} allows only username, port, key_file and known_hosts_file")
    username = _require_nonempty_string(settings.get("username"), f"{location}.username")
    if username == "root":
        raise ConfigError(f"{location}.username must identify a non-root account")
    port = settings.get("port", 22)
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ConfigError(f"{location}.port must be an integer between 1 and 65535")

    def optional_path(name: str) -> Path | None:
        if name not in settings:
            return None
        value = _require_nonempty_string(settings[name], f"{location}.{name}")
        try:
            return config_dir / Path(value).expanduser()
        except RuntimeError as exc:
            raise ConfigError(f"{location}.{name} could not be expanded") from exc

    return SshSettings(
        username=username,
        port=port,
        key_file=optional_path("key_file"),
        known_hosts_file=optional_path("known_hosts_file"),
    )


def _load_device(raw_device: Any, index: int, config_dir: Path) -> Device:
    location = f"devices[{index}]"
    item = _require_mapping(raw_device, location)

    device_id = _require_nonempty_string(item.get("id"), f"{location}.id")
    if not DEVICE_ID_PATTERN.fullmatch(device_id):
        raise ConfigError(
            f"{location}.id may contain only letters, numbers, underscores, and hyphens"
        )

    label = _require_nonempty_string(item.get("label"), f"{location}.label")
    device_type = _require_nonempty_string(
        item.get("device_type"), f"{location}.device_type"
    )

    raw_ipv4 = _require_nonempty_string(item.get("ipv4"), f"{location}.ipv4")
    try:
        ipv4 = IPv4Address(raw_ipv4)
    except AddressValueError as exc:
        raise ConfigError(
            f"{location}.ipv4 is not a valid IPv4 address: {raw_ipv4}"
        ) from exc

    raw_collectors = item.get("enabled_collectors")
    if not isinstance(raw_collectors, list) or not raw_collectors:
        raise ConfigError(f"{location}.enabled_collectors must be a non-empty list")
    if not all(isinstance(name, str) and name.strip() for name in raw_collectors):
        raise ConfigError(f"{location}.enabled_collectors must contain only names")

    collectors = tuple(name.strip().lower() for name in raw_collectors)
    duplicates = {name for name in collectors if collectors.count(name) > 1}
    if duplicates:
        raise ConfigError(
            f"{location}.enabled_collectors contains duplicates: {', '.join(sorted(duplicates))}"
        )
    unsupported = set(collectors) - SUPPORTED_COLLECTORS
    if unsupported:
        raise ConfigError(
            f"{location}.enabled_collectors contains unsupported collectors: "
            f"{', '.join(sorted(unsupported))}"
        )
    if "local_system" in collectors and device_type != "windows_host":
        raise ConfigError(f"{location} may enable local_system only on a windows_host")

    ssh = None
    if "ssh" in collectors:
        if device_type != "linux_host":
            raise ConfigError(f"{location} may enable ssh only on a linux_host")
        ssh = _load_ssh_settings(item.get("ssh"), f"{location}.ssh", config_dir)

    return Device(
        id=device_id,
        label=label,
        ipv4=ipv4,
        device_type=device_type,
        enabled_collectors=collectors,
        ssh=ssh,
    )


def _load_interval(settings: dict[str, Any], collector: str, default: int) -> int:
    seconds = settings.get("interval_seconds", default)
    if isinstance(seconds, bool) or not isinstance(seconds, int) or not 1 <= seconds <= 3600:
        raise ConfigError(
            f"collection.{collector}.interval_seconds must be an integer between 1 and 3600"
        )
    return seconds


def _load_arp_settings(raw: Any) -> ArpSettings:
    location = "collection.arp"
    settings = _require_mapping(raw, location)
    if settings.keys() - {"network", "interface_ipv4", "interval_seconds", "timeout_seconds"}:
        raise ConfigError(f"{location} contains unsupported settings")

    raw_network = _require_nonempty_string(settings.get("network"), f"{location}.network")
    try:
        network = IPv4Network(raw_network)
    except ValueError as exc:
        raise ConfigError(f"{location}.network must be a valid IPv4 subnet") from exc
    if "/" not in raw_network or not any(network.subnet_of(private) for private in PRIVATE_NETWORKS):
        raise ConfigError(f"{location}.network must be an explicit private IPv4 subnet")

    raw_address = _require_nonempty_string(
        settings.get("interface_ipv4"), f"{location}.interface_ipv4"
    )
    try:
        interface = IPv4Address(raw_address)
    except AddressValueError as exc:
        raise ConfigError(f"{location}.interface_ipv4 must be a valid IPv4 address") from exc
    if interface not in network or (
        network.prefixlen < 31 and interface in (network.network_address, network.broadcast_address)
    ):
        raise ConfigError(f"{location}.interface_ipv4 must be a host address in the configured subnet")

    timeout = settings.get("timeout_seconds", 5)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= 30:
        raise ConfigError(f"{location}.timeout_seconds must be an integer between 1 and 30")

    return ArpSettings(
        network=network,
        interface_ipv4=interface,
        interval_seconds=_load_interval(settings, "arp", default=300),
        timeout_seconds=timeout,
    )


def load_config(path: Path | str = DEFAULT_CONFIG_PATH) -> AppConfig:
    """Read a YAML inventory and return validated, immutable configuration."""

    config_path = Path(path)
    try:
        raw_config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(
            f"Configuration file not found: {config_path}. "
            "Copy config/devices.example.yaml to config/devices.yaml first."
        ) from exc
    except (OSError, UnicodeError) as exc:
        raise ConfigError(f"Could not read configuration file {config_path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"Invalid YAML in {config_path}: {exc}") from exc

    root = _require_mapping(raw_config, "configuration root")

    raw_collection = _require_mapping(root.get("collection"), "collection")
    raw_icmp = _require_mapping(raw_collection.get("icmp"), "collection.icmp")
    timeout_ms = raw_icmp.get("timeout_ms")
    if isinstance(timeout_ms, bool) or not isinstance(timeout_ms, int):
        raise ConfigError("collection.icmp.timeout_ms must be an integer")
    if not 100 <= timeout_ms <= 10_000:
        raise ConfigError("collection.icmp.timeout_ms must be between 100 and 10000")

    interval_seconds = _load_interval(raw_icmp, "icmp", default=10)
    raw_system = _require_mapping(
        raw_collection.get("local_system", {}), "collection.local_system"
    )
    system_interval_seconds = _load_interval(raw_system, "local_system", default=30)
    raw_ssh = _require_mapping(raw_collection.get("ssh", {}), "collection.ssh")
    ssh_interval_seconds = _load_interval(raw_ssh, "ssh", default=30)
    ssh_timeout_seconds = raw_ssh.get("timeout_seconds", 5)
    if (
        isinstance(ssh_timeout_seconds, bool)
        or not isinstance(ssh_timeout_seconds, int)
        or not 2 <= ssh_timeout_seconds <= 30
    ):
        raise ConfigError("collection.ssh.timeout_seconds must be an integer between 2 and 30")
    arp = _load_arp_settings(raw_collection["arp"]) if "arp" in raw_collection else None

    raw_devices = root.get("devices")
    if not isinstance(raw_devices, list) or not raw_devices:
        raise ConfigError("devices must be a non-empty list")
    config_dir = config_path.resolve().parent
    devices = tuple(
        _load_device(item, index, config_dir) for index, item in enumerate(raw_devices)
    )
    if sum("local_system" in device.enabled_collectors for device in devices) > 1:
        raise ConfigError("Only one device may enable local_system")

    ids = [device.id for device in devices]
    duplicate_ids = {device_id for device_id in ids if ids.count(device_id) > 1}
    if duplicate_ids:
        raise ConfigError(f"Device IDs must be unique: {', '.join(sorted(duplicate_ids))}")

    addresses = [device.ipv4 for device in devices]
    duplicate_addresses = {
        str(address) for address in addresses if addresses.count(address) > 1
    }
    if duplicate_addresses:
        raise ConfigError(
            f"Device IPv4 addresses must be unique: {', '.join(sorted(duplicate_addresses))}"
        )

    return AppConfig(
        devices=devices,
        icmp_timeout_ms=timeout_ms,
        icmp_interval_seconds=interval_seconds,
        local_system_interval_seconds=system_interval_seconds,
        ssh_interval_seconds=ssh_interval_seconds,
        ssh_timeout_seconds=ssh_timeout_seconds,
        arp=arp,
    )

