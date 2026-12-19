"""Synthetic registration events and a local helper. Never open a public tunnel."""

import asyncio
import base64
from contextlib import contextmanager, nullcontext
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import stat
import sys
from threading import Event
from types import SimpleNamespace

import pytest

from app.remote import localhost_run as ssh, openssh, tunnl_gg as gg
from app.remote.tunnel import TunnelError, windows

HOST = "aabbccddeeff0011.app.lhr.life"
URL = "https://" + HOST
GG_LABEL = "blue-whale-0123abcd"
GG_URL = f"https://{GG_LABEL}.tunnl.gg"
PORT = 47993


def event(address=HOST):
    data = {"type": "run.localhost.tunnel.registered", "data": {"address": address}}
    return json.dumps(data).encode() + b"\r\n"


def gg_event(label=GG_LABEL):
    data = {
        "event": "tunnel",
        "stable": False,
        "subdomain": label,
        "url": f"https://{label}.tunnl.gg",
    }
    return json.dumps(data).encode() + b"\r\n"


@pytest.fixture(params=[ssh.LocalhostRunTunnel, gg.TunnlGG])
def connector(request):
    return request.param


@pytest.mark.parametrize(
    "value",
    [
        None,
        123,
        "http://" + HOST,
        "https://1234.app.lhr.life",
        "https://" + "a" * 41 + ".app.lhr.life",
        "https://aabbccddeeff0011.lhr.life",
        "https://aabbccddeeff0011.localhost.run",
        "https://zzzzzzzzzzzz.app.lhr.life",
        URL.upper(),
        URL + ".example.test",
        URL + ":443",
        URL + "@example.test",
        URL + "/",
        URL + "?code=private",
        URL + "#test",
        URL + "\n",
    ],
)
def test_only_a_single_canonical_origin_is_trusted(value):
    assert ssh.valid_origin(URL)
    assert not ssh.valid_origin(value)


@pytest.mark.parametrize(
    "row",
    [
        event(None),
        event({"address": HOST}),
        event(URL),
        event(HOST + "@example.test"),
        event("aabbccddeeff0012.app.lhr.life"),
        event().replace(b'"address":', b'"address":"private.invalid","address":'),
        b'{"type":"run.localhost.tunnel.registered"}\n',
        b'{"type":"run.localhost.tunnel.registered","data":\n',
        b"{" + b"X" * 20000 + b"}\n",
    ],
)
def test_invalid_registration_and_rotation_are_terminal(row, caplog):
    state = ssh._Registration()
    stream = BytesIO(event() + row + event())
    state.read(stream)
    assert state.invalid and stream.tell() < len(stream.getvalue())
    assert HOST not in caplog.text


def test_stdout_is_bounded_and_text_is_not_a_registration(caplog):
    state = ssh._Registration()
    stream = BytesIO(
        URL.encode() + b'\n{"message":"private","data":{"address":"' + HOST.encode() + b'"}}\n'
    )
    state.read(stream)
    assert not state.origin and "private" not in repr(vars(state)) + caplog.text
    stream = BytesIO(b"x" * 1000000)
    state.read(stream)
    assert state.invalid and stream.tell() <= 16385


@pytest.fixture
def system(tmp_path, monkeypatch):
    folder = tmp_path / "System32"
    program = folder / "OpenSSH" / "ssh.exe"
    program.parent.mkdir(parents=True)
    program.write_bytes(b"test")
    monkeypatch.setattr(openssh, "_supported", lambda: True)
    monkeypatch.setattr(openssh, "_system_directory", lambda: folder)
    monkeypatch.setattr(openssh, "_protected", lambda path: path == program)
    monkeypatch.setattr(windows, "lock_program", lambda path: nullcontext())
    return program


async def test_system_ssh_only_and_verified_again_before_launch(
    system, tmp_path, monkeypatch, connector
):
    monkeypatch.setenv("PATH", str(tmp_path))
    (tmp_path / "ssh.exe").write_bytes(b"private")
    assert await ssh.openssh_status() == "ready"
    monkeypatch.setattr(openssh, "_protected", lambda path: False)
    assert await ssh.openssh_status() == "unverified"
    with pytest.raises(TunnelError, match="^ssh_unverified$"):
        await connector(tmp_path).start(PORT)
    system.unlink()
    assert await ssh.openssh_status() == "missing"
    monkeypatch.setattr(openssh, "_supported", lambda: False)
    assert await ssh.openssh_status() == "unsupported"


