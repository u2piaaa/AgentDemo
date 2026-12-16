import json

import httpx
import httpx2
import pytest

from app.core.config import Settings
from app.mcp.client import McpClientManager
from app.mcp.config import active_mcp_config
from app.service_probe import _draft, check


def test_draft_allowlist_never_loads_other_roles_or_profile(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("EMBEDDING_API_KEY=not-a-test-input")
    cfg = _draft(b'{"llm_chat_model":"name","llm_options":"{\\"protocol\\":\\"responses\\"}"}', "primary")
    assert cfg.llm_options.protocol == "responses" and not cfg.embedding_api_key
    for bad in [b'{"EMBEDDING_API_KEY":"bad"}', b'{"MCP_CONFIG_PATH":"bad"}', b'[]', b" " * 140000]:
        with pytest.raises(ValueError):
            _draft(bad, "primary")


@pytest.mark.parametrize("role", ["primary", "secondary", "local", "embedding", "rerank", "search", "remote"])
async def test_unconfigured_probe_never_sends(role):
    assert await check(Settings(_env_file=None), role) == {"code": "config"}


@pytest.mark.parametrize("status,answer,code", [
    (401, "private", "http-401"), (302, "redirect", "http-302"),
    (200, "data: [DONE]\n\n", "format"),
    (200, 'data: {"choices":[{"delta":{"content":"partial"}}]}\n\n', "format"),
    (200, 'data: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: [DONE]\n\n', "ok"),
    (429, "private", "http-429"),
])
async def test_probe_requires_completed_output_uses_no_context_and_never_retries(monkeypatch, status, answer, code):
    hits = []

    def handler(request):
        assert json.loads(request.content)["messages"] == [{"role": "user", "content": "Reply OK."}]
        hits.append(request.url.path)
        return httpx.Response(status, text=answer)

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(handler), **kw))
    cfg = Settings(_env_file=None, llm_base_url="https://service.example/v1", llm_chat_model="name",
                   llm_api_key="credential")
    assert await check(cfg, "primary") == {"code": code}
    assert hits == ["/v1/chat/completions"]


async def test_manual_model_discovery_only_lists_bounded_public_ids(monkeypatch):
    hits = []
    def handler(req):
        hits.append((req.method, req.url.path))
        assert req.headers.get("x-api-key") == "private-token"
        return httpx.Response(200, json={
            "data": [{"id": ident} for ident in ["a", "a", "b\ntext", "private-token", "team/model:2b", "x"*200]],
        })

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(handler), **kw))
    cfg = Settings(_env_file=None, llm_base_url="https://service.example/v1", llm_chat_model="name",
                   llm_api_key="private-token", llm_options={"protocol": "messages"})
    assert await check(cfg, "primary", discover=True) == {"code": "ok", "models": ["a", "team/model:2b"]}
    assert hits == [("GET", "/v1/models")]


async def test_mcp_desktop_connections_never_override_configured_commands_or_export_credentials(tmp_path):
    path = tmp_path / "servers.json"
    path.write_text(json.dumps({"servers": {"other": {"enabled": False, "command": "preserved"}}}))
    cfg = Settings(_env_file=None, mcp_config_path=path, desktop_mcp_services=[
        {"name": "notes", "url": "https://notes.example/mcp", "api_key": "private-token", "auth": "api-key"},
        {"name": "other", "url": "https://other.example/mcp"},
        {"name": "insecure", "url": "http://remote.example/mcp"},
    ])
    captured = []
    async def on_http(req):
        assert req.url.host == "notes.example" and req.headers["api-key"] == "private-token"
        body = json.loads(req.content)
        captured.append(body["method"])
        payload = {"resultType": "complete", "ttlMs": 0, "cacheScope": "private"}
        if body["method"] == "server/discover":
            payload.update(supportedVersions=["2026-07-28"], capabilities={"tools": {}})
        else:
            payload.update(tools=[])
        return httpx2.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": payload})

    config = active_mcp_config(cfg)
    client = McpClientManager(config, http_transport_factory=lambda: httpx2.MockTransport(on_http))
    assert await client.list_tools() == []
    assert captured == ["server/discover", "tools/list"]
    assert client.active_desktop_servers() == {"notes"}
    assert config.servers[0].command == "preserved" and not config.servers[0].enabled
    assert "private-token" not in str(client.list_servers()) + config.model_dump_json() + repr(cfg)
