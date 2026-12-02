"""Thread-safe storage for the latest observations."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import Any, Generic, TypeVar

from backend.models import ArpResult, IcmpResult, ReachabilityStatus, SystemResult


Result = TypeVar("Result", IcmpResult, SystemResult, ArpResult)


@dataclass(frozen=True, slots=True)
class LatestSnapshot(Generic[Result]):
    last_attempt: Result | None
    last_successful: Result | None
    stale: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "stale": self.stale,
            "last_attempt": self.last_attempt.to_dict() if self.last_attempt else None,
            "last_successful": self.last_successful.to_dict() if self.last_successful else None,
        }


@dataclass(frozen=True, slots=True)
class IcmpSnapshot(LatestSnapshot[IcmpResult]):
    @property
    def status(self) -> ReachabilityStatus:
        if self.last_attempt is None:
            return ReachabilityStatus.UNKNOWN
        return self.last_attempt.status


class LatestCache(Generic[Result]):
    def __init__(
        self,
        *,
        stale_after_seconds: int,
        key_for: Callable[[Result], str],
        is_successful: Callable[[Result], bool],
    ) -> None:
        self._stale_after = timedelta(seconds=stale_after_seconds)
        self._key_for = key_for
        self._is_successful = is_successful
        self._last_attempts: dict[str, Result] = {}
        self._last_successful: dict[str, Result] = {}
        self._lock = Lock()

    def record(self, result: Result) -> None:
        key = self._key_for(result)
        with self._lock:
            self._last_attempts[key] = result
            if self._is_successful(result):
                self._last_successful[key] = result

    def read(self, key: str, *, now: datetime | None = None) -> LatestSnapshot[Result]:
        with self._lock:
            attempt = self._last_attempts.get(key)
            successful = self._last_successful.get(key)

        stale = False
        if attempt is not None:
            attempted_at = datetime.fromisoformat(
                attempt.attempted_at.replace("Z", "+00:00")
            )
            age = (now or datetime.now(timezone.utc)) - attempted_at
            stale = age >= self._stale_after

        return LatestSnapshot(last_attempt=attempt, last_successful=successful, stale=stale)


class IcmpCache(LatestCache[IcmpResult]):
    def __init__(self, *, stale_after_seconds: int) -> None:
        super().__init__(
            stale_after_seconds=stale_after_seconds,
            key_for=lambda result: result.device_id,
            is_successful=lambda result: result.status is ReachabilityStatus.REACHABLE,
        )

    def read(self, device_id: str, *, now: datetime | None = None) -> IcmpSnapshot:
        snapshot = super().read(device_id, now=now)
        return IcmpSnapshot(snapshot.last_attempt, snapshot.last_successful, snapshot.stale)


class SystemCache(LatestCache[SystemResult]):
    def __init__(self, *, stale_after_seconds: int) -> None:
        super().__init__(
            stale_after_seconds=stale_after_seconds,
            key_for=lambda result: result.device_id,
            is_successful=lambda result: result.metrics is not None,
        )


class ArpCache(LatestCache[ArpResult]):
    def __init__(self, *, stale_after_seconds: int) -> None:
        super().__init__(
            stale_after_seconds=stale_after_seconds,
            key_for=lambda result: result.interface_ipv4,
            is_successful=lambda result: result.neighbors is not None,
        )
