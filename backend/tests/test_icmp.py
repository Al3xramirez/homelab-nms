import subprocess
from ipaddress import IPv4Address
from unittest.mock import Mock

from backend.collectors.icmp import collect_icmp
from backend.models import Device, ReachabilityStatus


ATTEMPTED_AT = "2026-01-02T03:04:05Z"


def _device() -> Device:
    return Device(
        id="NAS-01",
        label="Debian storage host",
        ipv4=IPv4Address("192.168.1.242"),
        device_type="linux_host",
        enabled_collectors=("icmp",),
    )


def test_success_parses_reply_from_actual_target() -> None:
    runner = Mock(
        return_value=subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=(
                "Pinging 192.168.1.242 with 32 bytes of data:\n"
                "Reply from 192.168.1.242: bytes=32 time=3ms TTL=64\n"
            ),
            stderr="",
        )
    )

    result = collect_icmp(
        _device(), 1000, run_command=runner, attempted_at=ATTEMPTED_AT
    )

    assert result.status is ReachabilityStatus.REACHABLE
    assert result.latency_ms == 3.0
    assert result.latency_less_than is False
    assert result.error is None
    assert result.attempted_at == ATTEMPTED_AT
    command = runner.call_args.args[0]
    assert command == ["ping.exe", "-n", "1", "-w", "1000", "192.168.1.242"]
    assert runner.call_args.kwargs["shell"] is False
    assert runner.call_args.kwargs["timeout"] == 2.0


def test_less_than_one_ms_is_not_given_false_precision() -> None:
    runner = Mock(
        return_value=subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="Reply from 192.168.1.242: bytes=32 time<1ms TTL=64\n",
            stderr="",
        )
    )

    result = collect_icmp(_device(), 1000, run_command=runner)

    assert result.latency_ms == 1.0
    assert result.latency_less_than is True


def test_request_timeout_is_unreachable_without_fake_latency() -> None:
    runner = Mock(
        return_value=subprocess.CompletedProcess(
            args=[],
            returncode=1,
            stdout="Request timed out.\n",
            stderr="",
        )
    )

    result = collect_icmp(_device(), 1000, run_command=runner)

    assert result.status is ReachabilityStatus.UNREACHABLE
    assert result.latency_ms is None
    assert result.error is not None


def test_destination_unreachable_reply_from_local_host_is_not_success() -> None:
    runner = Mock(
        return_value=subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=(
                "Reply from 192.168.1.241: Destination host unreachable.\n\n"
                "Packets: Sent = 1, Received = 1, Lost = 0 (0% loss),\n"
            ),
            stderr="",
        )
    )

    result = collect_icmp(_device(), 1000, run_command=runner)

    assert result.status is ReachabilityStatus.UNREACHABLE
    assert result.latency_ms is None


def test_subprocess_overrun_is_unknown_not_a_network_observation() -> None:
    runner = Mock(side_effect=subprocess.TimeoutExpired(cmd="ping.exe", timeout=2))

    result = collect_icmp(_device(), 1000, run_command=runner)

    assert result.status is ReachabilityStatus.UNKNOWN
    assert "did not exit" in (result.error or "")


def test_missing_ping_executable_is_reported() -> None:
    runner = Mock(side_effect=FileNotFoundError)

    result = collect_icmp(_device(), 1000, run_command=runner)

    assert result.status is ReachabilityStatus.UNKNOWN
    assert "ping.exe was not found" in (result.error or "")

