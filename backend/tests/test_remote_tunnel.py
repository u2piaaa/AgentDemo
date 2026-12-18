"""Synthetic gateway/connector tests. No download, Cloudflare connection or user account."""

import asyncio
from contextlib import nullcontext
from hashlib import sha256
import json
import os
import subprocess
from pathlib import Path
import sys

import pytest

from app.remote import cloudflared, tunnel
from app.remote.tunnel import QuickTunnel, TunnelError
from app.remote.tunnel import windows

HOST = "test-only-loopback.trycloudflare.com"
PORT = 46245
PROGRAM = b"test-only executable"


@pytest.fixture
def program(tmp_path, monkeypatch):
    monkeypatch.setattr(cloudflared, "_supported", lambda: True)
    monkeypatch.setattr(cloudflared, "CONNECTOR_SHA256", sha256(PROGRAM).hexdigest())
    monkeypatch.setattr(cloudflared, "_MAX_BYTES", len(PROGRAM))
    path = cloudflared.program_path(tmp_path, install=True)
    path.write_bytes(PROGRAM)
    return path


class FakeProcess:
    pid = 12345
    active = True
    ready = True
    closed = 0

    reason = "quick_setup"

    def alive(self):
        return self.active

    def startup_error(self):
        assert not self.active and not self.closed
        return self.reason

    def close(self):
        self.active = False
        self.closed += 1


@pytest.fixture
def process(program, monkeypatch):
    proc = FakeProcess()
    proc.protocol_args = []
    proc.launched = asyncio.Event()

    def launch(executable, args, folder):
        assert executable == program
        assert args == [
            "tunnel",
            "--no-autoupdate",
            "--loglevel",
            "error",
            *proc.protocol_args,
            "--metrics",
            "127.0.0.1:45678",
            "--url",
            f"http://127.0.0.1:{PORT}",
        ]
        assert folder.parent == program.parent and not list(folder.iterdir())
        proc.launched.set()
        return proc

    def request(pid, port, endpoint=None):
        if endpoint is None:
            assert (pid, port) == (os.getpid(), PORT)
            return b""
        assert (pid, port) == (proc.pid, 45678)
        if endpoint == "/ready":
            return b"{}" if proc.ready else None
        assert endpoint == "/quicktunnel"
        return json.dumps({"hostname": HOST}).encode()

    monkeypatch.setattr(windows, "lock_program", lambda _: nullcontext())
    monkeypatch.setattr(windows, "launch", launch)
    monkeypatch.setattr(tunnel, "_local_request", request)
    monkeypatch.setattr(tunnel, "_metrics_port", lambda _: 45678)
    monkeypatch.setattr(tunnel, "_POLL_SECONDS", 0.01)
    return proc


@pytest.mark.parametrize(
    "port", [True, False, 80, 0, -1, 65536, 8000, 5173, 5432, 5173.0, "1234", "x --token"]
)
async def test_port_is_strictly_an_allowed_integer(tmp_path, process, port):
    with pytest.raises(TunnelError, match="^invalid_port$"):
        await QuickTunnel(tmp_path).start(port)
    assert not process.launched.is_set()


@pytest.mark.parametrize("transport", [None, 1, False, ["http2"], "quic", "http2 --token private"])
async def test_connector_rejects_untrusted_arguments_without_launch(tmp_path, process, transport):
    with pytest.raises(TunnelError, match="^invalid_transport$"):
        await QuickTunnel(tmp_path).start(PORT, transport=transport)
    assert not process.launched.is_set()


async def test_start_once_stop_twice(tmp_path, program, process, caplog):
    connection = QuickTunnel(tmp_path)
    assert not connection.running and connection.url is None
    assert await connection.start(PORT) == "https://" + HOST
    assert connection.running and connection.url == "https://" + HOST
    with pytest.raises(TunnelError, match="^busy$"):
        await connection.start(PORT)
    await asyncio.gather(connection.stop(), connection.stop())
    assert not connection.running and connection.url is None
    assert list(program.parent.iterdir()) == [program]
    assert process.closed == 1
    assert HOST not in caplog.text


async def test_cancelled_observer_does_not_close_connection(tmp_path, process):
    connection = QuickTunnel(tmp_path)
    await connection.start(PORT)
    watcher = asyncio.create_task(connection.wait_closed())
    await asyncio.sleep(0)
    watcher.cancel()
    with pytest.raises(asyncio.CancelledError):
        await watcher
    assert connection.running and process.closed == 0
    await connection.stop()


@pytest.mark.parametrize("attribute", ["active", "ready"])
async def test_child_exit_and_lost_readiness_revoke_address(tmp_path, process, attribute):
    connection = QuickTunnel(tmp_path)
    await connection.start(PORT)
    setattr(process, attribute, False)
    await asyncio.wait_for(connection.wait_closed(), timeout=2)
    assert not connection.running and connection.url is None
    assert process.closed == 1


