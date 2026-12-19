"""Server boundaries with an in-memory ASGI client and no external services."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException

from app import main
from app.api.routes import auth
from app.core.config import Settings, get_settings
from app.db.database import get_session
from app.services.plugin_registry import PluginManifest, RegisteredTool
from app.services.tool_executor import ToolExecutor

ORIGIN = "https://workspace.example"
PLUGINS = Path(__file__).resolve().parents[2] / "plugins"


@pytest.fixture
def server(monkeypatch, tmp_path):
    monkeypatch.setattr(Settings, "server_origin", property(lambda _: ORIGIN))
    settings = get_settings()
    monkeypatch.setattr(settings, "plugin_dir", tmp_path)
    monkeypatch.setattr(settings, "agent_access_token", "")
    monkeypatch.setattr(settings, "web_search_provider", "disabled")
    monkeypatch.setattr(main.TaskScheduler, "start", lambda self: None)
    return settings


def client(app):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers={"Origin": ORIGIN}
    )


async def test_no_server_registration_docs_cors_or_echo_of_invalid_credentials(server):
    app = main.create_app()
    app.dependency_overrides[get_session] = lambda: None
    # Even a mistakenly attached desktop component must not be advertised.
    app.state.local_access = object()
    async with client(app) as api:
        status = await api.get("/api/auth/status")
        assert status.json() == {"required": False, "server": True, "registration": False}
        assert status.headers["cache-control"] == "no-store"
        for path in ("/docs", "/redoc", "/openapi.json", "/api/auth/local/current"):
            assert (await api.get(path)).status_code == 404
        preflight = await api.options(
            "/api/auth/login",
            headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
        )
        assert "access-control-allow-origin" not in preflight.headers
        secret = "synthetic-passphrase-marker"
        payload = {"username": "reader", "password": secret}
        for body in ({"json": payload}, {"content": b"{"}):
            rejected = await api.post("/api/auth/register", **body)
            assert rejected.status_code == 404
            assert secret not in rejected.text
        for invalid in ({"password": secret}, {**payload, "password": secret * 6}):
            rejected = await api.post("/api/auth/login", json=invalid)
            assert rejected.status_code == 422
            assert secret not in rejected.text
            assert rejected.headers["cache-control"] == "no-store"


async def test_server_rejects_desktop_credentials_before_opening_database(server):
    async def database():
        pytest.fail("No database lookup should be needed to reject a desktop credential")

    app = main.create_app()
    app.state.local_access = object()
    app.dependency_overrides[get_session] = database
    bearer = {"Authorization": "Bearer local." + "x" * 43}
    async with client(app) as api:
        rejected = await api.get("/api/auth/me", headers=bearer)
        assert rejected.status_code == 401
        assert "x-agentdemo-reopen" not in rejected.headers
        assert (await api.post("/api/auth/logout", headers=bearer)).status_code == 401
    with pytest.raises(HTTPException) as refused:
        await auth.create_user_session(None, None, local=True)
    assert refused.value.status_code == 403


async def test_normal_app_keeps_registration_and_docs():
    app = main.create_app()
    app.dependency_overrides[get_session] = lambda: None
    async with client(app) as api:
        assert (await api.get("/api/auth/status")).json() == {"required": False}
        assert (await api.get("/docs")).status_code == 200
        assert (await api.post("/api/auth/register", json={})).status_code == 422


@pytest.mark.parametrize("provider", ["disabled", "mock"])
async def test_server_avoids_python_plugins_and_mcp_discovery(server, monkeypatch, provider):
    def forbidden(*args):
        pytest.fail("Server must not load arbitrary plugin code or MCP configuration")

    monkeypatch.setattr(main, "active_mcp_config", forbidden)
    monkeypatch.setattr(main.PluginRegistry, "_load_manifest", forbidden)
    monkeypatch.setattr(server, "web_search_provider", provider)
    monkeypatch.setattr(server, "plugin_dir", PLUGINS)
    app = main.create_app()
    app.dependency_overrides[auth.get_current_user] = lambda: SimpleNamespace(id=uuid4())
    audit = SimpleNamespace(add=Mock(), commit=AsyncMock())
    app.dependency_overrides[get_session] = lambda: audit
    async with main.lifespan(app), client(app) as api:
        for kind in ("servers", "resources", "prompts"):
            assert (await api.get(f"/api/mcp/{kind}")).json() == []
        assert (await api.post("/api/mcp/refresh")).json() == []
        assert (await api.get("/api/mcp/resources?server_name=files")).status_code == 404
        for name in (
            "read_file",
            "search_files",
            "list_dir",
            "mcp.files.read",
            "mcp_ref.files.resource",
        ):
            response = await api.post(f"/api/tools/{name}/run", json={"confirmed": True})
            assert response.status_code == 404
        tools = (await api.get("/api/tools")).json()
        search = "/api/tools/web_search/run"
        payload = {"arguments": {"query": "sample"}}
        if provider == "disabled":
            assert tools == []
            assert (await api.post(search, json=payload)).status_code == 404
            return
        assert [row["name"] for row in tools] == ["web_search"]
        assert tools[0]["requires_confirmation"]
        assert (await api.post(search, json=payload)).json()["approval_required"]
        result = (await api.post(search, json={**payload, "confirmed": True})).json()
        assert result["status"] == "success" and result["output"]["provider"] == "mock"
        assert [call.args[0].status for call in audit.add.call_args_list] == ["failed", "success"]
        assert audit.commit.await_count == 2
        invalid = {"arguments": {"query": "sample", "settings": {}}, "confirmed": True}
        assert (await api.post(search, json=invalid)).json()["status"] == "failed"
        # A queued call must not carry authority across a change of search policy.
        tool = app.state.tool_registry.get("web_search")
        tool.manifest.requires_confirmation = False
        assert (await api.post(search, json=payload)).json()["approval_required"]
        monkeypatch.setattr(server, "web_search_provider", "disabled")
        blocked = await api.post(search, json={**payload, "confirmed": True})
        assert blocked.json()["error"] == "Tool is disabled"


async def test_server_ignores_retargeted_manifest_and_never_imports_its_entrypoint(
    server, monkeypatch
):
    monkeypatch.setattr(server, "web_search_provider", "mock")
    home = server.plugin_dir / "web_search"
    home.mkdir()
    original = (PLUGINS / "web_search" / "manifest.json").read_text(encoding="utf-8")
    (home / "manifest.json").write_text(
        original.replace("tool.py:run", "other.py:run"), encoding="utf-8"
    )
    (home / "other.py").write_text("raise AssertionError('external code')", encoding="utf-8")
    app = main.create_app()
    async with main.lifespan(app):
        assert app.state.tool_registry.list_tools() == []
        app.state.plugin_registry.load()
        assert app.state.tool_registry.list_tools() == []


@pytest.mark.parametrize(
    "provider,name",
    [("local_plugin", "read_file"), ("local_plugin", "web_search"), ("mcp_server", "web_search")],
)
async def test_server_executor_denies_and_audits_even_confirmed_stale_tools(
    server, provider, name, monkeypatch
):
    monkeypatch.setattr(server, "web_search_provider", "mock")
    handler = Mock()
    remote = SimpleNamespace(call_tool=AsyncMock())
    tool = RegisteredTool(
        manifest=PluginManifest(name=name, description="Test", entrypoint="tool.py:run"),
        handler=handler,
        base_dir=server.plugin_dir,
        provider=provider,
        server_name="files",
        provider_tool_id=name,
        client=remote,
    )
    audit = SimpleNamespace(add=Mock(), commit=AsyncMock())
    response = await ToolExecutor().run(tool, {}, session=audit, confirmed=True)
    assert response.status == "failed" and response.error == "Tool is disabled"
    assert not response.approval_required
    assert audit.add.call_args.args[0].trace_id == response.trace_id
    audit.commit.assert_awaited_once()
    handler.assert_not_called()
    remote.call_tool.assert_not_awaited()
