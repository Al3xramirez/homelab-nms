from ipaddress import IPv4Address, IPv4Network
from pathlib import Path

import pytest
import yaml

from backend.config import ConfigError, PROJECT_ROOT, load_config


def test_example_inventory_loads_four_documented_devices() -> None:
    config = load_config(PROJECT_ROOT / "config" / "devices.example.yaml")

    assert [device.id for device in config.devices] == [
        "RTR-01",
        "SW-01",
        "PC-01",
        "NAS-01",
    ]
    assert config.icmp_timeout_ms == 1000
    assert config.icmp_interval_seconds == 10
    assert config.local_system_interval_seconds == 30
    assert config.arp is None
    assert all("icmp" in device.enabled_collectors for device in config.devices)
    assert [
        device.id for device in config.devices if "local_system" in device.enabled_collectors
    ] == ["PC-01"]


def test_invalid_ipv4_is_rejected(tmp_path: Path) -> None:
    config_file = tmp_path / "devices.yaml"
    config_file.write_text(
        """
collection:
  icmp:
    timeout_ms: 1000
devices:
  - id: BAD-01
    label: Invalid target
    ipv4: 999.1.1.1
    device_type: test
    enabled_collectors: [icmp]
""",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="not a valid IPv4 address"):
        load_config(config_file)


def test_duplicate_device_ids_are_rejected(tmp_path: Path) -> None:
    config_file = tmp_path / "devices.yaml"
    config_file.write_text(
        """
collection:
  icmp:
    timeout_ms: 1000
devices:
  - id: SAME-01
    label: First target
    ipv4: 192.0.2.1
    device_type: test
    enabled_collectors: [icmp]
  - id: SAME-01
    label: Second target
    ipv4: 192.0.2.2
    device_type: test
    enabled_collectors: [icmp]
""",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="Device IDs must be unique"):
        load_config(config_file)


def test_missing_config_has_actionable_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="Copy config/devices.example.yaml"):
        load_config(tmp_path / "missing.yaml")


def test_invalid_timeout_is_rejected(tmp_path: Path) -> None:
    config_file = tmp_path / "devices.yaml"
    config_file.write_text(
        """
collection:
  icmp:
    timeout_ms: 0
devices:
  - id: TEST-01
    label: Test target
    ipv4: 192.0.2.1
    device_type: test
    enabled_collectors: [icmp]
""",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="must be between 100 and 10000"):
        load_config(config_file)


@pytest.fixture
def raw_config() -> dict:
    example = PROJECT_ROOT / "config" / "devices.example.yaml"
    return yaml.safe_load(example.read_text(encoding="utf-8"))


def test_existing_inventory_defaults_to_ten_second_interval(
    tmp_path: Path, raw_config: dict
) -> None:
    del raw_config["collection"]["icmp"]["interval_seconds"]
    del raw_config["collection"]["local_system"]
    raw_config["devices"][2]["enabled_collectors"].remove("local_system")
    config_file = tmp_path / "devices.yaml"
    config_file.write_text(yaml.safe_dump(raw_config), encoding="utf-8")

    config = load_config(config_file)
    assert config.icmp_interval_seconds == 10
    assert config.local_system_interval_seconds == 30
    assert all("local_system" not in device.enabled_collectors for device in config.devices)


@pytest.mark.parametrize("interval", [0, True, "5"])
def test_invalid_polling_interval_is_rejected(
    tmp_path: Path, raw_config: dict, interval: object
) -> None:
    raw_config["collection"]["icmp"]["interval_seconds"] = interval
    config_file = tmp_path / "devices.yaml"
    config_file.write_text(yaml.safe_dump(raw_config), encoding="utf-8")

    with pytest.raises(ConfigError, match="collection.icmp.interval_seconds"):
        load_config(config_file)


def test_local_system_cannot_be_enabled_for_a_router(tmp_path: Path, raw_config: dict) -> None:
    raw_config["devices"][0]["enabled_collectors"].append("local_system")
    config_file = tmp_path / "devices.yaml"
    config_file.write_text(yaml.safe_dump(raw_config), encoding="utf-8")

    with pytest.raises(ConfigError, match="local_system only on a windows_host"):
        load_config(config_file)


