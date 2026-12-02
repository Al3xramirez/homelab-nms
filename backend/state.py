"""Own a single set of collector caches for the web application's lifespan."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable

from backend.cache import ArpCache, IcmpCache, SystemCache
from backend.models import AppConfig
from backend.scheduler import (
    run_arp_schedule,
    run_icmp_schedule,
    run_local_system_schedule,
    run_ssh_schedule,
)


logger = logging.getLogger(__name__)


async def _run_collector(name: str, schedule: Awaitable[None]) -> None:
    try:
        await schedule
    except Exception as exc:
        logger.error("%s schedule stopped unexpectedly (%s)", name, type(exc).__name__)


class MonitorState:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.devices = {device.id: device for device in config.devices}
        self.icmp = IcmpCache(stale_after_seconds=2 * config.icmp_interval_seconds)
        self.local_system = SystemCache(
            stale_after_seconds=2 * config.local_system_interval_seconds
        )
        self.ssh = SystemCache(stale_after_seconds=2 * config.ssh_interval_seconds)
        self.arp = (
            ArpCache(stale_after_seconds=2 * config.arp.interval_seconds) if config.arp else None
        )

    async def run(self, stop: asyncio.Event) -> None:
        schedules = {
            "ICMP": run_icmp_schedule(self.config, self.icmp, stop),
            "Local system": run_local_system_schedule(self.config, self.local_system, stop),
            "SSH": run_ssh_schedule(self.config, self.ssh, stop),
        }
        if self.config.arp is not None and self.arp is not None:
            schedules["ARP"] = run_arp_schedule(self.config.arp, self.arp, stop)
        await asyncio.gather(
            *(_run_collector(name, schedule) for name, schedule in schedules.items())
        )
