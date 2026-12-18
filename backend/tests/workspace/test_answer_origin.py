"""A model selection is not evidence that a model wrote the displayed reply."""

from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import select

from app.agent.nodes import AgentGraphNodes
from app.agent.runtime import AgentRuntime
from app.core.config import get_settings
from app.models import Conversation, Message
from app.services.model_gateway import ModelRoute
from app.workspace_schemas import WorkspaceOptions
from app.services.plugin_registry import PluginManifest, PluginRegistry, RegisteredTool
from test_runtime import CHAT, gateway as gateway, seed, sse

pytestmark = pytest.mark.integration


async def test_runtime_reply_and_subsequent_generated_reply_have_distinct_origins(ws, gateway):
    opts = {"model_ids": ["default"], "tools_enabled": True}
    events, done = sse(await ws.client.post(CHAT + "stream", json={
        "message": "你有哪些工具？", "workspace": opts,
    }))
    assert not gateway
    assert any(k == "status" and v.get("model") == "runtime" for k, v in events)
    assert done["workspace"]["answer_origin"] == "runtime"
    assert done["workspace"]["models"][0]["name"] == "fast"
    assert done["model_route"]["provider"] == "runtime"
    assert done["citations"] == []
    cid = done["conversation_id"]

    _, followup = sse(await ws.client.post(CHAT + "stream", json={
        "message": "请写一首关于春天的短诗", "workspace": opts, "conversation_id": cid,
    }))
    assert len(gateway) == 1
    assert "answer_origin" not in followup["workspace"]
    async with ws.sessions() as db:
        rows = list(await db.scalars(select(Message).where(
            Message.conversation_id == UUID(cid), Message.role == "assistant",
        ).order_by(Message.created_at)))
    assert len(rows) == 2
    assert rows[0].metadata_["workspace"]["answer_origin"] == "runtime"
    assert "answer_origin" not in rows[1].metadata_["workspace"]
    assert rows[0].model_name == "本机直接返回"
    assert rows[1].model_name == "fast"


@pytest.mark.parametrize("case", ["fetch_off", "empty_search", "failed_search"])
async def test_diagnostics_stay_in_chat_without_becoming_library_answers(ws, gateway, monkeypatch, case):
    c = ws.client
    space, _ = await seed(c)
    opts = {"scope": {"mode": "spaces", "space_ids": [space]}, "remember": True,
            "model_ids": ["default"], "tools_enabled": True}
    message = "请读取网页并总结 https://example.org/KK-113"
    if case != "fetch_off":
        message = "请联网搜索 KK-113 的最新新闻"
        monkeypatch.setattr(get_settings(), "web_search_require_confirmation", False)

        def search(**kwargs):
            if case == "failed_search":
                raise ValueError("upstream unavailable")
            return {"results": []}

        registry = PluginRegistry(Path("."))
        registry.register_tool(RegisteredTool(
            manifest=PluginManifest(
                name="web_search", description="Search synthetic sources", permission="network",
                entrypoint="local:search", requires_confirmation=False,
                parameters={"type": "object", "properties": {"query": {"type": "string"}}},
            ), handler=search, base_dir=Path("."),
        ))
        ws.app.state.tool_registry = registry
    _, done = sse(await c.post(CHAT + "stream", json={"message": message, "workspace": opts}))
    assert not gateway
    if case != "fetch_off":
        expected = "success" if case == "empty_search" else "failed"
        assert done["tool_calls"][0]["result"]["status"] == expected
    assert not done.get("web_sources") and not done["citations"]
    assert done["workspace"]["answer_origin"] == "runtime"
    assert "episode_id" not in done["workspace"]
    assert done["workspace"]["capture_skipped"] == "no_result"
    assert (await c.get("spaces")).json()[0]["episodes"] == 0
    async with ws.sessions() as db:
        saved = await db.scalar(select(Message).where(
            Message.conversation_id == UUID(done["conversation_id"]), Message.role == "assistant",
        ))
        assert saved.content.strip()
        assert saved.metadata_["workspace"]["capture_skipped"] == "no_result"
        assert saved.metadata_["tool_calls"] == done["tool_calls"]
    _, followup = sse(await c.post(CHAT + "stream", json={
        "conversation_id": done["conversation_id"], "message": "请回答项目验收日期", "workspace": opts,
    }))
    assert followup["workspace"]["episode_id"]
    assert "capture_skipped" not in followup["workspace"]


@pytest.mark.parametrize("enrich", [False, True])
async def test_only_a_reply_using_the_search_results_is_auto_saved(ws, gateway, monkeypatch, enrich):
    """An earlier step with sources must not qualify a later diagnostic for indexing."""
    space, _ = await seed(ws.client)
    opts = WorkspaceOptions(scope={"mode": "spaces", "space_ids": [space]}, remember=True,
                            model_ids=["default"], tools_enabled=True)
    monkeypatch.setattr("app.agent.events.get_stream_writer", lambda: lambda event: None)
    url = "https://example.org/info"
    async with ws.sessions() as db:
        chat = Conversation(user_id=ws.owner)
        db.add(chat)
        await db.flush()
        runtime = AgentRuntime(db, None, user_id=ws.owner)
        await runtime.prepare_workspace(opts)
        nodes = AgentGraphNodes(runtime)
        state = {
            "message": "请查阅相关资料。", "conversation_id": chat.id, "trace_id": "probe",
            "workspace": runtime.turn.snapshot, "route": ModelRoute("fast", "fixture", "test"),
            "tool_calls": [
                {"tool_name": "web_search", "result": {"status": "success", "output": {"results": [
                    {"url": url, "title": "记录", "snippet": "可核查的会议摘要"},
                ]}}},
                {"tool_name": "mcp.fetch.fetch" if enrich else "mcp.local.read",
                 "provider": "mcp_server", "search_enrichment": enrich, "arguments": {"url": url},
                 "result": {"status": "failed"}},
            ],
        }
        state.update(await nodes.generate_answer(state))
        saved = await nodes.save_assistant_message(state)
        row = await db.scalar(select(Message).where(Message.conversation_id == chat.id))
        assert row.metadata_["web_sources"][0]["url"] == url
        assert ("可核查的会议摘要" in row.content) == enrich
        assert ("episode_id" in saved["workspace"]) == enrich
        assert ("capture_skipped" in saved["workspace"]) != enrich
        assert not gateway
