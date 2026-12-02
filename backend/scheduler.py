"""Run collectors independently of cache reads."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from backend.cache import ArpCache, IcmpCache, SystemCache
from backend.collectors.arp import collect_arp
from backend.collectors.icmp import collect_icmp
from backend.collectors.ssh import collect_ssh_system
from backend.collectors.system import collect_local_system
from backend.models import (
    AppConfig,
    ArpResult,
    ArpSettings,
    Device,
    IcmpResult,
    ReachabilityStatus,
    SystemResult,
)


logger = logging.getLogger(__name__)


async def _run_schedule(
    interval: int, stop: asyncio.Event, collect_round: Callable[[], Awaitable[None]]
) -> None:
    loop = asyncio.get_running_loop()
    while not stop.is_set():
        round_start = loop.time()
        await collect_round()
        if stop.is_set():
            break

        # Skip a missed round and give slow collections a full interval to recover.
        delay = interval - (loop.time() - round_start)
        if delay <= 0:
            delay = interval
        try:
            await asyncio.wait_for(stop.wait(), timeout=delay)
        except asyncio.TimeoutError:
            pass


async def run_icmp_schedule(
    config: AppConfig,
    cache: IcmpCache,
    stop: asyncio.Event,
    *,
    collector: Callable[[Device, int], IcmpResult] = collect_icmp,
    on_round_complete: Callable[[], None] | None = None,
) -> None:
    """Collect immediately, then start one round per interval when possible."""
    devices = [device for device in config.devices if "icmp" in device.enabled_collectors]
    if not devices:
        return

    async def collect_round() -> None:
        for device in devices:
            if stop.is_set():
                return
            attempted_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            try:
                # Await each blocking ping off the event loop before starting another.
                result = await asyncio.to_thread(collector, device, config.icmp_timeout_ms)
            except Exception as exc:
                logger.warning(
                    "ICMP collector failed for %s (%s)", device.id, type(exc).__name__
                )
                result = IcmpResult(
                    device_id=device.id,
                    target=str(device.ipv4),
                    attempted_at=attempted_at,
                    status=ReachabilityStatus.UNKNOWN,
                    error="Unexpected ICMP collector failure.",
                )
            cache.record(result)

        if on_round_complete is not None:
            on_round_complete()

    await _run_schedule(config.icmp_interval_seconds, stop, collect_round)


async def run_local_system_schedule(
    config: AppConfig,
    cache: SystemCache,
    stop: asyncio.Event,
    *,
    collector: Callable[[Device], SystemResult] = collect_local_system,
    on_sample: Callable[[str], None] | None = None,
) -> None:
    """Collect CPU and memory for the configured monitoring host."""
    host = next(
        (device for device in config.devices if "local_system" in device.enabled_collectors),
        None,
    )
    if host is None:
        return

    async def collect_round() -> None:
        attempted_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        try:
            result = await asyncio.to_thread(collector, host)
        except Exception as exc:
            logger.warning(
                "Local system collector failed for %s (%s)", host.id, type(exc).__name__
            )
            result = SystemResult(
                host.id, attempted_at, error="Unexpected local system collector failure."
            )
        cache.record(result)
        if on_sample is not None:
            on_sample(host.id)

    await _run_schedule(config.local_system_interval_seconds, stop, collect_round)


async def run_ssh_schedule(
    config: AppConfig,
    cache: SystemCache,
    stop: asyncio.Event,
    *,
    collector: Callable[[Device, int], SystemResult] = collect_ssh_system,
    on_round_complete: Callable[[tuple[str, ...]], None] | None = None,
) -> None:
    """Collect SSH metrics sequentially and back off independently for each host."""
    hosts = [device for device in config.devices if "ssh" in device.enabled_collectors]
    if not hosts:
        return

    round_number = 0
    failures: dict[str, int] = {}
    retry_round: dict[str, int] = {}

    async def collect_round() -> None:
        nonlocal round_number
        round_number += 1
        attempted: list[str] = []
        for host in hosts:
            if stop.is_set():
                return
            if round_number < retry_round.get(host.id, 0):
                continue

            attempted_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            try:
                result = await asyncio.to_thread(collector, host, config.ssh_timeout_seconds)
            except Exception as exc:
                logger.warning("SSH collector failed for %s (%s)", host.id, type(exc).__name__)
                result = SystemResult(host.id, attempted_at, error="Unexpected SSH collector failure.")
            cache.record(result)
            attempted.append(host.id)

            if result.metrics is None:
                failures[host.id] = min(failures.get(host.id, 0) + 1, 4)
                retry_round[host.id] = round_number + 2 ** (failures[host.id] - 1)
            else:
                failures.pop(host.id, None)
                retry_round.pop(host.id, None)

        if attempted and on_round_complete is not None:
            on_round_complete(tuple(attempted))

    await _run_schedule(config.ssh_interval_seconds, stop, collect_round)


async def run_arp_schedule(
    settings: ArpSettings,
    cache: ArpCache,
    stop: asyncio.Event,
    *,
    collector: Callable[[ArpSettings], ArpResult] = collect_arp,
    on_sample: Callable[[], None] | None = None,
) -> None:
    """Read passive ARP observations independently of device probes."""

    async def collect_round() -> None:
        attempted_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        try:
            result = await asyncio.to_thread(collector, settings)
        except Exception as exc:
            logger.warning("ARP collector failed (%s)", type(exc).__name__)
            result = ArpResult(
                str(settings.interface_ipv4),
                str(settings.network),
                attempted_at,
                error="Unexpected ARP collector failure.",
            )
        cache.record(result)
        if on_sample is not None:
            on_sample()

    await _run_schedule(settings.interval_seconds, stop, collect_round)
