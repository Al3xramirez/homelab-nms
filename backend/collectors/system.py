"""Read CPU and physical memory on the local Windows monitoring host."""

from __future__ import annotations

from datetime import datetime, timezone
from sys import platform

import psutil

from backend.models import Device, SystemMetrics, SystemResult


CPU_SAMPLE_SECONDS = 0.2


def collect_local_system(device: Device) -> SystemResult:
    attempted_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    if platform != "win32":
        return SystemResult(
            device.id, attempted_at, error="Local system collection requires Windows."
        )

    try:
        # A positive interval gives even the first call a valid CPU baseline.
        cpu_percent = psutil.cpu_percent(interval=CPU_SAMPLE_SECONDS)
        memory = psutil.virtual_memory()
    except (OSError, psutil.Error):
        return SystemResult(
            device.id, attempted_at, error="Could not read local CPU and memory."
        )

    return SystemResult(
        device.id,
        attempted_at,
        metrics=SystemMetrics(
            cpu_percent=cpu_percent,
            ram_percent=memory.percent,
            ram_total_bytes=memory.total,
            ram_available_bytes=memory.available,
        ),
    )
