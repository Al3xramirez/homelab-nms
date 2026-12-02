from ipaddress import IPv4Address
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.collectors import system
from backend.models import Device


HOST = Device(
    "PC-01", "Windows host", IPv4Address("192.0.2.1"), "windows_host", ("local_system",)
)


def test_reads_cpu_and_memory_with_explicit_units(monkeypatch: pytest.MonkeyPatch) -> None:
    cpu = Mock(return_value=0.0)
    memory = Mock(return_value=SimpleNamespace(percent=25.0, total=4_000, available=3_000))
    monkeypatch.setattr(system, "platform", "win32")
    monkeypatch.setattr(system.psutil, "cpu_percent", cpu)
    monkeypatch.setattr(system.psutil, "virtual_memory", memory)

    result = system.collect_local_system(HOST)

    cpu.assert_called_once_with(interval=0.2)
    memory.assert_called_once_with()
    assert result.device_id == "PC-01"
    assert result.error is None
    assert result.attempted_at.endswith("Z")
    assert result.to_dict()["metrics"] == {
        "cpu_percent": 0.0,
        "ram_percent": 25.0,
        "ram_total_bytes": 4_000,
        "ram_available_bytes": 3_000,
    }


def test_memory_error_marks_sample_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(system, "platform", "win32")
    monkeypatch.setattr(system.psutil, "cpu_percent", Mock(return_value=12.0))
    monkeypatch.setattr(system.psutil, "virtual_memory", Mock(side_effect=OSError))

    result = system.collect_local_system(HOST)

    assert result.metrics is None
    assert result.error == "Could not read local CPU and memory."


def test_local_system_reports_unsupported_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    cpu = Mock()
    monkeypatch.setattr(system, "platform", "linux")
    monkeypatch.setattr(system.psutil, "cpu_percent", cpu)

    result = system.collect_local_system(HOST)

    cpu.assert_not_called()
    assert result.metrics is None
    assert result.error == "Local system collection requires Windows."
