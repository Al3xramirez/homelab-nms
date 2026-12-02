from pathlib import Path

import pytest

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
    assert all("icmp" in device.enabled_collectors for device in config.devices)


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

