import asyncio
from dataclasses import replace
from ipaddress import IPv4Address
from threading import get_ident
from time import monotonic

import pytest

from backend import scheduler
from backend.cache import IcmpCache, SystemCache
from backend.models import (
    AppConfig,
    Device,
    IcmpResult,
    ReachabilityStatus,
    SshSettings,
    SystemMetrics,
    SystemResult,
)
from backend.scheduler import run_icmp_schedule, run_ssh_schedule


DEVICES = (
    Device("ONE", "First target", IPv4Address("192.0.2.1"), "test", ("icmp",)),
    Device("TWO", "Second target", IPv4Address("192.0.2.2"), "test", ("icmp",)),
)


def test_scheduler_repeats_off_event_loop_and_survives_collector_failure() -> None:
    async def scenario() -> None:
        config = AppConfig(DEVICES, icmp_timeout_ms=1000, icmp_interval_seconds=1)
        cache = IcmpCache(stale_after_seconds=2)
        stop = asyncio.Event()
        event_loop_thread = get_ident()
        calls: list[tuple[str, int, int, float]] = []
        completed_rounds = 0

        def collect(device: Device, timeout_ms: int) -> IcmpResult:
            calls.append((device.id, timeout_ms, get_ident(), monotonic()))
            if len(calls) == 1:
                raise OSError("Mocked probe failure")
            return IcmpResult(
                device_id=device.id,
                target=str(device.ipv4),
                status=ReachabilityStatus.REACHABLE,
                attempted_at="2026-01-01T00:00:00Z",
                latency_ms=1,
            )

        def on_round_complete() -> None:
            nonlocal completed_rounds
            completed_rounds += 1
            if completed_rounds == 1:
                first = cache.read("ONE")
                assert first.status is ReachabilityStatus.UNKNOWN
                assert first.last_attempt is not None
                assert "collector failure" in (first.last_attempt.error or "")
                assert first.last_successful is None
                assert cache.read("TWO").status is ReachabilityStatus.REACHABLE
            else:
                stop.set()

        await asyncio.wait_for(
            run_icmp_schedule(
                config, cache, stop, collector=collect, on_round_complete=on_round_complete
            ),
            timeout=5,
        )

        assert [call[0] for call in calls] == ["ONE", "TWO", "ONE", "TWO"]
        assert all(
            timeout == 1000 and thread != event_loop_thread for _, timeout, thread, _ in calls
        )
        assert calls[2][3] - calls[0][3] >= 0.9
        assert cache.read("ONE").status is ReachabilityStatus.REACHABLE

    asyncio.run(scenario())


def test_scheduler_stops_after_current_probe() -> None:
    async def scenario() -> None:
        config = AppConfig(DEVICES, icmp_timeout_ms=1000)
        cache = IcmpCache(stale_after_seconds=20)
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()

        def collect(device: Device, timeout_ms: int) -> IcmpResult:
            loop.call_soon_threadsafe(stop.set)
            return IcmpResult(
                device_id=device.id,
                target=str(device.ipv4),
                status=ReachabilityStatus.UNREACHABLE,
                attempted_at="2026-01-01T00:00:00Z",
            )

        await asyncio.wait_for(
            run_icmp_schedule(config, cache, stop, collector=collect), timeout=5
        )

        assert cache.read("ONE").status is ReachabilityStatus.UNREACHABLE
        assert cache.read("TWO").last_attempt is None

    asyncio.run(scenario())


def test_ssh_backoff_skips_retries_and_resets_after_success(monkeypatch: pytest.MonkeyPatch) -> None:
    host = replace(
        DEVICES[0], device_type="linux_host", enabled_collectors=("ssh",), ssh=SshSettings("monitor")
    )
    config = AppConfig((host,), icmp_timeout_ms=1000)
    cache = SystemCache(stale_after_seconds=60)
    timestamp = "2026-01-01T00:00:00Z"
    metrics = SystemMetrics(10.0, 25.0, 4_000, 3_000)
    tick = 0
    calls: list[int] = []
    reports: list[tuple[str, ...]] = []

    async def schedule_ticks(interval, stop, collect_round):
        nonlocal tick
        assert interval == 30
        for tick in range(1, 6):
            await collect_round()

    def collect(device: Device, timeout: int) -> SystemResult:
        calls.append(tick)
        assert timeout == 5
        if tick == 4:
            return SystemResult(device.id, timestamp, metrics=metrics)
        return SystemResult(device.id, timestamp, error="Mocked SSH failure")

    monkeypatch.setattr(scheduler, "_run_schedule", schedule_ticks)

    async def scenario() -> None:
        await run_ssh_schedule(
            config, cache, asyncio.Event(), collector=collect, on_round_complete=reports.append
        )

    asyncio.run(scenario())

    assert calls == [1, 2, 4, 5]
    assert reports == [(host.id,)] * 4
    snapshot = cache.read(host.id)
    assert snapshot.last_attempt is not None and snapshot.last_attempt.metrics is None
    assert snapshot.last_successful is not None and snapshot.last_successful.metrics == metrics
