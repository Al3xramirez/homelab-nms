"""Print cached snapshots as each collector completes a round."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Sequence

from backend.cache import ArpCache, IcmpCache, SystemCache
from backend.config import DEFAULT_CONFIG_PATH, ConfigError, load_config
from backend.models import AppConfig, ArpSettings
from backend.scheduler import (
    run_arp_schedule,
    run_icmp_schedule,
    run_local_system_schedule,
    run_ssh_schedule,
)


async def _monitor_arp(settings: ArpSettings | None, rounds: int | None) -> None:
    if settings is None:
        return

    stop = asyncio.Event()
    cache = ArpCache(stale_after_seconds=2 * settings.interval_seconds)
    interface = str(settings.interface_ipv4)
    round_number = 0

    def print_round() -> None:
        nonlocal round_number
        round_number += 1
        snapshot = cache.read(interface)
        attempt = snapshot.last_attempt
        print(
            json.dumps(
                {
                    "collector": "arp",
                    "round": round_number,
                    "interface_ipv4": interface,
                    "network": str(settings.network),
                    "status": "available" if attempt and attempt.neighbors is not None else "unknown",
                    **snapshot.to_dict(),
                }
            ),
            flush=True,
        )
        if round_number == rounds:
            stop.set()

    await run_arp_schedule(settings, cache, stop, on_sample=print_round)


async def _monitor(config: AppConfig, rounds: int | None) -> None:
    icmp_stop = asyncio.Event()
    system_stop = asyncio.Event()
    ssh_stop = asyncio.Event()
    icmp_cache = IcmpCache(stale_after_seconds=2 * config.icmp_interval_seconds)
    system_cache = SystemCache(stale_after_seconds=2 * config.local_system_interval_seconds)
    ssh_cache = SystemCache(stale_after_seconds=2 * config.ssh_interval_seconds)
    device_ids = [
        device.id for device in config.devices if "icmp" in device.enabled_collectors
    ]
    icmp_round = 0

    def print_icmp_round() -> None:
        nonlocal icmp_round
        icmp_round += 1
        for device_id in device_ids:
            snapshot = icmp_cache.read(device_id)
            print(
                json.dumps(
                    {
                        "collector": "icmp",
                        "round": icmp_round,
                        "device_id": device_id,
                        "status": snapshot.status.value,
                        **snapshot.to_dict(),
                    }
                ),
                flush=True,
            )
        if icmp_round == rounds:
            icmp_stop.set()

    def system_reporter(
        name: str, cache: SystemCache, stop: asyncio.Event
    ) -> Callable[[tuple[str, ...]], None]:
        round_number = 0

        def print_round(device_ids: tuple[str, ...]) -> None:
            nonlocal round_number
            round_number += 1
            for device_id in device_ids:
                snapshot = cache.read(device_id)
                attempt = snapshot.last_attempt
                print(
                    json.dumps(
                        {
                            "collector": name,
                            "round": round_number,
                            "device_id": device_id,
                            "status": "available" if attempt and attempt.metrics else "unknown",
                            **snapshot.to_dict(),
                        }
                    ),
                    flush=True,
                )
            if round_number == rounds:
                stop.set()

        return print_round

    print_local = system_reporter("local_system", system_cache, system_stop)

    await asyncio.gather(
        _monitor_arp(config.arp, rounds),
        run_icmp_schedule(config, icmp_cache, icmp_stop, on_round_complete=print_icmp_round),
        run_local_system_schedule(
            config, system_cache, system_stop, on_sample=lambda device_id: print_local((device_id,))
        ),
        run_ssh_schedule(
            config, ssh_cache, ssh_stop, on_round_complete=system_reporter("ssh", ssh_cache, ssh_stop)
        ),
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Collect and display scheduled readings.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--rounds", type=int, help="Run this many rounds per enabled collector")
    args = parser.parse_args(argv)
    if args.rounds is not None and args.rounds < 1:
        parser.error("--rounds must be positive")
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    try:
        asyncio.run(_monitor(config, args.rounds))
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
