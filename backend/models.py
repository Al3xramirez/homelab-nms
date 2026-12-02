"""Shared data structures for configuration and collector results."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from ipaddress import IPv4Address
from typing import Any


class ReachabilityStatus(str, Enum):
    """The result of one ICMP observation."""

    REACHABLE = "reachable"
    UNREACHABLE = "unreachable"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Device:
    """One explicitly configured monitoring target."""

    id: str
    label: str
    ipv4: IPv4Address
    device_type: str
    enabled_collectors: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AppConfig:
    """Validated application configuration needed by Phase 1."""

    devices: tuple[Device, ...]
    icmp_timeout_ms: int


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

