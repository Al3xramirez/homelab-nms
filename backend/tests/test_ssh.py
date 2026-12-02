from dataclasses import replace
from ipaddress import IPv4Address
from pathlib import Path
from unittest.mock import MagicMock, Mock

import paramiko
import pytest

from backend.collectors import ssh
from backend.models import Device, SshSettings, SystemMetrics


OUTPUT = (
    "cpu  100 20 30 400 50 10 20 5 30 0\n"
    "cpu  130 20 40 450 60 10 20 5 60 0\n"
    "MemTotal:       4096 kB\n"
    "MemFree:        1024 kB\n"
    "MemAvailable:   3072 kB\n"
)
HOST = Device(
    "NAS-01",
    "Debian",
    IPv4Address("192.0.2.2"),
    "linux_host",
    ("ssh",),
    ssh=SshSettings("monitor", port=2222, key_file=Path("identity"), known_hosts_file=Path("trusted")),
)


@pytest.fixture
def session(monkeypatch: pytest.MonkeyPatch) -> tuple[MagicMock, Mock, MagicMock, MagicMock]:
    client = MagicMock()
    client.__enter__.return_value = client
    client.get_host_keys.return_value.lookup.return_value = {"ssh-ed25519": Mock()}
    connect = MagicMock()
    sock = connect.return_value.__enter__.return_value
    channel = client.get_transport.return_value.open_session.return_value
    channel.__enter__.return_value = channel
    channel.makefile.return_value.__enter__.return_value.read.return_value = OUTPUT.encode()
    channel.recv_exit_status.return_value = 0
    monkeypatch.setattr(ssh.paramiko, "SSHClient", lambda: client)
    monkeypatch.setattr(ssh.socket, "create_connection", connect)
    return client, connect, sock, channel


def test_reads_cpu_delta_and_available_ram_over_verified_ssh(session) -> None:
    client, connect, sock, channel = session

    result = ssh.collect_ssh_system(HOST, 5)

    assert result.error is None
    assert result.device_id == "NAS-01"
    assert result.metrics == SystemMetrics(40.0, 25.0, 4096 * 1024, 3072 * 1024)
    assert isinstance(client.set_missing_host_key_policy.call_args.args[0], paramiko.RejectPolicy)
    client.load_host_keys.assert_called_once_with("trusted")
    client.get_host_keys.return_value.lookup.assert_called_once_with("[192.0.2.2]:2222")
    connect.assert_called_once_with(("192.0.2.2", 2222), timeout=5)
    client.connect.assert_called_once_with(
        "192.0.2.2",
        port=2222,
        username="monitor",
        key_filename="identity",
        allow_agent=False,
        look_for_keys=False,
        sock=sock,
        timeout=5,
        banner_timeout=5,
        auth_timeout=5,
    )
    channel.exec_command.assert_called_once_with(
        "head -n 1 /proc/stat && sleep 1 && head -n 1 /proc/stat && cat /proc/meminfo"
    )
    channel.__exit__.assert_called_once()
    client.__exit__.assert_called_once()


def test_uses_agent_when_no_key_file_is_configured(session) -> None:
    client, _, _, _ = session
    device = replace(HOST, ssh=SshSettings("monitor", known_hosts_file=Path("trusted")))

    assert ssh.collect_ssh_system(device, 5).metrics is not None
    assert client.connect.call_args.kwargs["allow_agent"] is True
    assert client.connect.call_args.kwargs["key_filename"] is None
    client.get_host_keys.return_value.lookup.assert_called_once_with("192.0.2.2")


def test_unknown_key_prevents_network_connection(session) -> None:
    client, connect, _, _ = session
    client.get_host_keys.return_value.lookup.return_value = None

    result = ssh.collect_ssh_system(HOST, 5)

    assert result.metrics is None
    assert result.error == "SSH target is missing from the trusted known_hosts file."
    connect.assert_not_called()


@pytest.mark.parametrize(
    ("exception", "message"),
    [
        (paramiko.AuthenticationException("private detail"), "SSH key authentication failed."),
        (
            paramiko.BadHostKeyException("192.0.2.2", Mock(), Mock()),
            "SSH host key did not match the trusted key.",
        ),
    ],
)
def test_authentication_or_host_key_failure_prevents_command(session, exception, message) -> None:
    client, _, _, channel = session
    client.connect.side_effect = exception

    result = ssh.collect_ssh_system(HOST, 5)

    assert result.metrics is None
    assert result.error == message
    channel.exec_command.assert_not_called()
    client.__exit__.assert_called_once()


def test_session_deadline_shuts_down_a_stalled_socket(
    session, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, sock, _ = session
    timer = Mock()
    client.connect.side_effect = EOFError

    def make_timer(timeout, expire):
        assert timeout == 5
        timer.start.side_effect = expire
        return timer

    monkeypatch.setattr(ssh, "Timer", make_timer)

    result = ssh.collect_ssh_system(HOST, 5)

    assert result.error == "SSH collection timed out."
    assert result.metrics is None
    sock.shutdown.assert_called_once_with(ssh.socket.SHUT_RDWR)
    timer.cancel.assert_called_once()


@pytest.mark.parametrize(
    ("output", "exit_status", "message"),
    [
        (OUTPUT.replace("cpu  130", "cpu  99").encode(), 0, "Remote CPU or memory output was invalid."),
        (OUTPUT.split("MemAvailable:")[0].encode(), 0, "Remote CPU or memory output was invalid."),
        (OUTPUT.encode(), 1, "Remote metrics command did not complete successfully."),
        (
            b"x" * 16_385,
            0,
            "Remote metrics output exceeded the size limit.",
        ),
    ],
)
def test_invalid_remote_sample_never_returns_metrics(session, output, exit_status, message) -> None:
    _, _, _, channel = session
    channel.makefile.return_value.__enter__.return_value.read.return_value = output
    channel.recv_exit_status.return_value = exit_status

    result = ssh.collect_ssh_system(HOST, 5)

    assert result.error == message
    assert result.metrics is None