@pytest.mark.parametrize("entry", ["OpenSSH", "ssh.exe", ".local", "known_hosts"])
async def test_reparse_points_never_launch(tmp_path, child, monkeypatch, entry, connector):
    lstat = Path.lstat

    def redirect(path):
        info = lstat(path)
        if path.is_relative_to(tmp_path) and path.name == entry:
            return SimpleNamespace(
                st_mode=info.st_mode, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT
            )
        return info

    monkeypatch.setattr(Path, "lstat", redirect)
    reason = "ssh_unverified" if entry in {"OpenSSH", "ssh.exe"} else "storage"
    with pytest.raises(TunnelError, match=f"^{reason}$"):
        await connector(tmp_path).start(PORT)
    assert not child.launched.is_set()


async def test_known_hosts_checked_after_lock_before_launch(
    tmp_path, child, monkeypatch, connector
):
    def tamper_before_lock(path):
        if path.name == "known_hosts":
            path.write_bytes(b"untrusted host key")
        return nullcontext()

    monkeypatch.setattr(windows, "lock_program", tamper_before_lock)
    with pytest.raises(TunnelError, match="^ssh_unverified$"):
        await connector(tmp_path).start(PORT)
    assert not child.launched.is_set()


async def test_incomplete_key_write_is_cleaned_up(tmp_path, child, monkeypatch, connector):
    original = Path.open

    @contextmanager
    def fail(path):
        with original(path, "xb") as output:

            def write(data):
                output.write(data[:7])
                raise OSError("private path")

            yield SimpleNamespace(write=write)

    def open_file(path, *args, **kwargs):
        if path.name == "known_hosts" and args == ("xb",):
            return fail(path)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", open_file)
    with pytest.raises(TunnelError, match="^storage$"):
        await connector(tmp_path).start(PORT)
    assert not child.launched.is_set()
    assert not list((tmp_path / ".local" / "desktop" / "connectors").iterdir())


class Child:
    alive_now = True
    closed = 0

    def __init__(self):
        self.launched = asyncio.Event()
        self.payload = event() + event()

    def alive(self):
        return self.alive_now

    def close(self):
        assert self.known.is_file()
        self.alive_now = False
        self.closed += 1


@pytest.fixture
def child(system, monkeypatch, connector):
    child = Child()
    if connector is gg.TunnlGG:
        child.payload = gg_event()

    def probe(pid, port):
        assert (pid, port) == (os.getpid(), PORT)
        return b""

    def launch(program, args, folder, *, stdout):
        assert program == system
        child.args = args
        child.known = folder / "known_hosts"
        child.key = child.known.read_bytes()
        child.stdout = stdout
        child.launched.set()
        if child.payload:
            stdout(BytesIO(child.payload))
        return child

    monkeypatch.setattr(openssh, "_local_request", probe)
    monkeypatch.setattr(windows, "launch", launch)
    monkeypatch.setattr(openssh, "_POLL_SECONDS", 0.01)
    return child


@pytest.mark.parametrize("port", [True, -1, 0, 22, 5173, 5432, 8000, 65536, 1422.0, "1234 -L"])
async def test_reject_invalid_forward(tmp_path, child, port, connector):
    with pytest.raises(TunnelError, match="^invalid_port$"):
        await connector(tmp_path).start(port)
    assert not child.launched.is_set()


async def test_unowned_port_is_rejected_before_launch(tmp_path, child, monkeypatch, connector):
    monkeypatch.setattr(openssh, "_local_request", lambda *a: None)
    with pytest.raises(TunnelError, match="^invalid_port$"):
        await connector(tmp_path).start(PORT)
    assert not child.launched.is_set()


async def test_cancel_during_port_check_never_launches(tmp_path, child, monkeypatch, connector):
    tunnel = connector(tmp_path)
    loop = asyncio.get_running_loop()
    checking = asyncio.Event()
    release = Event()

    def probe(pid, port):
        loop.call_soon_threadsafe(checking.set)
        assert release.wait(3)
        return b""

    monkeypatch.setattr(openssh, "_local_request", probe)
    task = asyncio.create_task(tunnel.start(PORT))
    try:
        await asyncio.wait_for(checking.wait(), 2)
        task.cancel()
        await asyncio.sleep(0)
    finally:
        release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not child.launched.is_set() and not tunnel.running