@pytest.mark.parametrize("mode", ["stop", "cancel", "timeout", "early_exit"])
async def test_failed_or_abandoned_start_closes_job(tmp_path, process, monkeypatch, mode):
    connection = QuickTunnel(tmp_path)
    process.ready = False
    if mode == "timeout":
        monkeypatch.setattr(tunnel, "_START_SECONDS", 0.25)
    if mode == "early_exit":
        process.active = False
    task = asyncio.create_task(connection.start(PORT))
    await asyncio.wait_for(process.launched.wait(), timeout=2)
    if mode == "cancel":
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        if mode == "stop":
            await connection.stop()
        expected = {"timeout": "timeout", "early_exit": "quick_setup"}.get(mode, "disconnected")
        with pytest.raises(TunnelError, match=f"^{expected}$"):
            await asyncio.wait_for(task, timeout=2)
    assert process.closed == 1 and not connection.running


@pytest.mark.parametrize(
    "reason", ["quick_rate_limit", "quick_rejected", "quick_unavailable", HOST]
)
async def test_startup_error_is_bounded_and_only_reported_on_early_exit(
    tmp_path, process, reason, caplog
):
    connection = QuickTunnel(tmp_path)
    process.active = False
    process.reason = reason
    expected = "quick_setup" if reason == HOST else reason
    with pytest.raises(TunnelError, match=f"^{expected}$"):
        await connection.start(PORT)
    assert process.closed == 1 and not connection.running and connection.url is None
    assert HOST not in caplog.text


async def test_verify_again_before_launch(tmp_path, process, program):
    assert await cloudflared.connector_status(tmp_path) == "ready"
    program.write_bytes(b"changed")
    with pytest.raises(TunnelError, match="^unverified$"):
        await QuickTunnel(tmp_path).start(PORT)
    assert not process.launched.is_set()


@pytest.mark.parametrize(
    "error,code", [(RuntimeError("private"), "launch"), (None, "invalid_port")]
)
async def test_sanitized_launch_errors(tmp_path, process, monkeypatch, error, code):
    if error:

        def fail(*args):
            raise error

        monkeypatch.setattr(windows, "launch", fail)
    else:
        monkeypatch.setattr(tunnel, "_local_request", lambda *args: None)
    with pytest.raises(TunnelError, match=f"^{code}$"):
        await QuickTunnel(tmp_path).start(PORT)
    assert not process.launched.is_set()


@pytest.mark.parametrize(
    "host",
    [
        "trycloudflare.com",
        HOST + ".evil.test",
        HOST + "/x",
        "http://" + HOST,
        HOST + ":443",
        "private@" + HOST,
        "a." + HOST,
        "-bad.trycloudflare.com",
        "bad-.trycloudflare.com",
        "x" * 64 + ".trycloudflare.com",
        "",
        9,
        None,
    ],
)
async def test_reject_unexpected_quick_tunnel_payload(tmp_path, process, monkeypatch, host):
    data = json.dumps({"hostname": host}).encode()
    monkeypatch.setattr(tunnel, "_local_request", lambda *args: data)
    connection = QuickTunnel(tmp_path)
    with pytest.raises(TunnelError, match="^disconnected$"):
        await connection.start(PORT)
    assert process.closed == 1 and not connection.running


def test_only_isolated_paths_reach_child(tmp_path, monkeypatch):
    for key in ("HOME", "TUNNEL_TOKEN", "CLOUDFLARE_API_KEY", "HTTPS_PROXY", "APPDATA", "PATH"):
        monkeypatch.setenv(key, "private")
    env = windows._environment(tmp_path, "Windows", "System32")
    assert all("private" not in value for value in env.values())
    assert env["PATH"] == "System32"
    assert env["HOME"] == env["USERPROFILE"] == env["TEMP"] == str(tmp_path)


@pytest.mark.parametrize(
    ("wrong_owner", "endpoint"), [(False, None), (True, None), (True, "/ready")]
)
async def test_tcp_ownership_probe_sends_no_bytes(monkeypatch, wrong_owner, endpoint):
    data = asyncio.get_running_loop().create_future()

    async def accept(reader, writer):
        data.set_result(await reader.read(4096))
        writer.close()
        await writer.wait_closed()

    def owns(port, peer, pid):
        assert pid == os.getpid() and peer != port
        return not wrong_owner

    monkeypatch.setattr(windows, "owns_connection", owns)
    server = await asyncio.start_server(accept, "127.0.0.1", 0)
    async with server:
        port = server.sockets[0].getsockname()[1]
        if wrong_owner:
            expected = "disconnected" if endpoint else "invalid_port"
            with pytest.raises(TunnelError, match=f"^{expected}$"):
                await asyncio.to_thread(tunnel._local_request, os.getpid(), port, endpoint)
        else:
            assert await asyncio.to_thread(tunnel._local_request, os.getpid(), port) == b""
        assert await asyncio.wait_for(data, timeout=2) == b""


