"""Windows ``ping.exe`` based ICMP reachability collector."""

from __future__ import annotations

import locale
import re
import subprocess
from collections.abc import Callable
from datetime import datetime, timezone

from backend.models import Device, IcmpResult, ReachabilityStatus


# Windows localizes much of ping.exe's text. An actual echo-reply line still
# contains the target address, a millisecond value, and a TTL. Requiring all
# three avoids treating "Reply from <local host>: Destination unreachable" as
# a reply from the monitored device.
_IPV4_PATTERN = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])")
_TTL_PATTERN = re.compile(r"\bttl\s*=\s*\d+\b", re.IGNORECASE)
_LATENCY_PATTERN = re.compile(r"([=<])\s*(\d+(?:[.,]\d+)?)\s*ms\b", re.IGNORECASE)

RunCommand = Callable[..., subprocess.CompletedProcess[str]]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse_echo_reply(output: str, target: str) -> tuple[float, bool] | None:
    """Extract latency only from an echo reply sent by the intended target."""

    for line in output.splitlines():
        addresses = _IPV4_PATTERN.findall(line)
        if target not in addresses or not _TTL_PATTERN.search(line):
            continue
        latency_match = _LATENCY_PATTERN.search(line)
        if latency_match is None:
            continue
        comparison, raw_latency = latency_match.groups()
        latency_ms = float(raw_latency.replace(",", "."))
        return latency_ms, comparison == "<"
    return None


def collect_icmp(
    device: Device,
    timeout_ms: int,
    *,
    run_command: RunCommand = subprocess.run,
    attempted_at: str | None = None,
) -> IcmpResult:
    """Perform one bounded Windows ping and return a normalized observation.

    ``unreachable`` means no valid ICMP echo reply was observed. It does not
    claim that the host is powered off. Execution failures are ``unknown`` so
    they are not confused with a network observation.
    """

    timestamp = attempted_at or _utc_now()
    target = str(device.ipv4)
    if (
        isinstance(timeout_ms, bool)
        or not isinstance(timeout_ms, int)
        or timeout_ms <= 0
    ):
        return IcmpResult(
            device_id=device.id,
            target=target,
            status=ReachabilityStatus.UNKNOWN,
            attempted_at=timestamp,
            error="ICMP timeout must be a positive integer number of milliseconds.",
        )

    command = ["ping.exe", "-n", "1", "-w", str(timeout_ms), target]
    process_timeout_seconds = timeout_ms / 1000 + 1.0

    try:
        completed = run_command(
            command,
            capture_output=True,
            text=True,
            encoding=locale.getpreferredencoding(False),
            errors="replace",
            timeout=process_timeout_seconds,
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        return IcmpResult(
            device_id=device.id,
            target=target,
            status=ReachabilityStatus.UNKNOWN,
            attempted_at=timestamp,
            error="ping.exe did not exit within the collector time limit.",
        )
    except FileNotFoundError:
        return IcmpResult(
            device_id=device.id,
            target=target,
            status=ReachabilityStatus.UNKNOWN,
            attempted_at=timestamp,
            error="ping.exe was not found; the Phase 1 collector requires Windows.",
        )
    except OSError as exc:
        return IcmpResult(
            device_id=device.id,
            target=target,
            status=ReachabilityStatus.UNKNOWN,
            attempted_at=timestamp,
            error=f"Could not execute ping.exe: {exc}",
        )

    output = "\n".join(part for part in (completed.stdout, completed.stderr) if part)
    parsed_reply = _parse_echo_reply(output, target)
    if parsed_reply is not None:
        latency_ms, latency_less_than = parsed_reply
        return IcmpResult(
            device_id=device.id,
            target=target,
            status=ReachabilityStatus.REACHABLE,
            attempted_at=timestamp,
            latency_ms=latency_ms,
            latency_less_than=latency_less_than,
        )

    return IcmpResult(
        device_id=device.id,
        target=target,
        status=ReachabilityStatus.UNREACHABLE,
        attempted_at=timestamp,
        error=(
            "No valid ICMP echo reply from the target was observed "
            f"(ping.exe exit code {completed.returncode})."
        ),
    )