async def test_fixed_arguments_pinned_host_key_and_stop(tmp_path, child, caplog, connector):
    tunnel = connector(tmp_path)
    if connector is gg.TunnlGG:
        origin = GG_URL
        prefix = ["-F", "none", "-n", "-T"]
        destination = ["guest@proxy.tunnl.gg", "output=json"]
        fingerprint = b"5uQ6VobmUpY4wyMmm5jnAwFtt3aX06WYDDM4ER+2WUw"
        timeout = 27
        assert tunnel._start_seconds == 45
    else:
        origin = URL
        prefix = ["-F", "none", "-T"]
        destination = [
            "nokey@localhost.run",
            "--",
            "--output",
            "json",
            "--inject-http-proxy-headers",
        ]
        fingerprint = b"pG6qrBxubYfWa1Zadu/V0NUgjEDiBds/7e2xzte/QNM"
        timeout = 14
        assert tunnel._start_seconds == 35
    assert await tunnel.start(PORT) == origin and tunnel.running and tunnel.url == origin
    args = child.args
    suffix = ["-p", "22", "-R", f"80:127.0.0.1:{PORT}", *destination]
    assert args[: len(prefix)] == prefix and args[-len(suffix) :] == suffix
    options = args[len(prefix) : -len(suffix)]
    assert options[::2] == ["-o"] * len(options[1::2])
    expected = {
        "UserKnownHostsFile=known_hosts",
        "GlobalKnownHostsFile=none",
        "IdentityFile=none",
        "IdentityAgent=none",
        "IdentitiesOnly=yes",
        "PubkeyAuthentication=no",
        "PasswordAuthentication=no",
        "KbdInteractiveAuthentication=no",
        "PreferredAuthentications=none",
        "GSSAPIAuthentication=no",
        "HostbasedAuthentication=no",
        "BatchMode=yes",
        "StrictHostKeyChecking=yes",
        "HostKeyAlgorithms=ssh-ed25519",
        "ForwardAgent=no",
        "ForwardX11=no",
        "VerifyHostKeyDNS=no",
        "UpdateHostKeys=no",
        "ControlMaster=no",
        "PermitLocalCommand=no",
        "ExitOnForwardFailure=yes",
        "CheckHostIP=no",
        "ClearAllForwardings=no",
        "ServerAliveInterval=15",
        "ServerAliveCountMax=2",
        f"ConnectTimeout={timeout}",
    }
    assert sorted(options[1::2]) == sorted(expected)
    host, kind, key = child.key.split()
    assert (host, kind) == (destination[0].split("@")[1].encode(), b"ssh-ed25519")
    digest = hashlib.sha256(base64.b64decode(key, validate=True)).digest()
    assert base64.b64encode(digest).rstrip(b"=") == fingerprint
    assert child.known.parent.is_relative_to(tmp_path / ".local" / "desktop")
    await asyncio.gather(tunnel.stop(), tunnel.stop())
    assert not tunnel.running and tunnel.url is None and child.closed == 1
    assert not child.known.parent.exists() and origin.removeprefix("https://") not in caplog.text


@pytest.mark.parametrize("mode", ["exit", "rotate", "invalid"])
async def test_revoke_immediately_and_no_reconnect(tmp_path, child, mode, connector):
    tunnel = connector(tmp_path)
    assert await tunnel.start(PORT) == (GG_URL if connector is gg.TunnlGG else URL)
    if mode == "exit":
        child.alive_now = False
    elif connector is gg.TunnlGG:
        child.stdout(BytesIO(gg_event("green-tiger-abcdef01" if mode == "rotate" else GG_LABEL)))
    else:
        child.stdout(BytesIO(event("abcdabcdabcd.app.lhr.life" if mode == "rotate" else "")))
    assert not tunnel.running and tunnel.url is None
    await asyncio.wait_for(tunnel.wait_closed(), 2)
    assert child.closed == 1 and not child.known.parent.exists()