@pytest.mark.skipif(sys.platform != "win32", reason="Windows private job/peer ownership")
async def test_real_windows_job_with_fake_loopback_child(tmp_path, program, monkeypatch):
    """Exercise native job creation, metrics readiness and stop with a local Python stub."""
    child_script = """
from http.server import BaseHTTPRequestHandler, HTTPServer
import os, sys

assert os.environ['USERPROFILE'] == os.getcwd()
assert not any(key in os.environ for key in ('TUNNEL_TOKEN', 'HTTPS_PROXY'))

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"hostname": "https://test-only-loopback.trycloudflare.com"}')

    def log_message(self, *args):
        pass

HTTPServer(('127.0.0.1', int(sys.argv[1])), Handler).serve_forever()
"""
    import win32api
    import win32event

    received = []
    handles = []
    launch = windows.launch

    def fake(exe, args, folder):
        assert exe == program
        metrics = args[args.index("--metrics") + 1].split(":")[1]
        child = launch(
            Path(sys._base_executable),
            ["-I", "-B", "-S", "-c", child_script, metrics],
            folder,
        )
        handles.append(win32api.OpenProcess(0x00100000, False, child.pid))
        return child

    async def accept(reader, writer):
        received.append(await reader.read(4096))
        writer.close()
        await writer.wait_closed()

    monkeypatch.setenv("TUNNEL_TOKEN", "private")
    monkeypatch.setattr(windows, "launch", fake)
    connection = QuickTunnel(tmp_path)
    server = await asyncio.start_server(accept, "127.0.0.1", 0)
    async with server:
        try:
            port = server.sockets[0].getsockname()[1]
            async with asyncio.timeout(8):
                assert await connection.start(port) == "https://" + HOST
            assert received == [b""]
            assert win32event.WaitForSingleObject(handles[0], 0) == win32event.WAIT_TIMEOUT
        finally:
            await connection.stop()
            for handle in handles:
                try:
                    assert win32event.WaitForSingleObject(handle, 0) == win32event.WAIT_OBJECT_0
                finally:
                    handle.Close()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows private job")
def test_windows_abrupt_host_exit_terminates_child(tmp_path):
    """Use a sacrificial host so this test never terminates a process it did not create."""
    import win32api
    import win32event

    host = """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from app.remote.cloudflared_windows import launch

child = launch(Path(sys._base_executable), [
    '-I', '-B', '-S', '-c', 'import time; time.sleep(20)'
], Path.cwd())
print(child.pid, flush=True)
sys.stdin.read(1)
os._exit(3)
"""
    env = windows._environment(
        tmp_path, win32api.GetWindowsDirectory(), win32api.GetSystemDirectory()
    )
    with subprocess.Popen(
        [sys.executable, "-I", "-B", "-c", host, str(Path(__file__).resolve().parents[1])],
        cwd=tmp_path,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ) as parent:
        pid = int(parent.stdout.readline())
        handle = win32api.OpenProcess(0x00100000, False, pid)
        try:
            assert win32event.WaitForSingleObject(handle, 0) == win32event.WAIT_TIMEOUT
            parent.stdin.close()
            assert parent.wait(timeout=5) == 3
            assert win32event.WaitForSingleObject(handle, 3000) == win32event.WAIT_OBJECT_0
        finally:
            handle.Close()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows read-only sharing lock")
def test_windows_lock_blocks_replacement_and_modification(program):
    with windows.lock_program(program):
        with pytest.raises(PermissionError):
            program.write_bytes(b"do not change")
        with pytest.raises(PermissionError):
            program.rename(program.with_suffix(".old"))
        assert program.read_bytes() == PROGRAM


@pytest.mark.parametrize("transport", ["auto", "http2"])
async def test_start_waits_for_availability_before_publishing(tmp_path, process, transport):
    if transport == "http2":
        process.protocol_args = ["--protocol", "http2"]
    process.ready = False
    connection = QuickTunnel(tmp_path)
    task = asyncio.create_task(connection.start(PORT, transport=transport))
    await asyncio.wait_for(process.launched.wait(), timeout=2)
    try:
        await asyncio.sleep(0.02)
        assert not connection.running and not task.done() and connection.url is None
        process.ready = True
        assert await asyncio.wait_for(task, timeout=2) == "https://" + HOST
    finally:
        await connection.stop()
    assert process.closed == 1
