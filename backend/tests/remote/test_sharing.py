import asyncio
import re
import socket
from unittest.mock import AsyncMock

from fastapi import HTTPException
import httpx
import pytest
from pydantic import ValidationError

from app.core.loopback import listeners
from app.remote import service
from app.remote.service import RemoteService, Start
from app.remote.tunnel import TunnelError


@pytest.mark.parametrize(
    "changes",
    [
        {"origin": "http://visitor.example.org"},
        {"origin": "https://127.0.0.1"},
        {"origin": "https://visitor.example.org?secret=1"},
        {"origin": "https://u:p@visitor.example.org"},
        {"origin": "https://guest.example.test/./"},
        {"origin": "https://invalid.localhost"},
        {"origin": "https://[::1]"},
        {"origin": "https://localhost"},
        {"origin": "https://guest.example.test:99999"},
        {"origin": "https://guest.exa mple.test"},
        {"port": 443},
        {"port": 65536},
        {"port": 8000},
        {"port": 5173},
        {"port": 5432},
        {"port": None},
        {"confirmed": False},
        {"confirmed": 1},
        {"mode": "quick"},
        {"mode": "tunnl_gg"},
        {"mode": "ssh"},
        {"transport": "auto"},
        {"transport": "http2"},
        {"transport": None},
        {"minutes": 1},
        {"minutes": 15.0},
        {"command": "other"},
        {"tunnel_url": "https://other.example.org"},
    ],
)
def test_only_explicit_and_bounded_settings(custom, changes):
    with pytest.raises(ValidationError):
        Start.model_validate(custom.model_dump() | changes)


@pytest.mark.parametrize(
    "transport", [None, False, 1, ["http2"], "quic", "HTTP2", "http2 --url http://example.test"]
)
def test_quick_rejects_other_transports(transport):
    with pytest.raises(ValidationError):
        Start(mode="quick", confirmed=True, transport=transport)


@pytest.mark.parametrize("port", [22, 6000, 6667, 10080])
def test_only_browser_facing_port_must_pass_fetch_port_check(custom, port):
    with pytest.raises(ValidationError, match="浏览器"):
        Start(**(custom.model_dump() | {"origin": f"https://guest.example.test:{port}"}))
    assert Start(**(custom.model_dump() | {"port": 10080})).port == 10080


def test_normalized_origin(custom):
    assert (
        Start(**(custom.model_dump() | {"origin": "https://EXAMPLE.org:443/"})).origin
        == "https://example.org"
    )
    assert (
        Start(**(custom.model_dump() | {"origin": "https://visit.example.org:8443"})).origin
        == "https://visit.example.org:8443"
    )


@pytest.fixture
async def remote(tmp_path, dist, monkeypatch):
    monkeypatch.setattr(service, "connector_status", AsyncMock(return_value="missing"))
    monkeypatch.setattr(service, "openssh_status", AsyncMock(return_value="missing"))
    host = RemoteService(tmp_path, dist, (15170, 18000))
    try:
        yield host
    finally:
        await host.shutdown()


async def until(host, expected):
    async with asyncio.timeout(4):
        while True:
            status = await host.status()
            if status["state"] == expected:
                return status
            if status["state"] == "error" and expected != "error":
                pytest.fail(status["message"])
            await asyncio.sleep(0.02)


def ephemeral(custom):
    with listeners(0) as held:
        return custom.model_copy(update={"port": held[0].getsockname()[1]})


def released(port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) != 0