@pytest.mark.parametrize("mode", ["cancel", "stop", "timeout", "exit", "address"])
async def test_failed_start_reaps_child(tmp_path, child, monkeypatch, mode, connector):
    tunnel = connector(tmp_path)
    child.payload = event("private.invalid") if mode == "address" else b""
    child.alive_now = mode != "exit"
    if mode == "timeout":
        monkeypatch.setattr(tunnel, "_start_seconds", 0.3)
    task = asyncio.create_task(tunnel.start(PORT))
    await asyncio.wait_for(child.launched.wait(), 3)
    if mode == "cancel":
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        if mode == "stop":
            await tunnel.stop()
        reason = {"timeout": "ssh_timeout", "exit": "ssh_connect", "address": "ssh_address"}
        with pytest.raises(TunnelError, match=f"^{reason.get(mode, 'disconnected')}$"):
            await asyncio.wait_for(task, 2)
    assert not tunnel.running and child.closed == 1 and not child.known.parent.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Private Win32 job, read lock and TCP owner")
@pytest.mark.parametrize("end", ["rotation", "eof"])
async def test_native_owned_helper_reads_only_stdout_and_reaps_on_channel_loss(
    tmp_path, monkeypatch, capfd, caplog, connector, end
):
    home = tmp_path / "visitor test"
    home.mkdir()
    monkeypatch.setenv("SSH_AUTH_SOCK", "private.invalid")
    monkeypatch.setenv("PROGRAMDATA", "private.invalid")
    python = Path(sys._base_executable)
    monkeypatch.setattr(openssh, "_client", lambda: nullcontext(python))
    monkeypatch.setattr(openssh, "_POLL_SECONDS", 0.01)
    received = asyncio.get_running_loop().create_future()

    async def accept(reader, writer):
        received.set_result(await reader.read(4096))
        writer.close()

    server = await asyncio.start_server(accept, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    if connector is gg.TunnlGG:
        first, rotated, origin = gg_event(), gg_event("green-tiger-abcdef01"), GG_URL
        prefix, traffic = b"", b'{"event":"request","path":"private.invalid"}\n'
    else:
        first, rotated, origin = event(), event("deadbeef12345678.app.lhr.life"), URL
        prefix, traffic = b"banner\n", b""
    script = f"""
import os, time
from pathlib import Path
assert not os.getenv("SSH_AUTH_SOCK") and os.read(0, 1) == b""
assert all(Path(os.environ[key]) == Path.cwd() for key in ("HOME", "USERPROFILE", "PROGRAMDATA"))
assert Path("known_hosts").read_bytes() == {connector._host_key!r}
# Close the marker before reporting readiness. Windows denies unlink during touch().
signal = Path("signal")
signal.touch()
os.write(2, {event("private.invalid")!r} + b"private.invalid" * 100000)
os.write(1, {prefix!r} * 10000)
for c in {first!r}:
    os.write(1, bytes([c]))
os.write(1, {traffic!r} * 10000)
while signal.exists():
    time.sleep(0.01)
if {end!r} == "rotation":
    os.write(1, {rotated!r})
else:
    os.close(1)
time.sleep(30)
"""
    launch = windows.launch
    jobs = []

    def fake(program, args, folder, *, stdout):
        assert program == python
        job = launch(python, ["-I", "-B", "-S", "-c", script], folder, stdout=stdout)
        jobs.append((job, folder))
        return job

    monkeypatch.setattr(windows, "launch", fake)
    tunnel = connector(home)
    async with server:
        try:
            assert await asyncio.wait_for(tunnel.start(port), 5) == origin
            assert await asyncio.wait_for(received, 2) == b""
            ((job, folder),) = jobs
            assert job.alive()
            with pytest.raises(PermissionError):
                (folder / "known_hosts").write_bytes(b"replaced")
            (folder / "signal").unlink()
            await asyncio.wait_for(tunnel.wait_closed(), 4)
        finally:
            await tunnel.stop()
    assert not tunnel.running and not job._reader.is_alive() and not folder.exists()
    assert tunnel._registration.invalid is (end == "rotation")
    assert not list(home.rglob("known_hosts"))
    assert capfd.readouterr() == ("", "") and "private.invalid" not in caplog.text
