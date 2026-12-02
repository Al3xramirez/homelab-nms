"""Shared data structures for configuration and collector results."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
from typing import Any


class ReachabilityStatus(str, Enum):
    """The result of one ICMP observation."""

    REACHABLE = "reachable"
    UNREACHABLE = "unreachable"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class SshSettings:
    """Key-based authentication and host verification for a Linux target."""

    username: str
    port: int = 22
    key_file: Path | None = None
    known_hosts_file: Path | None = None


@dataclass(frozen=True, slots=True)
class Device:
    """One explicitly configured monitoring target."""

    id: str
    label: str
    ipv4: IPv4Address
    device_type: str
    enabled_collectors: tuple[str, ...]
    ssh: SshSettings | None = None


@dataclass(frozen=True, slots=True)
class ArpSettings:
    """The explicitly configured interface and LAN for passive ARP discovery."""

    network: IPv4Network
    interface_ipv4: IPv4Address
    interval_seconds: int = 300
    timeout_seconds: int = 5


@dataclass(frozen=True, slots=True)
class AppConfig:
    """Validated application configuration."""

    devices: tuple[Device, ...]
    icmp_timeout_ms: int
    icmp_interval_seconds: int = 10
    local_system_interval_seconds: int = 30
    ssh_interval_seconds: int = 30
    ssh_timeout_seconds: int = 5
    arp: ArpSettings | None = None


@dataclass(frozen=True, slots=True)
class IcmpResult:
    """Normalized output from one ping attempt.

    ``latency_less_than`` preserves Windows' ``time<1ms`` meaning without
    inventing a more precise latency value.
    """

    device_id: str
    target: str
    status: ReachabilityStatus
    attempted_at: str
    latency_ms: float | None = None
    latency_less_than: bool = False
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        result = asdict(self)
        result["status"] = self.status.value
        return result


@dataclass(frozen=True, slots=True)
class SystemMetrics:
    """Host-wide CPU utilization and physical memory statistics."""

    cpu_percent: float
    ram_percent: float
    ram_total_bytes: int
    ram_available_bytes: int


@dataclass(frozen=True, slots=True)
class SystemResult:
    """One attempt to read a device's CPU and memory."""

    device_id: str
    attempted_at: str
    metrics: SystemMetrics | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ArpNeighbor:
    """An IPv4-to-MAC mapping present in the Windows ARP cache."""

    ipv4: str
    mac_address: str


@dataclass(frozen=True, slots=True)
class ArpResult:
    """One read of the configured interface's ARP cache."""

    interface_ipv4: str
    network: str
    attempted_at: str
    neighbors: tuple[ArpNeighbor, ...] | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        if self.neighbors is not None:
            result["neighbors"] = list(result["neighbors"])
        return result