async def test_custom_listener_and_credential_lifetime(remote, custom):
    assert (await remote.status())["state"] == "off"
    config = ephemeral(custom)
    first = await remote.start(config)
    assert first["state"] == "starting" and first["code"]
    opened = await until(remote, "active")
    assert opened["url"] == config.origin and opened["port"] == config.port
    assert first["transport"] is opened["transport"] is None
    assert "code" not in opened and not released(config.port)
    with pytest.raises(HTTPException):
        await remote.start(config)
    fresh = await remote.invite(first["share_id"])
    assert first["code"] != fresh["code"]
    headers = {
        "host": config.origin[8:],
        "x-forwarded-proto": "https",
        "origin": config.origin,
        "x-agentdemo-visitor": "1",
    }
    async with httpx.AsyncClient(
        base_url=f"http://127.0.0.1:{config.port}", trust_env=False
    ) as client:
        assert (await client.get("/")).status_code == 403
        response = await client.get("/", headers=headers)
        assert response.status_code == 200 and "guest.js" in response.text
        assert (await client.get("/api/auth/status", headers=headers)).status_code == 404

        async def redeem(code):
            return await client.post("/visit/join", headers=headers, json={"code": code})

        assert (await redeem(first["code"])).status_code == 401
        assert (await redeem(fresh["code"])).status_code == 200
    assert (await remote.status())["guests"] == 1
    previous = remote.visit
    closed = await remote.stop(opened["share_id"])
    assert not previous.visitors and previous.closed
    assert closed["state"] == "off" and closed["url"] is None and closed["share_id"] is None
    assert released(config.port)
    second = await remote.start(config)
    assert second["share_id"] != first["share_id"]
    await until(remote, "active")
    for old_action in (remote.stop, remote.invite):
        with pytest.raises(HTTPException) as rejected:
            await old_action(first["share_id"])
        assert rejected.value.status_code == 409
    assert (await remote.status())["state"] == "active"
    remote.revoke()
    assert not remote.visit.active
    await remote.shutdown()
    assert released(config.port)


async def test_occupied_port_untouched_and_restart_after_error(remote, custom):
    with listeners(0) as held:
        port = held[0].getsockname()[1]
        await remote.start(custom.model_copy(update={"port": port}))
        err = await until(remote, "error")
        assert "端口" in err["message"] and not err["url"] and not err["share_id"]
        assert not released(port)
    assert released(port)
    await remote.start(ephemeral(custom))
    await until(remote, "active")
    remote.visit.expires = 0
    await until(remote, "off")
    await remote.shutdown()
    assert remote.visit is None


async def test_invalid_program_port_model_or_dist_does_not_listen(remote, custom):
    for config in (
        Start(mode="quick", confirmed=True),
        custom.model_copy(update={"port": 15170}),
        custom.model_copy(update={"model_id": "not-in-catalog"}),
    ):
        with pytest.raises(HTTPException):
            await remote.start(config)
    remote.dist = remote.home
    with pytest.raises(HTTPException) as bad_build:
        await remote.start(custom)
    assert bad_build.value.status_code == 503
    assert remote.visit is None


class FakeTunnel:
    running = False
    port = None

    def __init__(self, home):
        self.starting = asyncio.Event()
        self.go = asyncio.Event()
        self.stopped = asyncio.Event()
        self.url = "https://controlled-test.trycloudflare.com"

    async def start(self, port, *, transport):
        self.transport = transport
        self.starting.set()
        self.port = port
        assert not released(port)
        await self.go.wait()
        self.running = True
        return self.url

    async def stop(self):
        self.stopped.set()
        self.running = False
        assert not released(self.port)


SSH_ROUTES = {
    "localhost_run": (
        "LocalhostRunTunnel",
        "https://aabbccddeeff0011.app.lhr.life",
        "localhost.run",
    ),
    "tunnl_gg": ("TunnlGG", "https://happy-tiger-a1b2c3d4.tunnl.gg", "tunnl.gg"),
}


@pytest.fixture(params=SSH_ROUTES)
def ssh_mode(request):
    return request.param


@pytest.mark.parametrize(
    "changes",
    [
        {"confirmed": False},
        {"confirmed": "yes"},
        {"port": 17837},
        {"origin": "https://visit.example.test"},
        {"transport": "auto"},
        {"transport": "http2"},
        {"forward": "127.0.0.1:8000"},
        {"ssh": "ssh.exe"},
        {"key": "untrusted"},
        {"provider": "custom"},
        {"command": "other"},
    ],
)
def test_ssh_requires_explicit_consent_and_fixed_options(ssh_mode, changes):
    payload = {"mode": ssh_mode, "confirmed": True}
    assert Start.model_validate(Start(**payload).model_dump()) == Start(**payload)
    with pytest.raises(ValidationError):
        Start.model_validate(payload | changes)


