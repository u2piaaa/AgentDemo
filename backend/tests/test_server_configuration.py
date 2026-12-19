"""The headless deployment must never take credentials from a desktop .env."""

from contextlib import contextmanager
from io import StringIO
import json
import os
from pathlib import Path
import runpy
import stat
import sys

import httpx2 as httpx
import pytest

from app.core.config import Settings, get_settings
from app.core.server_config import ConfigurationError, read_server_config
from app.local_server import create_local_app
from app import server

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "deploy" / "server"
URL = "postgresql+asyncpg://example:sample-password@127.0.0.1:5433/sample_server"
ORIGIN = "http://127.0.0.1:8787"


@pytest.fixture
def source(tmp_path):
    def write(**extra):
        path = tmp_path / "config.json"
        path.write_text(
            json.dumps({"origin": ORIGIN, "database_url": URL, **extra}), encoding="utf8"
        )
        return str(path)

    return write


@contextmanager
def separate_settings():
    get_settings.cache_clear()
    try:
        yield
    finally:
        get_settings.cache_clear()


def test_initial_setup_is_private_fresh_and_does_not_overwrite(tmp_path):
    initialize = runpy.run_path(str(DEPLOY / "init.py"))["initialize"]
    (tmp_path / "server.example.json").write_bytes((DEPLOY / "server.example.json").read_bytes())
    with pytest.raises(ValueError):
        initialize(tmp_path, 0)
    initialize(tmp_path, 9887)
    private = tmp_path / ".local"
    snapshot = {p.name: p.read_text("utf8").strip() for p in private.iterdir()}
    assert snapshot.keys() == {"server.json", "app-password", "postgres-password"}
    assert len(snapshot["app-password"]) == len(snapshot["postgres-password"]) == 64
    assert snapshot["app-password"] != snapshot["postgres-password"]
    assert snapshot["postgres-password"] not in snapshot["server.json"]
    config = read_server_config(str(private / "server.json"))
    assert config.database_url == (
        f"postgresql+asyncpg://agentdemo_app:{snapshot['app-password']}@db:5432/agentdemo_server"
    )
    assert config.origin == "http://127.0.0.1:9887"
    assert not config.primary.enabled and not config.embedding.enabled
    assert not config.reranker.enabled and config.web_search_provider == "disabled"
    if os.name == "posix":
        assert stat.S_IMODE(private.stat().st_mode) == 0o700
        assert all(stat.S_IMODE(p.stat().st_mode) == 0o644 for p in private.iterdir())
    with pytest.raises(FileExistsError):
        initialize(tmp_path)
    assert snapshot == {p.name: p.read_text("utf8").strip() for p in private.iterdir()}


def test_profile_disables_desktop_sources_and_host_tools(tmp_path, monkeypatch, source):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("LLM_API_KEY=never-import\nWEB_SEARCH_PROVIDER=mock\n")
    monkeypatch.setenv("AGENT_ACCESS_TOKEN", "unrelated-secret")
    monkeypatch.setenv("MCP_CLIENT_ENABLED", "true")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://127.0.0.1:1/fallback")
    monkeypatch.setenv("LLM_CHAT_MODEL", "not-a-server-model")
    monkeypatch.setenv("AGENTDEMO_SERVER_CONFIG", source())
    with separate_settings():
        cfg = server.server_settings()
        assert cfg.environment == "server" and cfg.is_server and cfg.server_origin == ORIGIN
        assert not cfg.agent_access_token and cfg.database_url == URL
        assert not cfg.llm_api_key and not cfg.llm_chat_model
        assert not cfg.mcp_server_enabled and not cfg.mcp_client_active
        assert not cfg.cors_origins and not cfg.cors_origin_regex
        assert cfg.web_search_require_confirmation and not cfg.web_search_fetch_results
        assert cfg.web_search_provider == "disabled"
        assert cfg.plugin_dir == ROOT / "plugins"
        with pytest.raises(RuntimeError, match="app.server"):
            create_local_app(tmp_path)
    assert not Settings(_env_file=None).is_server
    monkeypatch.delenv("AGENTDEMO_SERVER_CONFIG")
    with separate_settings(), pytest.raises(ConfigurationError):
        server.server_settings()


def test_api_credentials_remain_distinct_and_out_of_logs(source):
    config = read_server_config(
        source(
            origin="https://workspace.example:9443",
            llm_base_url="https://chat.example/v1",
            llm_chat_model="reader",
            llm_api_key="fixture-chat-secret",
            llm_options={"protocol": "messages"},
            secondary_llm_base_url="https://second.example/v1",
            secondary_llm_chat_model="writer",
            secondary_llm_api_key="fixture-aux-secret",
            embedding_base_url="https://embed.example/v1",
            embedding_model="vector",
            embedding_api_key="fixture-embed-secret",
            web_search_provider="http-json",
            web_search_base_url="https://search.example",
            web_search_api_key="fixture-search-secret",
        )
    )
    assert config.primary.key == "fixture-chat-secret"
    assert config.secondary.key == "fixture-aux-secret"
    assert config.embedding.key == "fixture-embed-secret"
    assert config.web_search_api_key == "fixture-search-secret"
    assert config.llm_options.protocol == "messages"
    assert "fixture-" not in repr(config) + config.model_dump_json()
    assert "sample-password" not in repr(config) + config.model_dump_json()


