import json
from functools import partial
from ipaddress import IPv4Address, IPv4Network
from threading import get_ident

import pytest

from backend import monitor
from backend.models import (
    AppConfig,
    ArpResult,
    ArpSettings,
    Device,
    IcmpResult,
    ReachabilityStatus,
    SshSettings,
    SystemMetrics,
    SystemResult,
)
from backend.scheduler import (
    run_arp_schedule,
    run_icmp_schedule,
    run_local_system_schedule,
    run_ssh_schedule,
)


def test_monitor_reports_each_schedule_and_preserves_previous_system_sample(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    host = Device(
        "PC-01", "Windows host", IPv4Address("192.0.2.1"), "windows_host", ("icmp", "local_system")
    )
    config = AppConfig((host,), 1000, icmp_interval_seconds=1, local_system_interval_seconds=2)
    metrics = SystemMetrics(
        cpu_percent=12.0, ram_percent=25.0, ram_total_bytes=4_000, ram_available_bytes=3_000
    )
    system_threads: list[int] = []

    def fake_ping(device: Device, timeout_ms: int) -> IcmpResult:
        return IcmpResult(
            device.id,
            str(device.ipv4),
            ReachabilityStatus.REACHABLE,
            "2026-01-01T00:00:00Z",
            latency_ms=1.0,
        )

    def fake_system(device: Device) -> SystemResult:
        system_threads.append(get_ident())
        if len(system_threads) == 2:
            raise OSError("Mocked collector failure")
        return SystemResult(device.id, "2026-01-01T00:00:00Z", metrics=metrics)

    monkeypatch.setattr(monitor, "load_config", lambda _: config)
    monkeypatch.setattr(
        monitor, "run_icmp_schedule", partial(run_icmp_schedule, collector=fake_ping)
    )
    monkeypatch.setattr(
        monitor, "run_local_system_schedule", partial(run_local_system_schedule, collector=fake_system)
    )

    assert monitor.main(["--rounds", "2"]) == 0

    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [row["round"] for row in rows if row["collector"] == "icmp"] == [1, 2]
    first, last = [row for row in rows if row["collector"] == "local_system"]
    assert first["status"] == "available"
    assert last["round"] == 2
    assert last["device_id"] == "PC-01"
    assert last["status"] == "unknown"
    assert last["last_attempt"]["metrics"] is None
    assert last["last_successful"]["metrics"]["cpu_percent"] == 12.0
    assert len(system_threads) == 2
    assert all(thread != get_ident() for thread in system_threads)


def test_monitor_prints_an_ssh_round(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    host = Device(
        "NAS-01", "Debian", IPv4Address("192.0.2.2"), "linux_host", ("ssh",),
        ssh=SshSettings("monitor"),
    )
    config = AppConfig((host,), 1000)
    metrics = SystemMetrics(12.0, 25.0, 4_000, 3_000)

    def fake_ssh(device: Device, timeout: int) -> SystemResult:
        return SystemResult(device.id, "2026-01-01T00:00:00Z", metrics=metrics)

    monkeypatch.setattr(monitor, "load_config", lambda _: config)
    monkeypatch.setattr(monitor, "run_ssh_schedule", partial(run_ssh_schedule, collector=fake_ssh))

    assert monitor.main(["--rounds", "1"]) == 0

    row = json.loads(capsys.readouterr().out)
    assert row["collector"] == "ssh"
    assert row["round"] == 1
    assert row["status"] == "available"
    assert row["device_id"] == "NAS-01"
    assert row["last_attempt"]["metrics"]["cpu_percent"] == 12.0


def test_monitor_repeats_passive_arp_and_keeps_last_successful_read(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = ArpSettings(IPv4Network("192.168.1.0/24"), IPv4Address("192.168.1.241"), 1)
    config = AppConfig((), icmp_timeout_ms=1000, arp=settings)
    calls: list[ArpSettings] = []

    def fake_arp(arp_settings: ArpSettings) -> ArpResult:
        calls.append(arp_settings)
        if len(calls) == 2:
            raise OSError("Mocked ARP read failure")
        return ArpResult(
            "192.168.1.241", "192.168.1.0/24", "2026-01-01T00:00:00Z", neighbors=()
        )

    monkeypatch.setattr(monitor, "load_config", lambda _: config)
    monkeypatch.setattr(monitor, "run_arp_schedule", partial(run_arp_schedule, collector=fake_arp))

    assert monitor.main(["--rounds", "2"]) == 0

    first, second = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert calls == [settings, settings]
    assert first["collector"] == "arp"
    assert first["status"] == "available"
    assert first["last_attempt"]["neighbors"] == []
    assert second["round"] == 2
    assert second["status"] == "unknown"
    assert second["last_attempt"]["neighbors"] is None
    assert second["last_successful"] == first["last_attempt"]