@pytest.mark.parametrize("availability", ["missing", "unverified", "unsupported", "exception"])
async def test_ssh_rechecks_system_feature_before_listening(remote, ssh_mode, availability):
    service.openssh_status.return_value = "ready"
    assert (await remote.status())["openssh"] == "ready"
    if availability == "exception":
        service.openssh_status.side_effect = RuntimeError("private path")
    else:
        service.openssh_status.return_value = availability
    with pytest.raises(HTTPException) as exc:
        await remote.start(Start(mode=ssh_mode, confirmed=True))
    assert exc.value.status_code == 409 and "OpenSSH" in exc.value.detail
    if availability != "missing":
        assert SSH_ROUTES[ssh_mode][2] in exc.value.detail
    assert service.openssh_status.await_count == 2
    assert not remote.visit and not remote._task
    status = await remote.status()
    assert "private path" not in str(status)
    assert status["openssh"] == ("unverified" if availability == "exception" else availability)


async def test_refresh_rechecks_files_without_opening_a_tunnel(remote):
    first = await remote.status()
    assert first["openssh"] == first["connector"] == "missing"
    service.openssh_status.return_value = "ready"
    service.connector_status.return_value = "ready"
    assert await remote.status() == first
    refreshed = await remote.status(refresh=True)
    assert refreshed["openssh"] == refreshed["connector"] == "ready"
    assert await remote.status() == refreshed
    assert service.openssh_status.await_count == service.connector_status.await_count == 2
    assert refreshed["state"] == "off" and not remote._task and not remote.visit


class FakeSSH(FakeTunnel):
    def __init__(self, home, mode):
        super().__init__(home)
        self.url = SSH_ROUTES[mode][1]

    async def start(self, port):
        return await super().start(port, transport=None)


@pytest.mark.parametrize(
    "event",
    ["cancel", "close", "shutdown", "expiry", "dropped", "untrusted", "quick_domain", "other_ssh"],
)
async def test_ssh_owns_only_visitor_port_and_grants(remote, monkeypatch, ssh_mode, event):
    service.openssh_status.return_value = "ready"
    tunnel = FakeSSH(remote.home, ssh_mode)
    (alternate,) = SSH_ROUTES.keys() - {ssh_mode}
    never = AsyncMock()
    monkeypatch.setattr(service, SSH_ROUTES[alternate][0], never)
    monkeypatch.setattr(service, SSH_ROUTES[ssh_mode][0], lambda _: tunnel)
    info = await remote.start(Start(mode=ssh_mode, confirmed=True))
    assert info["connector"] == "missing" and info["openssh"] == "ready"
    assert info["state"] == "starting" and not info["url"] and info["transport"] is None
    await asyncio.wait_for(tunnel.starting.wait(), timeout=2)
    assert tunnel.port not in (5173, 5432, 8000, *remote.reserved)
    room = remote.visit
    if event == "cancel":
        await remote.stop(info["share_id"])
    elif event in {"untrusted", "quick_domain", "other_ssh"}:
        if event == "quick_domain":
            tunnel.url = "https://aabbccddeeff0011.trycloudflare.com"
        elif event == "other_ssh":
            tunnel.url = SSH_ROUTES[alternate][1]
        else:
            tunnel.url += ".example.test"
        tunnel.go.set()
        status = await until(remote, "error")
        assert not status["url"] and tunnel.url not in str(status)
    else:
        tunnel.go.set()
        opened = await until(remote, "active")
        assert opened["url"] == tunnel.url and opened["mode"] == ssh_mode
        assert opened["issue"] is None
        assert "code" not in opened and opened["transport"] is None
        room.join(info["code"])
        assert (await remote.status())["guests"] == 1
        pending = (await remote.invite(info["share_id"]))["code"]
        if event == "dropped":
            tunnel.running = False
            assert "断开" in (await until(remote, "error"))["message"]
        elif event == "expiry":
            room.deadline = 0
            await until(remote, "off")
        elif event == "shutdown":
            await remote.shutdown()
        else:
            await remote.stop(info["share_id"])
        with pytest.raises(HTTPException):
            room.join(pending)
    await remote.shutdown()
    never.assert_not_called()
    assert room.closed and not room.visitors and not room.invite_id
    assert released(tunnel.port) and tunnel.stopped.is_set() and remote.visit is None


