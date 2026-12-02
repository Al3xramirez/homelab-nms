"""Typed, read-only views of the monitor's current cache."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from backend.models import ArpResult, Device, IcmpResult, ReachabilityStatus, SystemResult
from backend.state import MonitorState


router = APIRouter(prefix="/api")


class Health(BaseModel):
    status: Literal["ok"] = "ok"
    timestamp: datetime


class ReachabilityReading(BaseModel):
    status: ReachabilityStatus
    stale: bool
    last_attempt: IcmpResult | None
    last_successful: IcmpResult | None


class SystemReading(BaseModel):
    collector: Literal["local_system", "ssh"]
    status: Literal["available", "unknown"]
    stale: bool
    last_attempt: SystemResult | None
    last_successful: SystemResult | None


class DeviceMetrics(BaseModel):
    id: str
    reachability: ReachabilityReading
    system: SystemReading | None


class DeviceOverview(DeviceMetrics):
    label: str
    ipv4: str
    device_type: str
    enabled_collectors: tuple[str, ...]


class ArpAttempt(BaseModel):
    attempted_at: str
    neighbors: list[str] | None
    error: str | None


class ArpReading(BaseModel):
    status: Literal["disabled", "available", "unknown"]
    network: str | None = None
    interface_ipv4: str | None = None
    stale: bool = False
    last_attempt: ArpAttempt | None = None
    last_successful: ArpAttempt | None = None


def _get_state(request: Request) -> MonitorState:
    return request.app.state.monitor


def _get_device(state: MonitorState, device_id: str) -> Device:
    device = state.devices.get(device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="Unknown device ID.")
    return device


def _system_reading(state: MonitorState, device: Device) -> SystemReading | None:
    if "local_system" in device.enabled_collectors:
        collector, snapshot = "local_system", state.local_system.read(device.id)
    elif "ssh" in device.enabled_collectors:
        collector, snapshot = "ssh", state.ssh.read(device.id)
    else:
        return None

    attempt = snapshot.last_attempt
    return SystemReading(
        collector=collector,
        status="available" if attempt is not None and attempt.metrics is not None else "unknown",
        stale=snapshot.stale,
        last_attempt=attempt,
        last_successful=snapshot.last_successful,
    )


def _overview(state: MonitorState, device: Device) -> DeviceOverview:
    return DeviceOverview(
        id=device.id,
        label=device.label,
        ipv4=str(device.ipv4),
        device_type=device.device_type,
        enabled_collectors=device.enabled_collectors,
        reachability=ReachabilityReading.model_validate(
            state.icmp.read(device.id), from_attributes=True
        ),
        system=_system_reading(state, device),
    )


def _arp_attempt(result: ArpResult | None) -> ArpAttempt | None:
    if result is None:
        return None
    return ArpAttempt(
        attempted_at=result.attempted_at,
        neighbors=[entry.ipv4 for entry in result.neighbors] if result.neighbors is not None else None,
        error=result.error,
    )


@router.get("/health")
async def health() -> Health:
    return Health(timestamp=datetime.now(timezone.utc))


@router.get("/devices")
async def devices(request: Request) -> list[DeviceOverview]:
    state = _get_state(request)
    return [_overview(state, device) for device in state.devices.values()]


@router.get("/devices/{device_id}")
async def device_detail(request: Request, device_id: str) -> DeviceOverview:
    state = _get_state(request)
    return _overview(state, _get_device(state, device_id))


@router.get("/devices/{device_id}/metrics")
async def device_metrics(request: Request, device_id: str) -> DeviceMetrics:
    state = _get_state(request)
    overview = _overview(state, _get_device(state, device_id))
    return DeviceMetrics(
        id=overview.id, reachability=overview.reachability, system=overview.system
    )


@router.get("/discovery/arp")
async def arp_discovery(request: Request) -> ArpReading:
    state = _get_state(request)
    settings = state.config.arp
    if settings is None or state.arp is None:
        return ArpReading(status="disabled")
    snapshot = state.arp.read(str(settings.interface_ipv4))
    attempt = _arp_attempt(snapshot.last_attempt)
    return ArpReading(
        status="available" if attempt is not None and attempt.neighbors is not None else "unknown",
        network=str(settings.network),
        interface_ipv4=str(settings.interface_ipv4),
        stale=snapshot.stale,
        last_attempt=attempt,
        last_successful=_arp_attempt(snapshot.last_successful),
    )
