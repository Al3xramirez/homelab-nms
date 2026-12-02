"""Command-line smoke test for the configured Phase 1 ICMP targets."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from backend.collectors.icmp import collect_icmp
from backend.config import DEFAULT_CONFIG_PATH, ConfigError, load_config
from backend.models import ReachabilityStatus


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Ping each ICMP-enabled device once and print JSON results."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help="YAML inventory path (default: config/devices.yaml)",
    )
    parser.add_argument(
        "--timeout-ms",
        type=int,
        help="Override collection.icmp.timeout_ms for this run",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    timeout_ms = args.timeout_ms if args.timeout_ms is not None else config.icmp_timeout_ms
    if not 100 <= timeout_ms <= 10_000:
        print(
            "Configuration error: --timeout-ms must be between 100 and 10000",
            file=sys.stderr,
        )
        return 2

    results = [
        collect_icmp(device, timeout_ms)
        for device in config.devices
        if "icmp" in device.enabled_collectors
    ]
    for result in results:
        print(json.dumps(result.to_dict(), sort_keys=True))

    # Unreachable devices are valid monitoring observations. Reserve a failure
    # exit code for collector execution errors such as a missing ping.exe.
    return 1 if any(result.status is ReachabilityStatus.UNKNOWN for result in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())