@pytest.mark.parametrize("reason", ["ssh_connect", "ssh_timeout", "ssh_address", "ssh_unverified"])
async def test_ssh_errors_never_attempt_another_provider(remote, monkeypatch, ssh_mode, reason):
    service.openssh_status.return_value = "ready"
    service.connector_status.return_value = "ready"
    tunnel = FakeSSH(remote.home, ssh_mode)
    attempts = []

    async def fail(port):
        attempts.append(port)
        tunnel.port = port
        raise TunnelError(reason)

    tunnel.start = fail
    other = AsyncMock()
    monkeypatch.setattr(service, "QuickTunnel", other)
    (alternate,) = SSH_ROUTES.keys() - {ssh_mode}
    monkeypatch.setattr(service, SSH_ROUTES[alternate][0], other)
    connector, _, provider = SSH_ROUTES[ssh_mode]
    monkeypatch.setattr(service, connector, lambda _: tunnel)
    info = await remote.start(Start(mode=ssh_mode, confirmed=True))
    status = await until(remote, "error")
    other.assert_not_called()
    assert attempts == [tunnel.port] and tunnel.stopped.is_set()
    assert status["issue"] == reason
    assert status["message"] == service.ISSUES[reason].format(provider=provider)
    assert provider in status["message"]
    assert SSH_ROUTES[alternate][2] not in status["message"]
    assert not status["url"] and not status["share_id"] and info["code"] not in str(status)


async def test_quick_transport_is_scoped_to_a_single_share(remote, monkeypatch):
    monkeypatch.setattr(service, "connector_status", AsyncMock(return_value="ready"))
    for options in ({"transport": "http2"}, {}, {"transport": "auto"}):
        tunnel = FakeTunnel(remote.home)
        monkeypatch.setattr(service, "QuickTunnel", lambda _: tunnel)
        expected = options.get("transport", "auto")
        first = await remote.start(Start(mode="quick", confirmed=True, **options))
        assert first["transport"] == expected and first["url"] is None
        await asyncio.wait_for(tunnel.starting.wait(), timeout=2)
        assert tunnel.transport == expected
        tunnel.go.set()
        assert (await until(remote, "active"))["transport"] == expected
        assert (await remote.invite(first["share_id"]))["transport"] == expected
        assert (await remote.stop(first["share_id"]))["transport"] is None
        assert released(tunnel.port)


@pytest.mark.parametrize("event", ["close", "cancel", "dropped", "wrong_host", "shutdown"])
async def test_quick_tunnel_owns_only_visitor_port(remote, monkeypatch, event):
    tunnel = FakeTunnel(remote.home)
    monkeypatch.setattr(service, "connector_status", AsyncMock(return_value="ready"))
    monkeypatch.setattr(service, "QuickTunnel", lambda _: tunnel)
    response = await remote.start(Start(mode="quick", confirmed=True))
    await asyncio.wait_for(tunnel.starting.wait(), timeout=2)
    assert tunnel.port not in (5173, 5432, 8000, *remote.reserved)
    assert (await remote.status())["url"] is None
    if event == "cancel":
        await remote.stop(response["share_id"])
    else:
        if event == "wrong_host":
            tunnel.url = "https://unapproved.example.test"
        tunnel.go.set()
        if event == "wrong_host":
            await until(remote, "error")
        else:
            assert (await until(remote, "active"))["url"] == tunnel.url
            if event == "dropped":
                tunnel.running = False
                assert "断开" in (await until(remote, "error"))["message"]
            elif event == "shutdown":
                await remote.shutdown()
            else:
                await remote.stop(response["share_id"])
    assert released(tunnel.port) and tunnel.stopped.is_set() and remote.visit is None