def test_local_system_can_only_be_enabled_for_one_host(
    tmp_path: Path, raw_config: dict
) -> None:
    other_host = raw_config["devices"][2] | {"id": "OTHER-PC", "ipv4": "192.0.2.1"}
    raw_config["devices"].append(other_host)
    config_file = tmp_path / "devices.yaml"
    config_file.write_text(yaml.safe_dump(raw_config), encoding="utf-8")

    with pytest.raises(ConfigError, match="Only one device may enable local_system"):
        load_config(config_file)


def test_invalid_local_system_interval_is_rejected(tmp_path: Path, raw_config: dict) -> None:
    raw_config["collection"]["local_system"]["interval_seconds"] = False
    config_file = tmp_path / "devices.yaml"
    config_file.write_text(yaml.safe_dump(raw_config), encoding="utf-8")

    with pytest.raises(ConfigError, match="collection.local_system.interval_seconds"):
        load_config(config_file)


def test_loads_optional_ssh_settings(tmp_path: Path, raw_config: dict) -> None:
    nas = raw_config["devices"][3]
    nas["enabled_collectors"].append("ssh")
    nas["ssh"] = {
        "username": "monitor",
        "port": 2222,
        "key_file": "identity",
        "known_hosts_file": "trusted",
    }
    config_file = tmp_path / "devices.yaml"
    config_file.write_text(yaml.safe_dump(raw_config), encoding="utf-8")

    config = load_config(config_file)
    assert config.ssh_interval_seconds == 30
    assert config.ssh_timeout_seconds == 5
    settings = config.devices[3].ssh
    assert settings is not None
    assert settings.username == "monitor"
    assert settings.port == 2222
    assert settings.key_file == tmp_path / "identity"
    assert settings.known_hosts_file == tmp_path / "trusted"
    assert all(device.ssh is None for device in config.devices[:3])


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        (None, "ssh must be a mapping"),
        ({"username": "root"}, "non-root account"),
        ({"username": "monitor", "port": True}, "ssh.port must be an integer"),
        ({"username": "monitor", "password": "placeholder"}, "ssh allows only"),
    ],
)
def test_rejects_invalid_ssh_settings(
    tmp_path: Path, raw_config: dict, settings: object, message: str
) -> None:
    nas = raw_config["devices"][3]
    nas["enabled_collectors"].append("ssh")
    nas["ssh"] = settings
    config_file = tmp_path / "devices.yaml"
    config_file.write_text(yaml.safe_dump(raw_config), encoding="utf-8")

    with pytest.raises(ConfigError, match=message):
        load_config(config_file)


def test_loads_explicit_private_arp_scope(tmp_path: Path, raw_config: dict) -> None:
    raw_config["collection"]["arp"] = {
        "network": "192.168.1.0/24",
        "interface_ipv4": "192.168.1.241",
    }
    config_file = tmp_path / "devices.yaml"
    config_file.write_text(yaml.safe_dump(raw_config), encoding="utf-8")

    settings = load_config(config_file).arp

    assert settings is not None
    assert settings.interface_ipv4 == IPv4Address("192.168.1.241")
    assert settings.network == IPv4Network("192.168.1.0/24")
    assert settings.interval_seconds == 300
    assert settings.timeout_seconds == 5


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"network": "8.8.8.0/24"}, "network must be an explicit private IPv4 subnet"),
        ({"network": "192.168.1.1/24"}, "network must be a valid IPv4 subnet"),
        ({"interface_ipv4": "192.168.2.241"}, "interface_ipv4 must be a host address"),
        ({"interface_ipv4": "192.168.1.255"}, "interface_ipv4 must be a host address"),
        ({"interval_seconds": 0}, "collection.arp.interval_seconds"),
        ({"timeout_seconds": True}, "collection.arp.timeout_seconds"),
    ],
)
def test_rejects_invalid_arp_scope(
    tmp_path: Path, raw_config: dict, overrides: dict, message: str
) -> None:
    raw_config["collection"]["arp"] = {
        "network": "192.168.1.0/24",
        "interface_ipv4": "192.168.1.241",
        **overrides,
    }
    config_file = tmp_path / "devices.yaml"
    config_file.write_text(yaml.safe_dump(raw_config), encoding="utf-8")

    with pytest.raises(ConfigError, match=message):
        load_config(config_file)

