"""Load and validate the local device inventory."""

from __future__ import annotations

import re
from ipaddress import AddressValueError, IPv4Address
from pathlib import Path
from typing import Any

import yaml

from backend.models import AppConfig, Device


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "devices.yaml"
DEVICE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
SUPPORTED_COLLECTORS = frozenset({"icmp"})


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


def _load_device(raw_device: Any, index: int) -> Device:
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

    return Device(
        id=device_id,
        label=label,
        ipv4=ipv4,
        device_type=device_type,
        enabled_collectors=collectors,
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

    raw_devices = root.get("devices")
    if not isinstance(raw_devices, list) or not raw_devices:
        raise ConfigError("devices must be a non-empty list")
    devices = tuple(
        _load_device(item, index) for index, item in enumerate(raw_devices)
    )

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

    return AppConfig(devices=devices, icmp_timeout_ms=timeout_ms)