@pytest.mark.parametrize(
    ("reason", "transport", "description"),
    [
        ("quick_rate_limit", "auto", "429"),
        ("quick_rate_limit", "http2", "429"),
        ("quick_rejected", "auto", "拒绝"),
        ("quick_unavailable", "auto", "暂时无法"),
        ("quick_setup", "auto", "建立隧道前退出"),
        ("timeout", "auto", "尝试 TCP"),
        ("timeout", "http2", "TCP 7844"),
    ],
)
async def test_quick_provisioning_failure_closes_before_notifying_owner(
    remote, custom, monkeypatch, reason, transport, description
):
    tunnel = FakeTunnel(remote.home)
    attempts = []

    async def reject(port, *, transport):
        attempts.append(transport)
        tunnel.port = port
        raise TunnelError(reason)

    alternate = AsyncMock()
    monkeypatch.setattr(service, "LocalhostRunTunnel", alternate)
    monkeypatch.setattr(service, "TunnlGG", alternate)
    service.openssh_status.return_value = "ready"
    monkeypatch.setattr(tunnel, "start", reject)
    monkeypatch.setattr(service, "connector_status", AsyncMock(return_value="ready"))
    monkeypatch.setattr(service, "QuickTunnel", lambda _: tunnel)
    response = await remote.start(Start(mode="quick", confirmed=True, transport=transport))
    status = await until(remote, "error")
    alternate.assert_not_called()
    assert attempts == [transport] and status["transport"] is None
    assert description in status["message"] and "自管隧道" in status["message"]
    if reason == "quick_rate_limit":
        assert "切换协议无法解除限制" in status["message"]
        assert status["issue"] == "quick_rate_limit"
        assert "tunnl.gg" in status["message"] and "localhost.run" in status["message"]
    if transport == "http2":
        assert "尝试 TCP" not in status["message"]
    assert tunnel.stopped.is_set() and released(tunnel.port)
    assert not status["share_id"] and not status["url"] and not status["invite_id"]
    assert "code" not in status and response["code"] not in str(status)
    # No automatic retries. A different route still works without restarting the app.
    assert (await remote.start(ephemeral(custom)))["issue"] is None
    assert (await until(remote, "active"))["issue"] is None
    await remote.shutdown()


@pytest.mark.parametrize(
    "outcome", ["installed", "cancel", "shutdown", "checksum", "rate_limit", "unexpected"]
)
async def test_installer_progress_and_no_automatic_start(remote, monkeypatch, outcome):
    started = asyncio.Event()
    go = asyncio.Event()

    async def install(home, *, progress):
        progress(100, 500)
        started.set()
        await go.wait()
        if outcome == "installed":
            service.connector_status.return_value = "ready"
        elif outcome == "unexpected":
            raise RuntimeError("never disclose")
        else:
            raise TunnelError(outcome)

    monkeypatch.setattr(service, "install_connector", install)
    info = await remote.install()
    assert info["state"] == "installing" and remote.visit is None
    install_id = info["install_id"]
    assert re.fullmatch("[a-f0-9]{32}", install_id)
    await asyncio.wait_for(started.wait(), 2)
    active = await remote.status()
    assert active["install_id"] == install_id
    assert active["download"] == {"received": 100, "total": 500}
    with pytest.raises(HTTPException):
        await remote.install()
    if outcome == "cancel":
        assert "取消" in (await remote.cancel_install(install_id))["message"]
    elif outcome == "shutdown":
        await remote.shutdown()
    else:
        go.set()
    result = await until(
        remote, "off" if outcome in ("installed", "cancel", "shutdown") else "error"
    )
    assert result.get("install_id") is None
    assert not result["download"] and not result["url"] and "never disclose" not in str(result)
    if outcome == "installed":
        assert result["connector"] == "ready"
        assert (await remote.cancel_install(install_id))["connector"] == "ready"
        with pytest.raises(HTTPException):
            await remote.install()


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"install_id": None},
        {"install_id": 1},
        {"install_id": "A" * 32},
        {"install_id": "g" * 32},
        {"install_id": "0" * 31},
        {"install_id": "0" * 33},
        {"install_id": "f" * 32 + "\n"},
        {"install_id": "f" * 32, "share_id": "a" * 32},
    ],
)
def test_cancel_install_requires_only_a_well_formed_install_id(payload):
    with pytest.raises(ValidationError):
        service.CancelInstall.model_validate(payload)


async def test_old_window_cannot_cancel_a_new_download(remote, monkeypatch):
    starts = asyncio.Queue()

    async def install(home, *, progress):
        starts.put_nowait(progress)
        await asyncio.Event().wait()

    monkeypatch.setattr(service, "install_connector", install)
    first = await remote.install()
    old_progress = await asyncio.wait_for(starts.get(), 2)
    old_id = (await remote.status())["install_id"]
    assert old_id == first["install_id"]
    assert (await remote.cancel_install(old_id))["state"] == "off"

    second = await remote.install()
    progress = await asyncio.wait_for(starts.get(), 2)
    new_id = second["install_id"]
    assert new_id != old_id
    progress(200, 500)
    old_progress(499, 500)
    # Another window's delayed click must only observe the replacement download.
    stale = await remote.cancel_install(old_id)
    assert stale["state"] == "installing" and stale["install_id"] == new_id
    assert stale["download"] == {"received": 200, "total": 500}
    assert (await remote.status())["message"] is None
    assert "取消" in (await remote.cancel_install(new_id))["message"]