@pytest.mark.parametrize(
    "bad",
    [
        "http://host.invalid",
        "http://0.0.0.0:8787",
        "http://127.0.0.1:0",
        "https://a:65536",
        "https://server.invalid:443",
        "https://server.invalid/",
        "https://user@server.invalid",
        "https://server.invalid#ref",
        "https://server.invalid/api",
        "https://server.invalid?query",
        "https://a.invalid,b.invalid",
        "https://*.invalid",
        "https://[invalid",
        "*",
        "",
    ],
)
def test_requires_exact_origin(source, bad):
    with pytest.raises(ConfigurationError, match="origin"):
        read_server_config(source(origin=bad))


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "secret://example",
        "postgresql+asyncpg://postgres:admin@db:5432/test",
        "postgresql+asyncpg://agent:agent@localhost:5432/agent_demo",
        "postgresql://user:password@db:5432/x",
        "postgresql+asyncpg://a:b@db:5432/postgres",
        "postgresql+asyncpg://db:5432/db",
        "postgresql+asyncpg://test:secret@db:bad/db",
        URL + "?host=override.example",
    ],
)
def test_rejects_unsafe_database_without_secret_output(source, bad):
    with pytest.raises(ConfigurationError, match="database_url") as detail:
        read_server_config(source(database_url=bad))
    assert "secret" not in str(detail.value)


@pytest.mark.parametrize(
    "option",
    [
        "plugin_dir",
        "mcp_enabled",
        "desktop_chat_services",
        "agent_access_token",
        "cors_origin_regex",
        "web_search_fetch_results",
        "web_search_require_confirmation",
        "_env_file",
        "is_server",
        "extra",
    ],
)
def test_rejects_extra_fields_before_loading_profiles(source, option):
    with pytest.raises(ConfigurationError, match="Unsupported"):
        read_server_config(source(**{option: "secret"}))


@pytest.mark.parametrize("bad", ["{", "{}", "[]", '{"a":1,"a":2}', '{"origin":"secret"}'])
def test_invalid_config_is_fatal_without_fallback(source, bad, monkeypatch):
    path = Path(source())
    path.write_text(bad, encoding="utf8")
    monkeypatch.setenv("AGENTDEMO_SERVER_CONFIG", str(path))
    with separate_settings(), pytest.raises(ConfigurationError) as exc:
        get_settings()
    assert "secret" not in str(exc.value)
    for invalid in ["", "relative.json", str(path.parent)]:
        with pytest.raises(ConfigurationError):
            read_server_config(invalid)


def test_operator_password_input_needs_explicit_pipe(monkeypatch):
    monkeypatch.setattr(sys, "stdin", StringIO("  unicode passphrase 你好  \r\n"))
    with pytest.raises(ConfigurationError):
        server._password(False)
    assert server._password(True) == "  unicode passphrase 你好  "


async def test_server_routes_restrict_actual_built_site(tmp_path, source, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("export default true")
    (tmp_path / "index.html").write_text('<script type="module" src="/assets/app.js"></script>')
    for name in ["guest.html", "assets/guest-xyz.js", ".env", "assets/map.js.map", "server.json"]:
        (tmp_path / name).write_text("should not leave the server")
    path = source(origin="https://app.example")
    monkeypatch.setenv("AGENTDEMO_SERVER_CONFIG", path)
    with separate_settings():
        server_app = server.create_server_app(tmp_path)
        await verify_serve(server_app, server.server_settings())


async def verify_serve(server_app, cfg):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=server_app), base_url="https://app.example"
    ) as client:
        response = await client.get("/")
        assert (
            response.status_code == 200
            and "frame-ancestors 'none'" in response.headers["content-security-policy"]
        )
        assert "immutable" in (await client.get("/assets/app.js")).headers["cache-control"]
        for name in [
            "guest.html",
            "assets/guest-xyz.js",
            ".env",
            "assets/map.js.map",
            "server.json",
        ]:
            assert (await client.get("/" + name)).status_code == 404
        for headers, status in (
            ({"Host": "other.example"}, 400),
            ({"Host": "app.example:8000"}, 400),
            ({"Origin": "null"}, 403),
            ({"Origin": "https://app.example.invalid"}, 403),
            ([("Origin", cfg.origin), ("Origin", cfg.origin)], 403),
            ({"Sec-Fetch-Site": "same-site"}, 403),
            ({"Origin": cfg.origin}, 200),
            ({"X-Forwarded-Host": "invalid", "X-Forwarded-Proto": "http"}, 200),
        ):
            r = await client.get("/api/auth/status", headers=headers)
            assert r.status_code == status
            assert "access-control-allow-origin" not in r.headers
