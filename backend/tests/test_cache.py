from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from backend.cache import IcmpCache
from backend.models import IcmpResult, ReachabilityStatus


ATTEMPT_TIME = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_missing_attempt_has_unknown_status() -> None:
    snapshot = IcmpCache(stale_after_seconds=20).read("RTR-01")

    assert snapshot.status is ReachabilityStatus.UNKNOWN
    assert snapshot.last_attempt is None
    assert snapshot.last_successful is None
    assert not snapshot.stale


@pytest.mark.parametrize(
    "failed_status", [ReachabilityStatus.UNREACHABLE, ReachabilityStatus.UNKNOWN]
)
def test_failed_attempt_keeps_previous_reply_and_has_its_own_freshness(
    failed_status: ReachabilityStatus,
) -> None:
    cache = IcmpCache(stale_after_seconds=20)
    success = IcmpResult(
        device_id="RTR-01",
        target="192.0.2.1",
        status=ReachabilityStatus.REACHABLE,
        attempted_at=ATTEMPT_TIME.isoformat(),
        latency_ms=3,
    )
    failed_at = ATTEMPT_TIME + timedelta(seconds=10)
    failure = replace(
        success,
        status=failed_status,
        attempted_at=failed_at.isoformat().replace("+00:00", "Z"),
        latency_ms=None,
        error="Mocked failure",
    )
    cache.record(success)
    cache.record(failure)

    fresh = cache.read("RTR-01", now=failed_at + timedelta(seconds=19))
    assert fresh.status is failed_status
    assert fresh.last_attempt == failure
    assert fresh.last_successful == success
    assert not fresh.stale
    assert cache.read("RTR-01", now=failed_at + timedelta(seconds=20)).stale