@pytest.mark.parametrize("already_cancelled", [False, True])
async def test_slow_cancel_verification_cannot_undo_a_later_success(
    remote, monkeypatch, already_cancelled
):
    paused, resume, complete = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def install(home, *, progress):
        await complete.wait()

    async def verify(home):
        if not paused.is_set():
            paused.set()
            await resume.wait()
            return "missing"
        return "ready" if complete.is_set() else "missing"

    monkeypatch.setattr(service, "install_connector", install)
    first = await remote.install()
    if already_cancelled:
        await remote.cancel_install(first["install_id"])
        second = await remote.install()
        remote._checked -= 31  # A late window's status request also rechecks an expired cache.
    monkeypatch.setattr(service, "connector_status", verify)
    cancel = asyncio.create_task(remote.cancel_install(first["install_id"]))
    try:
        await asyncio.wait_for(paused.wait(), 2)
        if not already_cancelled:
            second = await remote.install()
        assert second["install_id"] != first["install_id"]
        complete.set()
        installed = await until(remote, "off")
        assert installed["connector"] == "ready"
    finally:
        resume.set()
        await asyncio.gather(cancel, return_exceptions=True)
    assert cancel.result()["connector"] == "ready"
    assert await remote.status() == installed


async def test_interrupted_cancel_cannot_leave_a_finished_install_visible(remote, monkeypatch):
    checking = asyncio.Event()

    async def install(home, *, progress):
        await asyncio.Event().wait()

    async def verify(home):
        checking.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(service, "install_connector", install)
    first = await remote.install()
    with monkeypatch.context() as checking_disk:
        checking_disk.setattr(service, "connector_status", verify)
        cancel = asyncio.create_task(remote.cancel_install(first["install_id"]))
        await asyncio.wait_for(checking.wait(), 2)
        cancel.cancel()
        with pytest.raises(asyncio.CancelledError):
            await cancel
    service.connector_status.return_value = "ready"
    status = await remote.status()
    assert status["state"] == "off" and status.get("install_id") is None
    assert status["download"] is None and status["connector"] == "ready"


async def test_concurrent_installer_cannot_replace_listener_task(remote, monkeypatch, custom):
    paused = asyncio.Event()
    resume = asyncio.Event()

    async def status(path):
        if not paused.is_set():
            paused.set()
            await resume.wait()
        return "missing"

    monkeypatch.setattr(service, "connector_status", status)
    job = asyncio.create_task(remote.install())
    await asyncio.wait_for(paused.wait(), 2)
    await remote.start(ephemeral(custom))
    worker = remote._task
    resume.set()
    with pytest.raises(HTTPException):
        await job
    assert worker is remote._task and (await until(remote, "active"))["mode"] == "custom"


async def test_shutdown_blocks_even_a_start_already_waiting_for_connector(
    remote, custom, monkeypatch
):
    entered, release = asyncio.Event(), asyncio.Event()

    async def inspect(home):
        entered.set()
        await release.wait()
        return "missing"

    monkeypatch.setattr(service, "connector_status", inspect)
    job = asyncio.create_task(remote.start(ephemeral(custom)))
    await asyncio.wait_for(entered.wait(), 4)
    remote.begin_shutdown()
    release.set()
    with pytest.raises(HTTPException, match="客户端正在关闭"):
        await job
    with pytest.raises(HTTPException, match="客户端正在关闭"):
        await remote.install()
    assert remote.visit is None


async def test_host_revokes_before_draining_other_requests(remote, custom, monkeypatch):
    from types import SimpleNamespace

    from app.local_server import WorkspaceServer
    import uvicorn

    first = await remote.start(ephemeral(custom))
    await until(remote, "active")
    room = remote.visit
    app = SimpleNamespace(state=SimpleNamespace(remote=remote))
    server = WorkspaceServer(uvicorn.Config(app, log_config=None))

    async def drain(server, sockets=None):
        assert not room.active
        with pytest.raises(HTTPException):
            room.join(first["code"])
        with pytest.raises(HTTPException):
            await remote.start(custom)

    monkeypatch.setattr(uvicorn.Server, "shutdown", drain)
    await server.shutdown()
