import socket
import subprocess
from ipaddress import IPv4Address, IPv4Network
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.collectors import arp
from backend.models import ArpNeighbor, ArpSettings


SETTINGS = ArpSettings(IPv4Network("192.168.1.0/24"), IPv4Address("192.168.1.241"))


def test_only_reports_unicast_peers_on_the_configured_interface_and_subnet() -> None:
    runner = Mock(
        return_value=subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=(
                "Interface: 192.168.1.241 --- 0x15\n"
                "  Internet Address      Physical Address      Type\n"
                "  192.168.1.242         02-00-00-00-00-AB     dynamic\n"
                "  192.168.1.9           02-00-00-00-00-09     static\n"
                "  192.168.1.241         02-00-00-00-00-F1     dynamic\n"
                "  192.168.2.10          02-00-00-00-00-10     dynamic\n"
                "  192.168.1.12          01-00-5e-00-00-01     static\n"
                "  192.168.1.13          00-00-00-00-00-00     invalid\n"
                "  192.168.1.0           02-00-00-00-00-01     static\n"
                "  192.168.1.255         ff-ff-ff-ff-ff-ff     static\n"
                "  192.168.1.999         02-00-00-00-00-99     dynamic\n"
                "Interface: 192.168.1.90 --- 0x16\n"
                "  192.168.1.11          02-00-00-00-00-11     dynamic\n"
            ),
            stderr="",
        )
    )

    result = arp.collect_arp(SETTINGS, run_command=runner)

    assert result.error is None
    assert result.interface_ipv4 == "192.168.1.241"
    assert result.network == "192.168.1.0/24"
    assert result.neighbors == (
        ArpNeighbor("192.168.1.9", "02:00:00:00:00:09"),
        ArpNeighbor("192.168.1.242", "02:00:00:00:00:ab"),
    )
    assert runner.call_args.args[0] == ["arp.exe", "-a", "-N", "192.168.1.241"]
    assert runner.call_args.kwargs["shell"] is False
    assert runner.call_args.kwargs["timeout"] == 5


@pytest.mark.parametrize("interface_present", [True, False])
def test_distinguishes_empty_cache_from_missing_interface(
    monkeypatch: pytest.MonkeyPatch, interface_present: bool
) -> None:
    runner = Mock(
        return_value=subprocess.CompletedProcess(
            args=[], returncode=0, stdout="No ARP Entries Found.\n", stderr=""
        )
    )
    address = "192.168.1.241" if interface_present else "192.168.1.90"
    adapter = SimpleNamespace(family=socket.AF_INET, address=address)
    monkeypatch.setattr(
        arp.psutil, "net_if_addrs", lambda: {"test": [adapter]}
    )

    result = arp.collect_arp(SETTINGS, run_command=runner)

    if interface_present:
        assert result.neighbors == ()
        assert result.to_dict()["neighbors"] == []
        assert result.error is None
    else:
        assert result.neighbors is None
        assert result.error == "No ARP table for the configured interface."


def test_unexpected_table_is_unknown() -> None:
    runner = Mock(
        return_value=subprocess.CompletedProcess(
            args=[], returncode=0, stdout="Interface: 192.168.1.90 --- 0x16\n", stderr=""
        )
    )

    result = arp.collect_arp(SETTINGS, run_command=runner)

    assert result.neighbors is None
    assert result.error is not None


@pytest.mark.parametrize(
    ("exception", "message"),
    [
        (subprocess.TimeoutExpired("arp.exe", 5), "Reading the Windows ARP cache timed out."),
        (FileNotFoundError(), "Could not execute arp.exe."),
    ],
)
def test_arp_execution_errors_have_no_neighbors(exception: Exception, message: str) -> None:
    result = arp.collect_arp(SETTINGS, run_command=Mock(side_effect=exception))

    assert result.neighbors is None
    assert result.error == message


def test_nonzero_exit_code_has_no_neighbors() -> None:
    runner = Mock(
        return_value=subprocess.CompletedProcess(
            args=[], returncode=1, stdout="", stderr="example error"
        )
    )

    result = arp.collect_arp(SETTINGS, run_command=runner)

    assert result.neighbors is None
    assert result.error == "arp.exe exited with code 1."
