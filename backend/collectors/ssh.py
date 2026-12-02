"""Read Linux CPU and physical memory over authenticated SSH."""

from __future__ import annotations

import re
import socket
from datetime import datetime, timezone
from pathlib import Path
from threading import Event, Timer

import paramiko

from backend.models import Device, SshSettings, SystemMetrics, SystemResult


_METRICS_COMMAND = (
    "head -n 1 /proc/stat && sleep 1 && head -n 1 /proc/stat && cat /proc/meminfo"
)
_MAX_OUTPUT_BYTES = 16_384


class _CollectionError(Exception):
    """An SSH collection error safe to include in a result."""


def _cpu_counters(line: str) -> list[int]:
    fields = line.split()
    if fields[:1] != ["cpu"] or len(fields) < 9:
        raise ValueError("missing aggregate CPU counters")
    # The guest fields are already included in user and nice.
    return [int(value) for value in fields[1:9]]


def _parse_metrics(output: str) -> SystemMetrics:
    lines = output.splitlines()
    if len(lines) < 2:
        raise ValueError("missing CPU samples")
    first, second = _cpu_counters(lines[0]), _cpu_counters(lines[1])
    delta = [end - start for start, end in zip(first, second)]
    total_cpu = sum(delta)
    if total_cpu <= 0 or min(delta) < 0:
        raise ValueError("invalid CPU counter delta")

    # Treat idle and I/O wait as time spent without CPU work.
    busy_cpu = total_cpu - delta[3] - delta[4]
    memory = dict(
        re.findall(r"^(MemTotal|MemAvailable):[ \t]+(\d+)[ \t]+kB[ \t]*$", output, re.M)
    )
    total_ram = int(memory.get("MemTotal", "0"))
    available_ram = int(memory.get("MemAvailable", "-1"))
    if total_ram <= 0 or not 0 <= available_ram <= total_ram:
        raise ValueError("missing or invalid RAM counters")

    return SystemMetrics(
        cpu_percent=round(100 * busy_cpu / total_cpu, 1),
        ram_percent=round(100 * (total_ram - available_ram) / total_ram, 1),
        ram_total_bytes=total_ram * 1024,
        ram_available_bytes=available_ram * 1024,
    )


def _read_command(transport: paramiko.Transport, timeout: int) -> str:
    with transport.open_session(timeout=timeout) as channel:
        channel.settimeout(timeout)
        channel.set_combine_stderr(True)
        channel.exec_command(_METRICS_COMMAND)
        with channel.makefile("rb") as output_stream:
            output = output_stream.read(_MAX_OUTPUT_BYTES + 1)
        if len(output) > _MAX_OUTPUT_BYTES:
            raise _CollectionError("Remote metrics output exceeded the size limit.")
        if channel.recv_exit_status() != 0:
            raise _CollectionError("Remote metrics command did not complete successfully.")
        return output.decode("ascii")


def _run_session(
    client: paramiko.SSHClient, sock: socket.socket, host: str, settings: SshSettings, timeout: int
) -> str:
    expired = Event()

    def close_on_deadline() -> None:
        expired.set()
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    # This also bounds exec acknowledgement and exit status waits if a session stalls.
    deadline = Timer(timeout, close_on_deadline)
    deadline.start()
    try:
        client.connect(
            host,
            port=settings.port,
            username=settings.username,
            key_filename=str(settings.key_file) if settings.key_file else None,
            allow_agent=settings.key_file is None,
            look_for_keys=False,
            sock=sock,
            timeout=timeout,
            banner_timeout=timeout,
            auth_timeout=timeout,
        )
        transport = client.get_transport()
        if transport is None:
            raise _CollectionError("SSH transport was unavailable.")
        output = _read_command(transport, timeout)
        if expired.is_set():
            raise TimeoutError
        return output
    except (EOFError, OSError, paramiko.SSHException, _CollectionError) as exc:
        if expired.is_set():
            raise TimeoutError from exc
        raise
    finally:
        deadline.cancel()


def _query(host: str, settings: SshSettings, timeout: int) -> str:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.RejectPolicy())
    try:
        known_hosts = settings.known_hosts_file or Path.home() / ".ssh" / "known_hosts"
        client.load_host_keys(str(known_hosts))
    except (OSError, ValueError, RuntimeError, paramiko.SSHException) as exc:
        raise _CollectionError("Could not load the SSH known_hosts file.") from exc

    host_entry = host if settings.port == 22 else f"[{host}]:{settings.port}"
    if not client.get_host_keys().lookup(host_entry):
        raise _CollectionError("SSH target is missing from the trusted known_hosts file.")

    # Let Paramiko stop its transport before the outer socket context closes.
    with socket.create_connection((host, settings.port), timeout=timeout) as sock, client:
        return _run_session(client, sock, host, settings, timeout)


def collect_ssh_system(device: Device, timeout: int) -> SystemResult:
    attempted_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    if device.ssh is None:
        return SystemResult(device.id, attempted_at, error="SSH settings are missing.")

    try:
        metrics = _parse_metrics(_query(str(device.ipv4), device.ssh, timeout))
    except _CollectionError as exc:
        error = str(exc)
    except TimeoutError:
        error = "SSH collection timed out."
    except paramiko.BadHostKeyException:
        error = "SSH host key did not match the trusted key."
    except paramiko.PasswordRequiredException:
        error = "Load the encrypted SSH key into your agent and omit key_file."
    except paramiko.AuthenticationException:
        error = "SSH key authentication failed."
    except FileNotFoundError:
        error = "Configured SSH key file was not found."
    except (OSError, EOFError, paramiko.SSHException):
        error = "Could not complete the SSH connection or command."
    except ValueError:
        error = "Remote CPU or memory output was invalid."
    else:
        return SystemResult(device.id, attempted_at, metrics=metrics)

    return SystemResult(device.id, attempted_at, error=error)
