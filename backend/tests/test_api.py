import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
from threading import Event

import pytest
from fastapi.testclient import TestClient

from backend import state as monitor_state
from backend.config import PROJECT_ROOT, load_config
from backend.main import create_app
from backend.models import (
    AppConfig,
    ArpNeighbor,
    ArpResult,
    ArpSettings,
    IcmpResult,
    ReachabilityStatus,
    SshSettings,
    SystemMetrics,
    SystemResult,
)


def _timestamp(seconds_ago: int = 0) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)).isoformat()


@pytest.fixture
def inventory() -> AppConfig:
    example = load_config(PROJECT_ROOT / "config" / "devices.example.yaml")
    nas = replace(
        example.devices[-1],
        enabled_collectors=("icmp", "ssh"),
        ssh=SshSettings("fixture-user", key_file=Path("fixture-private-key")),
    )
    arp = ArpSettings(IPv4Network("192.168.1.0/24"), IPv4Address("192.168.1.241"))
    return replace(example, devices=(*example.devices[:-1], nas), arp=arp)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, inventory: AppConfig, tmp_path: Path):
    async def without_network(self, stop: asyncio.Event) -> None:
        await stop.wait()

    monkeypatch.setattr(monitor_state.MonitorState, "run", without_network)
    app = create_app(inventory, frontend_dir=tmp_path)
    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        yield test_client


def test_health_and_inventory_work_before_the_first_collection(client: TestClient) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    timestamp = health.json()["timestamp"].replace("Z", "+00:00")
    assert datetime.fromisoformat(timestamp).utcoffset() == timedelta(0)

    response = client.get("/api/devices")
    assert response.status_code == 200
    devices = response.json()
    assert [device["id"] for device in devices] == ["RTR-01", "SW-01", "PC-01", "NAS-01"]
    assert devices[0]["reachability"] == {
        "status": "unknown",
        "stale": False,
        "last_attempt": None,
        "last_successful": None,
    }
    assert devices[0]["system"] is None
    assert devices[-1]["system"]["collector"] == "ssh"
    assert devices[-1]["system"]["status"] == "unknown"
    assert "fixture-user" not in response.text
    assert "fixture-private-key" not in response.text


def test_cached_metrics_keep_previous_success_after_a_failure(client: TestClient) -> None:
    state = client.app.state.monitor
    router_success = IcmpResult(
        "RTR-01", "192.168.1.1", ReachabilityStatus.REACHABLE, _timestamp(120), 1.0, True
    )
    state.icmp.record(router_success)
    state.icmp.record(
        IcmpResult(
            "RTR-01", "192.168.1.1", ReachabilityStatus.UNREACHABLE, _timestamp(90),
            error="No echo reply.",
        )
    )
    state.ssh.record(
        SystemResult(
            "NAS-01", _timestamp(120), metrics=SystemMetrics(0, 25.0, 4096, 3072)
        )
    )
    state.ssh.record(SystemResult("NAS-01", _timestamp(), error="SSH key authentication failed."))

    overview = client.get("/api/devices/RTR-01").json()
    ping = overview["reachability"]
    assert ping["status"] == "unreachable"
    assert ping["stale"] is True
    assert ping["last_attempt"]["latency_ms"] is None
    assert ping["last_successful"]["latency_less_than"] is True

    system = client.get("/api/devices/NAS-01/metrics").json()["system"]
    assert system["status"] == "unknown"
    assert system["last_attempt"]["metrics"] is None
    assert system["last_successful"]["metrics"]["cpu_percent"] == 0


def test_discovery_serves_cached_ips_without_mac_addresses(client: TestClient) -> None:
    assert client.get("/api/discovery/arp").json()["status"] == "unknown"
    client.app.state.monitor.arp.record(
        ArpResult(
            "192.168.1.241",
            "192.168.1.0/24",
            _timestamp(),
            neighbors=(ArpNeighbor("192.168.1.1", "02:00:00:00:00:01"),),
        )
    )
    response = client.get("/api/discovery/arp")
    assert response.json()["status"] == "available"
    assert response.json()["last_attempt"]["neighbors"] == ["192.168.1.1"]
    assert "02:00:00:00:00:01" not in response.text


def test_unknown_device_and_unsupported_methods_return_json_errors(client: TestClient) -> None:
    for path in ("/api/devices/NOT-IN-INVENTORY", "/api/devices/NOT-IN-INVENTORY/metrics"):
        response = client.get(path)
        assert response.status_code == 404
        assert response.json() == {"detail": "Unknown device ID."}

    assert client.post("/api/devices").status_code == 405
    assert client.get("/api/missing").status_code == 404
    assert client.get("/", headers={"host": "outside.example"}).status_code == 400
    assert client.get("/").status_code == 503


def test_lifespan_starts_background_collection_once_and_serves_local_assets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    started, stopped = Event(), Event()
    calls = []

    async def fake_icmp(config, cache, stop: asyncio.Event) -> None:
        calls.append("started")
        started.set()
        await stop.wait()
        stopped.set()

    monkeypatch.setattr(monitor_state, "run_icmp_schedule", fake_icmp)
    (tmp_path / "index.html").write_text("<h1>Dashboard fixture</h1>", encoding="utf-8")
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "app.js").write_text("export {};", encoding="utf-8")
    app = create_app(AppConfig((), icmp_timeout_ms=1000), frontend_dir=tmp_path)
    with TestClient(app, base_url="http://localhost") as test_client:
        assert started.wait(timeout=3)
        assert test_client.get("/").text == "<h1>Dashboard fixture</h1>"
        assert test_client.get("/assets/app.js").status_code == 200
        assert test_client.get("/api/devices").json() == []
        assert test_client.get("/api/devices").json() == []
        assert test_client.get("/api/discovery/arp").json()["status"] == "disabled"
        assert test_client.get("/api/missing").status_code == 404
        assert not stopped.is_set()

    assert stopped.is_set()
    assert calls == ["started"]
