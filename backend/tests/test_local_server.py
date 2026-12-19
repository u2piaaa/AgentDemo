from contextlib import contextmanager
from pathlib import Path
import socket
from unittest.mock import AsyncMock, Mock

import asyncpg
import httpx
import pytest

from app import local_server
from app.api.routes.health import readiness
from app.core import loopback


def build_assets(root: Path):
    (root / "index.html").write_text(
        '<html lang="zh"><script src="/assets/app.js"></script><body>AgentDemo</body></html>'
    )
    (root / "assets").mkdir()
    (root / "assets" / "app.js").write_text("export const test = 1")


async def test_local_assets_and_private_routes_share_one_origin(tmp_path):
    build_assets(tmp_path)
    transport = httpx.ASGITransport(app=local_server.create_local_app(tmp_path))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:5173") as client:
        response = await client.get("/")
        assert "AgentDemo" in response.text
        assert response.headers["cache-control"] == "no-cache"
        assert "connect-src 'self'" in response.headers["content-security-policy"]
        assert response.headers["referrer-policy"] == "no-referrer"
        script = await client.get("/assets/app.js")
        assert script.headers["content-type"].startswith("text/javascript")
        assert "immutable" in script.headers["cache-control"]
        assert (await client.get("/assets/missing.js")).status_code == 404
        assert (await client.get("/%2e%2e/.env")).status_code == 404
        assert (await client.get("/api/health")).json() == {"status": "ok"}
        assert (
            await client.get("/api/health", headers={"Host": "outside.invalid"})
        ).status_code == 400
        for path in ("/api/conversations", "/api/workspace/spaces"):
            denied = await client.get(path)
            assert denied.status_code == 401
            assert denied.headers["cache-control"] == "no-store"


def test_missing_build_has_actionable_instruction(tmp_path):
    with pytest.raises(FileNotFoundError, match="npm run build"):
        local_server.create_local_app(tmp_path)


def test_partially_built_frontend_is_rejected(tmp_path):
    build_assets(tmp_path)
    (tmp_path / "assets" / "app.js").unlink()
    with pytest.raises(FileNotFoundError, match="npm run build"):
        local_server.create_local_app(tmp_path)


@pytest.mark.parametrize("usable", [True, False])
def test_browser_listener_releases_blocked_allocations_and_keeps_the_selected_socket(
    monkeypatch, usable
):
    reserved = []
    released = []

    @contextmanager
    def candidate(port):
        assert port == 0 and len(reserved) == len(released)
        chosen = 18080 if usable and reserved else 10080
        sock = Mock()
        sock.getsockname.return_value = ("127.0.0.1", chosen)
        reserved.append(sock)
        try:
            yield [sock]
        finally:
            released.append(sock)

    monkeypatch.setattr(loopback, "listeners", candidate)
    if usable:
        with loopback.browser_listener() as sockets:
            assert sockets == reserved[1:] and sockets[0].getsockname()[1] == 18080
            assert released == reserved[:1]
    else:
        with pytest.raises(OSError, match="浏览器"):
            with loopback.browser_listener():
                pytest.fail("a browser-blocked port must never be selected")
        assert len(reserved) == 16
    assert released == reserved


def test_duplicate_and_occupied_ports_never_start_another_listener():
    with local_server.listeners(0, 0) as sockets:
        assert len(sockets) == 1
        host, port = sockets[0].getsockname()
        assert host == "127.0.0.1"
        with pytest.raises(OSError, match=str(port)):
            with local_server.listeners(0, port):
                pytest.fail("reserved port was accepted")
        with socket.create_connection((host, port), timeout=2):
            pass
    with pytest.raises(ValueError, match="端口"):
        with local_server.listeners(-1):
            pytest.fail("invalid port was accepted")


@pytest.mark.parametrize("ready", [True, False])
async def test_preflight_happens_before_one_lifespan(monkeypatch, tmp_path, ready):
    build_assets(tmp_path)
    app = local_server.create_local_app(tmp_path)
    monkeypatch.setattr(local_server, "create_local_app", lambda: app)
    probe = AsyncMock(return_value={"status": "ready"} if ready else {"status": "unavailable"})
    monkeypatch.setattr(local_server, "readiness", probe)
    serve = AsyncMock()
    dispose = AsyncMock()
    config = Mock(wraps=local_server.uvicorn.Config)
    monkeypatch.setattr(local_server.uvicorn, "Config", config)
    monkeypatch.setattr(local_server.uvicorn.Server, "serve", serve)
    monkeypatch.setattr(local_server, "engine", type("Engine", (), {"dispose": dispose}))
    if ready:
        await local_server.run(0, 0, check=True)
        serve.assert_not_awaited()
        probe.assert_awaited_once()
        dispose.assert_awaited_once()
        probe.reset_mock()
        dispose.reset_mock()
        await local_server.run(0, 0, home=tmp_path)
        serve.assert_awaited_once()
        assert config.call_args.kwargs["timeout_graceful_shutdown"] == 30
        assert len(serve.await_args.kwargs["sockets"]) == 1
    else:
        with pytest.raises(RuntimeError, match="PostgreSQL"):
            await local_server.run(0, 0)
        serve.assert_not_awaited()
    probe.assert_awaited_once()
    dispose.assert_awaited_once()


async def test_readiness_hides_driver_authentication_errors():
    session = AsyncMock()
    session.execute.side_effect = asyncpg.InvalidPasswordError("sensitive connection detail")
    result = await readiness(session)
    assert result.status_code == 503
    assert b"sensitive" not in result.body
