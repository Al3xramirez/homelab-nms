"""Read IPv4 neighbors from one Windows ARP cache without probing the LAN."""

from __future__ import annotations

import locale
import re
import socket
import subprocess
from collections.abc import Callable
from datetime import datetime, timezone
from ipaddress import AddressValueError, IPv4Address

import psutil

from backend.models import ArpNeighbor, ArpResult, ArpSettings


_IPV4 = r"(?:[0-9]{1,3}\.){3}[0-9]{1,3}"
_HEADER = re.compile(rf"\s*.+?\s+({_IPV4})\s+---\s+0x[0-9a-f]+\s*", re.I)
_ENTRY = re.compile(
    rf"\s*({_IPV4})\s+((?:[0-9a-f]{{2}}-){{5}}[0-9a-f]{{2}})(?:\s+.*)?", re.I
)


def _parse_neighbors(output: str, settings: ArpSettings) -> tuple[ArpNeighbor, ...] | None:
    neighbors: dict[IPv4Address, str] = {}
    in_scope = saw_interface = False
    for line in output.splitlines():
        if header := _HEADER.fullmatch(line):
            in_scope = header[1] == str(settings.interface_ipv4)
            saw_interface = saw_interface or in_scope
            continue
        if not in_scope or not (entry := _ENTRY.fullmatch(line)):
            continue

        try:
            address = IPv4Address(entry[1])
        except AddressValueError:
            continue
        if address not in settings.network or address == settings.interface_ipv4:
            continue
        if settings.network.prefixlen < 31 and address in (
            settings.network.network_address,
            settings.network.broadcast_address,
        ):
            continue

        mac = entry[2].lower().replace("-", ":")
        # The low bit of the first byte identifies group addresses, including broadcast.
        if int(mac[:2], 16) & 1 or mac == "00:00:00:00:00:00":
            continue
        neighbors[address] = mac

    if not saw_interface:
        return None
    return tuple(ArpNeighbor(str(address), neighbors[address]) for address in sorted(neighbors))


def _has_interface(address: str) -> bool:
    try:
        return any(
            entry.family == socket.AF_INET and entry.address == address
            for entries in psutil.net_if_addrs().values()
            for entry in entries
        )
    except (OSError, psutil.Error):
        return False


def collect_arp(
    settings: ArpSettings,
    *,
    run_command: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> ArpResult:
    attempted_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    interface = str(settings.interface_ipv4)
    network = str(settings.network)
    neighbors = None

    try:
        completed = run_command(
            ["arp.exe", "-a", "-N", interface],
            capture_output=True,
            text=True,
            encoding=locale.getpreferredencoding(False),
            errors="replace",
            timeout=settings.timeout_seconds,
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        error = "Reading the Windows ARP cache timed out."
    except OSError:
        error = "Could not execute arp.exe."
    else:
        if completed.returncode != 0:
            error = f"arp.exe exited with code {completed.returncode}."
        else:
            neighbors = _parse_neighbors(completed.stdout, settings)
            # Windows can print the same empty message for an unassigned interface.
            if (
                neighbors is None
                and completed.stdout.strip() == "No ARP Entries Found."
                and _has_interface(interface)
            ):
                neighbors = ()
            error = None if neighbors is not None else "No ARP table for the configured interface."

    return ArpResult(interface, network, attempted_at, neighbors=neighbors, error=error)
