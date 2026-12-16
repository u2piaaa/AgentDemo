import asyncio
import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.models import Message, MemorySummary
from app.services.model_gateway import ModelGateway
from app.services.plugin_registry import PluginManifest, RegisteredTool, PluginRegistry

pytestmark = pytest.mark.integration
CHAT = "http://fixture/api/conversations/chat/"


def sse(response):
    assert response.status_code == 200, response.text
    pairs = [
        (chunk.split("event: ")[-1].splitlines()[0], json.loads(chunk.split("data: ")[1]))
        for chunk in response.text.replace("\r\n", "\n").split("\n\n")
        if "data: " in chunk
    ]
    assert pairs[-1][0] == "done", pairs[-1]
    return pairs, pairs[-1][1]


@pytest.fixture
def gateway(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_api_key", "private-secret")
    monkeypatch.setattr(settings, "llm_chat_model", "fast")
    monkeypatch.setattr(settings, "llm_extra_models", ["slow", "down"])
    monkeypatch.setattr(settings, "llm_base_url", "https://test.local/v1/private")
    collected = []

    async def reply(self, model_name, prompt, context, history):
        collected.append((model_name, self._build_messages(prompt, context, history)))
        await asyncio.sleep(0.005)
        if model_name == "down":
            raise RuntimeError("secret upstream diagnostics")
        yield f"answer {model_name} <invoke name='test'>private</invoke>"

    monkeypatch.setattr(ModelGateway, "stream_reply", reply)
    return collected


async def seed(client):
    ids = []
    for name, unique in [("湖面", "KK-113"), ("海面", "LL-992")]:
        sid = (await client.post("spaces", json={"name": name})).json()["id"]
        response = await client.post(
            "items",
            json={
                "title": name,
                "content": "项目验收日期 " + unique,
                "space_ids": [sid],
            },
        )
        assert response.status_code == 201
        ids.append(sid)
    return ids


async def test_scope_at_model_boundary_and_no_implicit_widening(ws, gateway):
    c = ws.client
    a, b = await seed(c)
    persona = (
        await c.post(
            "presets",
            json={
                "name": "Reviewer",
                "kind": "persona",
                "instructions": "Use paragraphs",
                "traits": [
                    {"label": "short sentences"},
                    {"label": "private trait", "enabled": False},
                ],
            },
        )
    ).json()
    opts = {"scope": {"mode": "spaces", "space_ids": [a]}, "persona_id": persona["id"]}
    payload = {"message": "项目验收日期", "workspace": opts}
    events, done = sse(await c.post(CHAT + "stream", json=payload))
    assert [v["title"] for v in done["citations"]] == ["湖面"]
    assert done["workspace"]["persona"] == "Reviewer"
    assert done["workspace"]["spaces"][0]["id"] == a
    actual = str(gateway[0])
    assert "KK-113" in actual and "LL-992" not in actual
    assert (
        "Use paragraphs" in actual and "short sentences" in actual and "private trait" not in actual
    )
    assert "invoke" not in str(events)
    cid = done["conversation_id"]
    payload["conversation_id"] = cid
    opts["scope"]["space_ids"] = [b]
    assert (await c.post(CHAT + "stream", json=payload)).status_code == 409
    # Older clients inherit the bound scope instead of falling through to the whole library.
    sse(await c.post(CHAT + "stream", json={"conversation_id": cid, "message": "项目验收日期"}))
    assert "LL-992" not in str(gateway[-1])
    opts["scope"]["space_ids"] = [a, b]
    payload.pop("conversation_id")
    _, both = sse(await c.post(CHAT + "stream", json=payload))
    assert len(both["citations"]) == 2
    ws.uid = ws.other
    assert (await c.post(CHAT + "stream", json=payload)).status_code == 404
    assert len(gateway) == 3


async def test_stateless_bypasses_optional_context_and_tools(ws, gateway, monkeypatch):
    c = ws.client
    await seed(c)
    opts = {"scope": {"mode": "none"}}
    _, first = sse(await c.post(CHAT + "stream", json={"workspace": opts, "message": "secret-879"}))
    cid = first["conversation_id"]
    async with ws.sessions() as db:
        db.add(MemorySummary(conversation_id=UUID(cid), summary="not for the model"))
        await db.commit()

    async def forbidden(*args, **kwargs):
        raise AssertionError("no retrieval, tool planning or compaction permitted")

    for name in (
        "_load_recent_history",
        "_load_active_memory_summaries",
        "_retrieve_context",
        "_plan_next_step",
        "_maybe_update_memory_summary",
    ):
        monkeypatch.setattr("app.agent.runtime.AgentRuntime." + name, forbidden)
    monkeypatch.setattr("app.agent.routes.DirectRoutes.prepare_tool_route", forbidden)
    for method in ("list_resources", "list_prompts", "read_resource", "get_prompt"):
        monkeypatch.setattr("app.mcp.client.McpClientManager." + method, forbidden)
    monkeypatch.setattr("app.services.model_gateway.ModelGateway.decide_tool", forbidden)
    prompt = "Read README.md and find the project date in my files"
    events, done = sse(
        await c.post(
            CHAT + "stream", json={"conversation_id": cid, "workspace": opts, "message": prompt}
        )
    )
    assert gateway[-1][1][1:] == [{"role": "user", "content": prompt}]
    assert not done["citations"] and not done["tool_calls"] and not done["mcp_resources"]
    assert done["workspace"]["history_count"] == 0
    assert "retrieving_context" not in str(events)
    for bad in ({"persona_id": str(uuid4())}, {"semantic": True}, {"scope": {"mode": "spaces"}}):
        response = await c.post(
            CHAT + "stream", json={"message": prompt, "workspace": {**opts, **bad}}
        )
        assert response.status_code == 422


async def test_comparison_partial_failure_and_persistence(ws, gateway):
    c = ws.client
    models = await c.get("models")
    assert "secret" not in models.text and "private" not in models.text
    choices = {m["name"]: m["id"] for m in models.json()["models"]}
    ids = [choices[k] for k in ("down", "fast", "slow")]
    response = await c.post(
        CHAT + "stream", json={"workspace": {"model_ids": ids}, "message": "hi"}
    )
    events, done = sse(response)
    assert len(gateway) == 3 and all(msgs == gateway[0][1] for _, msgs in gateway)
    assert "invoke" not in response.text and "secret upstream" not in response.text
    assert done["answers"][0]["error"] and done["answers"][1]["primary"]
    assert done["model_route"]["model_name"] == "fast"
    assert [name for name, _ in events].count("token") == 1
    async with ws.sessions() as db:
        messages = list(
            await db.scalars(
                select(Message)
                .where(Message.conversation_id == UUID(done["conversation_id"]))
                .order_by(Message.created_at)
            )
        )
        assert len(messages) == 2 and messages[1].metadata_["answers"] == done["answers"]
        assert "answer fast" in messages[1].content and "slow" not in messages[1].content
    for ids in (["bad"], ["default", "default"], ["local", "default"], ["default"] * 4):
        assert (
            await c.post(CHAT + "stream", json={"message": "hi", "workspace": {"model_ids": ids}})
        ).status_code == 422


async def test_local_path_retrieves_without_model_calls(ws, gateway):
    c = ws.client
    a, _ = await seed(c)
    opts = {"scope": {"mode": "spaces", "space_ids": [a]}, "model_ids": ["local"]}
    events, done = sse(
        await c.post(CHAT + "stream", json={"message": "项目验收日期", "workspace": opts})
    )
    assert "KK-113" in str(events) and "LL-992" not in str(events) and gateway == []
    assert done["model_route"]["provider"] == "extractive" and done["citations"]
    opts["scope"] = {"mode": "none"}
    events, _ = sse(
        await c.post(CHAT + "stream", json={"message": "项目验收日期", "workspace": opts})
    )
    assert "KK-113" not in str(events) and gateway == []


def install_read_tool(ws):
    calls = []

    def read(path):
        calls.append(path)
        return {"path": path, "content": "synthetic", "chars": 9}

    manifest = PluginManifest(
        name="read_file",
        description="Read file",
        permission="filesystem_read",
        requires_confirmation=True,
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        entrypoint="tool.py:run",
    )
    tool = RegisteredTool(manifest=manifest, handler=read, base_dir=Path("."))
    registry = PluginRegistry(Path("."))
    registry.get = lambda name: tool if name == "read_file" else None
    registry.list_tools = lambda: [tool]
    ws.app.state.tool_registry = registry
    return calls


async def test_confirm_once_restores_original_routes_and_rejects_stale_scope(ws, gateway):
    c = ws.client
    a, _ = await seed(c)
    calls = install_read_tool(ws)
    ids = [m["id"] for m in (await c.get("models")).json()["models"][:2]]
    opts = {"scope": {"mode": "spaces", "space_ids": [a]}, "model_ids": ids}
    data = {"message": "Read README.md", "workspace": opts}

    async def prepare():
        _, blocked = sse(await c.post(CHAT + "stream", json=data))
        return {
            "conversation_id": blocked["conversation_id"],
            "message": data["message"],
            "approval_id": blocked["tool_calls"][-1]["approval_id"],
            "arguments": {"path": "README.md"},
            "tool_name": "read_file",
        }

    confirmation = await prepare()
    assert not calls and not gateway
    _, done = sse(await c.post(CHAT + "confirm/stream", json=confirmation))
    assert len(calls) == 1 and len(done["answers"]) == 2
    assert done["workspace"]["spaces"][0]["id"] == a
    assert (await c.post(CHAT + "confirm/stream", json=confirmation)).status_code == 409
    other = await prepare()
    await c.put(f"spaces/{a}", json={"name": "modified"})
    assert (await c.post(CHAT + "confirm/stream", json=other)).status_code == 409
    assert len(calls) == 1


async def test_opt_in_persists_a_single_source_linked_episode(ws, gateway):
    c = ws.client
    a, b = await seed(c)
    opts = {"scope": {"mode": "spaces", "space_ids": [a]}, "remember": True}
    url = "http://fixture/api/conversations"
    conversation = (await c.post(url, json={"title": "New", "workspace": opts})).json()
    assert conversation["memory_scope"]["space_ids"] == [a]
    _, done = sse(
        await c.post(
            CHAT + "stream",
            json={
                "conversation_id": conversation["id"],
                "message": "本次议题",
            },
        )
    )
    eid = done["workspace"]["episode_id"]
    detail = (await c.get("items/" + eid)).json()
    assert detail["item"]["space_ids"] == [a]
    assert "本次议题" in detail["content"] and "answer fast" in detail["content"]
    assert detail["item"]["conversation_id"] == conversation["id"]
    assert (await c.put("spaces/" + b, json={"name": "B", "keywords": ["本次议题"]})).json()[
        "episodes"
    ] == 0
    assert (await c.delete(url + "/" + conversation["id"])).status_code == 204
    assert (await c.get("items/" + eid)).status_code == 404
    opts["scope"]["space_ids"].append(b)
    assert (await c.post(url, json={"workspace": opts})).status_code == 422


async def test_import_continuation_is_conversation_only_and_can_lookup_local_history(ws, gateway):
    c = ws.client
    await seed(c)
    messages = [
        {"role": "user", "content": "登记情况"},
        {"role": "assistant", "content": "本项目登记号为 Q-847"},
    ]
    file = json.dumps({"title": "冬日", "messages": messages}, ensure_ascii=False).encode()
    archive = (await c.post("history/import", files={"file": ("one.json", file)})).json()
    fork = (await c.post("history/" + archive["created"][0] + "/continue", json={})).json()
    assert fork["memory_scope"]["mode"] == "conversation"
    assert fork["last_workspace"]["scope"] == fork["memory_scope"]
    payload = {"conversation_id": fork["id"], "message": "这个项目的登记号是什么？"}
    _, done = sse(await c.post(CHAT + "stream", json=payload))
    assert not done["citations"]
    actual = str(gateway[0])
    assert "Q-847" in actual and "KK-113" not in actual and "LL-992" not in actual
    payload["workspace"] = {"scope": fork["memory_scope"], "model_ids": ["local"]}
    first, _ = sse(await c.post(CHAT + "stream", json=payload))
    assert "Q-847" in str(first)
    payload["message"] = "ZX-8899"
    miss, _ = sse(await c.post(CHAT + "stream", json=payload))
    assert "Q-847" not in str(miss)
    assert len(gateway) == 1
    url = "http://fixture/api/knowledge/documents/upload"
    response = await c.post(
        url,
        files={"file": ("private.txt", b"ZX-8899")},
        data={"conversation_id": fork["id"], "embed": "false"},
    )
    assert response.status_code == 200
    _, done = sse(await c.post(CHAT + "stream", json=payload))
    assert [v["title"] for v in done["citations"]] == ["private.txt"]


async def test_selected_documents_balance_fallback_and_ownership(ws, gateway):
    c = ws.client
    ids = []
    for body in [
        "验收 交付 项目 alpha " * 8000,
        "前言" * 1000 + "验收 beta",
        "验收 未选择 gamma",
    ]:
        response = await c.post("items", json={"title": "同名笔记", "content": body})
        assert response.status_code == 201, response.text
        ids.append(response.json()["id"])
    selection = "items/selection?" + "&".join("ids=" + id for id in ids[:2])
    preview = (await c.get(selection)).json()
    assert {item["id"] for item in preview} == set(ids[:2])
    assert all(set(item) == {"id", "title", "version"} for item in preview)
    scope = {"mode": "items", "item_ids": ids[:2]}
    payload = {"workspace": {"scope": scope}, "message": "验收 交付 项目"}
    _, done = sse(await c.post(CHAT + "stream", json=payload))
    assert done["workspace"]["items"] == preview
    assert {item["metadata"]["item_id"] for item in done["citations"]} == set(ids[:2])
    sent = str(gateway[-1])
    assert "alpha" in sent and "beta" in sent and "gamma" not in sent
    payload["message"] = "比较一下"
    _, done = sse(await c.post(CHAT + "stream", json=payload))
    assert {item["metadata"]["item_id"] for item in done["citations"]} == set(ids[:2])
    assert all(item["retrieval_method"] == "selected_excerpt" for item in done["citations"])
    payload["conversation_id"] = done["conversation_id"]
    scope["item_ids"] = ids[1:]
    assert (await c.post(CHAT + "stream", json=payload)).status_code == 409
    payload.pop("conversation_id")
    ws.uid = ws.other
    assert (await c.get(selection)).status_code == 404
    assert (await c.post(CHAT + "stream", json=payload)).status_code == 404
    ws.uid = ws.owner
    await c.delete("items/" + ids[1])
    assert (await c.get(selection)).status_code == 404
    assert (await c.post(CHAT + "stream", json=payload)).status_code == 404
    assert len(gateway) == 2


async def test_selection_editions_and_conflicting_scopes(ws, gateway):
    c = ws.client
    key = (await c.post("items", json={"title": "A", "content": "原版内容"})).json()["id"]
    resp = await c.post(
        f"items/{key}/versions", json={"expected_version": 1, "content": "修订内容"}
    )
    assert resp.status_code == 200
    for mode, version, text in [("first", 1, "原版内容"), ("current", 2, "修订内容")]:
        scope = {"mode": "items", "item_ids": [key], "edition": mode}
        payload = {"workspace": {"scope": scope}, "message": "列举要点"}
        _, done = sse(await c.post(CHAT + "stream", json=payload))
        assert done["workspace"]["items"][0]["version"] == version
        assert done["citations"][0]["content"] == text
        assert text in str(gateway[-1])
    for scope in [
        {"mode": "items"},
        {"mode": "items", "item_ids": [key] * 9},
        {"mode": "items", "item_ids": [key], "space_ids": [key]},
        {"mode": "none", "item_ids": [key]},
    ]:
        payload["workspace"]["scope"] = scope
        assert (await c.post(CHAT + "stream", json=payload)).status_code == 422


async def test_personal_preferences_evidence_toggle_and_stale_edits(ws, gateway):
    c = ws.client
    assert (await c.get("preferences")).json() == {
        "revision": 0, "traits": [], "defaults": None, "memory_enabled": True,
    }
    prompt = "请用列表回答。CTX-966"
    _, done = sse(await c.post(CHAT + "stream", json={"message": prompt, "workspace": {}}))
    conversation = "http://fixture/api/conversations/" + done["conversation_id"]
    user, assistant = (await c.get(conversation + "/messages")).json()
    source = "preferences/sources/" + user["id"]
    assert (await c.get(source)).json()["preview"] == prompt
    assert (await c.get("preferences/sources/" + assistant["id"])).status_code == 404
    trait = {"label": "use lists", "source_message_id": user["id"]}
    changes = {"revision": 0, "traits": [trait, {"label": "Hidden-226", "enabled": False}]}
    ws.uid = ws.other
    assert (await c.put("preferences", json=changes)).status_code == 404
    assert (await c.get(source)).status_code == 404
    ws.uid = ws.owner
    assert (await c.put("preferences", json=changes)).json()["revision"] == 1
    assert (await c.put("preferences", json=changes)).status_code == 409
    data = {
        "name": "technical",
        "kind": "persona",
        "instructions": "cite sources",
        "traits": [{**trait, "label": "more examples"}],
    }
    profile = (await c.post("presets", json=data)).json()
    update = {**data, "expected_updated_at": profile["updated_at"], "name": "writer"}
    path = "presets/" + profile["id"]
    assert (await c.put(path, json=update)).status_code == 200
    assert (await c.put(path, json=update)).status_code == 409
    assert (await c.put(path, json={**data, "traits": [trait, trait]})).status_code == 422
    prefs = {"persona_id": profile["id"], "include_global": True}
    _, done = sse(await c.post(CHAT + "stream", json={"message": "test", "workspace": prefs}))
    actual = str(gateway[-1])
    assert "more examples" in actual and "use lists" in actual and "cite sources" in actual
    assert "Hidden-226" not in actual and "CTX-966" not in actual and user["id"] not in actual
    assert done["workspace"]["global_count"] == 1
    assert "use lists" not in str(done["workspace"])
    for opt in [{"include_global": False}, {"include_global": True, "scope": {"mode": "none"}}]:
        _, done = sse(await c.post(CHAT + "stream", json={"message": "test", "workspace": opt}))
        assert "use lists" not in str(gateway[-1])
        assert done["workspace"]["options"]["include_global"] is False
    assert (await c.delete(conversation)).status_code == 204
    assert (await c.get(source)).status_code == 404
    assert (
        await c.put("preferences", json={"revision": 1, "traits": [{**trait, "enabled": False}]})
    ).status_code == 200
    ws.uid = ws.other
    assert (await c.get("preferences")).json()["revision"] == 0


async def test_new_chat_defaults_are_validated_but_never_expand_the_api_scope(ws, gateway):
    c = ws.client
    a, b = await seed(c)
    options = {"scope": {"mode": "spaces", "space_ids": [b]}, "model_ids": ["local"]}
    payload = {"revision": 0, "defaults": options}
    for forbidden in [
        {"remember": True},
        {"semantic": True},
        {"scope": {"mode": "items", "item_ids": [a]}},
    ]:
        assert (
            await c.put("preferences", json={**payload, "defaults": {**options, **forbidden}})
        ).status_code == 422
    assert (await c.put("preferences", json=payload)).status_code == 200
    defaults = (await c.get("preferences")).json()["defaults"]
    assert defaults["model_ids"] == ["local"]
    assert defaults["scope"]["space_ids"] == [b]
    _, done = sse(
        await c.post(CHAT + "stream", json={"workspace": defaults, "message": "项目验收日期"})
    )
    assert [v["title"] for v in done["citations"]] == ["海面"]
    assert not gateway
    await c.delete("spaces/" + b)
    assert (
        await c.post(CHAT + "stream", json={"workspace": defaults, "message": "项目验收日期"})
    ).status_code == 404
    assert (await c.put("preferences", json={"revision": 1, "defaults": None})).json()[
        "defaults"
    ] is None


async def test_provider_failure_keeps_details_out_of_sse_and_logs(ws, gateway, caplog):
    c = ws.client
    ids = (await c.get("models")).json()["models"]
    down = next(item["id"] for item in ids if item["name"] == "down")
    response = await c.post(
        CHAT + "stream", json={"message": "example", "workspace": {"model_ids": [down]}}
    )
    assert "event: error" in response.text
    assert "secret upstream diagnostics" not in response.text + caplog.text
    chats = (await c.get("http://fixture/api/conversations")).json()
    assert len(chats) == 1
    assert chats[0]["id"] in response.text
    assert "event: done" not in response.text
    assert "event: token" not in response.text


def test_provider_error_mapping_is_safe():
    import httpx
    from app.agent.runtime import AgentRuntime

    request = httpx.Request("POST", "https://example.org/v1?token=secret")
    for code in [401, 403, 429, 503]:
        error = httpx.HTTPStatusError("secret", request=request, response=httpx.Response(code))
        assert "secret" not in AgentRuntime._exception_message(error)
        assert "模型服务" in AgentRuntime._exception_message(error)
    assert "secret" not in AgentRuntime._exception_message(httpx.ConnectError("secret"))


async def test_comparison_progress_is_sanitized_and_primary_follows_selected_order(
    ws, gateway, monkeypatch
):
    async def reply(self, model_name, prompt, context, history):
        if model_name == "slow":
            await asyncio.sleep(0.09)
        yield f"{model_name} <｜DS"
        yield "ML｜invoke>hidden</｜DSML｜invoke>OK"

    monkeypatch.setattr(ModelGateway, "stream_reply", reply)
    slow = (await ws.client.get("models")).json()["models"][1]["id"]
    response = await ws.client.post(
        CHAT + "stream", json={"message": "hello", "workspace": {"model_ids": [slow, "default"]}}
    )
    events, done = sse(response)
    updates = [
        event["comparison"]
        for name, event in events
        if name == "status" and event["label"] == "comparing"
    ]
    assert [u["completed"] for u in updates] == [0, 1, 2]
    assert updates[0]["result"] is None
    assert [m["name"] for m in updates[0]["models"]] == ["slow", "fast"]
    assert updates[1]["result"]["content"] == "fast OK"
    assert not any(word in response.text for word in ["hidden", "DSML", "invoke"])
    assert done["answers"][0]["primary"] and done["answers"][0]["content"] == "slow OK"
    assert [data["text"] for name, data in events if name == "token"] == ["slow OK"]


async def test_run_budget_preempts_stalled_comparison_lane_and_saves_fast_one(
    ws, gateway, monkeypatch
):
    stopped = asyncio.Event()

    async def reply(self, model_name, prompt, context, history):
        if model_name == "slow":
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()
        yield "quick"

    monkeypatch.setattr(ModelGateway, "stream_reply", reply)
    slow = (await ws.client.get("models")).json()["models"][1]["id"]
    monkeypatch.setattr(get_settings(), "agent_run_timeout_seconds", 1.6)
    response = await ws.client.post(
        CHAT + "stream", json={"message": "hello", "workspace": {"model_ids": [slow, "default"]}}
    )
    _, done = sse(response)
    assert stopped.is_set() and done["answers"][0]["error"] == "模型响应超时"
    assert done["answers"][1]["primary"]
    async with ws.sessions() as db:
        saved = await db.scalar(
            select(Message).where(
                Message.conversation_id == UUID(done["conversation_id"]),
                Message.role == "assistant",
            )
        )
        assert saved.content == "quick" and saved.metadata_["answers"] == done["answers"]


async def test_compaction_uses_the_successful_route_without_communication_preferences(
    ws, gateway, monkeypatch
):
    c = ws.client
    monkeypatch.setattr(get_settings(), "agent_memory_message_limit", 1)
    down = next(m for m in (await c.get("models")).json()["models"] if m["name"] == "down")
    await c.put(
        "preferences", json={"revision": 0, "traits": [{"label": "private style", "enabled": True}]}
    )
    seen = []

    async def summarize(self, batch, existing_summary=None):
        seen.append((self.settings.llm_chat_model, self.persona))
        return "A summary."

    monkeypatch.setattr(ModelGateway, "summarize_messages", summarize)
    payload = {
        "message": "hello",
        "workspace": {"include_global": True, "model_ids": [down["id"], "default"]},
    }
    _, done = sse(await c.post(CHAT + "stream", json=payload))
    sse(await c.post(CHAT + "stream", json={**payload, "conversation_id": done["conversation_id"]}))
    assert seen and set(seen) == {("fast", "")}
    assert any("private style" in msgs[0]["content"] for _, msgs in gateway)


async def test_can_use_own_model_or_disable_tools_without_losing_vault_context(
    ws, gateway, monkeypatch
):
    from app.services.workspace_turn import targets

    settings = get_settings()
    monkeypatch.setattr(settings, "local_llm_models", ["Qwen", "Qwen", " "])
    monkeypatch.setattr(settings, "local_llm_base_url", "http://127.0.0.1:8971/v1")
    monkeypatch.setattr(settings, "llm_api_key", "hosted-only")
    choices = targets(settings)
    local = [v for v in choices.values() if v.provider == "loopback"]
    assert len(local) == 1
    route = local[0]
    assert not route.settings.llm_api_key and not route.settings.deepseek_api_key
    assert not route.settings.llm_api_key_required
    c = ws.client
    assert "hosted-only" not in (await c.get("models")).text
    a, _ = await seed(c)

    def forbidden(*args, **kwargs):
        pytest.fail("Do not run planners, plugin inventory or MCP on tool-free turns")

    for name in (
        "_plan_early_confirmable_tool",
        "_plan_next_step",
        "_available_tools_context",
    ):
        monkeypatch.setattr("app.agent.runtime.AgentRuntime." + name, forbidden)
    monkeypatch.setattr("app.agent.routes.DirectRoutes.prepare_tool_route", forbidden)
    for method in ("list_resources", "list_prompts", "read_resource", "get_prompt"):
        monkeypatch.setattr("app.mcp.client.McpClientManager." + method, forbidden)
    monkeypatch.setattr("app.services.model_gateway.ModelGateway.decide_tool", forbidden)
    for opts in (
        {"model_ids": [route.key]},
        {"model_ids": ["default"], "tools_enabled": False},
        {"model_ids": ["default", route.key]},
    ):
        opts["scope"] = {"mode": "spaces", "space_ids": [a]}
        _, done = sse(
            await c.post(
                CHAT + "stream",
                json={
                    "workspace": opts,
                    "message": "项目验收日期 请读取 https://example.com/guide",
                },
            )
        )
        assert done["citations"] and not done["tool_calls"]
        assert "KK-113" in str(gateway[-1]) and "LL-992" not in str(gateway[-1])
    monkeypatch.setattr(settings, "local_llm_base_url", "http://127.0.0.1:8972/v1")
    assert route.key not in targets(settings)


async def test_review_correct_disable_and_remove_summary_without_updating_history(
    ws, gateway, monkeypatch
):
    c = ws.client
    _, done = sse(await c.post(CHAT + "stream", json={"message": "intro", "workspace": {}}))
    cid = done["conversation_id"]
    async with ws.sessions() as db:
        summary = MemorySummary(conversation_id=UUID(cid), summary="outdated marker")
        db.add(summary)
        await db.commit()
        path = "http://fixture/api/memory/summaries/" + str(summary.id)
    stamp = (await c.get(path)).json()["updated_at"]
    patch = {"summary": "revised marker", "expected_updated_at": stamp}
    ws.uid = ws.other
    assert (await c.patch(path, json=patch)).status_code == 404
    ws.uid = ws.owner
    for bad in [" ", "<｜DSML｜invoke name='test'>", "x" * 8001]:
        assert (await c.patch(path, json={**patch, "summary": bad})).status_code == 422
    edited = await c.patch(path, json=patch)
    assert edited.json()["summary"] == "revised marker"
    assert (await c.patch(path, json=patch)).status_code == 409
    opts = {"conversation_id": cid, "workspace": {}, "message": "follow up"}
    _, after = sse(await c.post(CHAT + "stream", json=opts))
    assert "revised marker" in gateway[-1][1][-1]["content"]
    assert after["workspace"]["summary_count"] == 1
    async with ws.sessions() as db:
        messages = await db.scalars(select(Message).where(Message.conversation_id == UUID(cid)))
        assert all("revised marker" not in str(m.metadata_) for m in messages)

    async def blocked(*args, **kwargs):
        pytest.fail("Disabled means neither read nor write")

    with monkeypatch.context() as guard:
        for name in ["_load_active_memory_summaries", "_maybe_update_memory_summary"]:
            guard.setattr("app.agent.runtime.AgentRuntime." + name, blocked)
        _, quiet = sse(
            await c.post(CHAT + "stream", json={**opts, "workspace": {"summaries_enabled": False}})
        )
        assert quiet["workspace"]["summary_count"] == 0 and quiet["workspace"]["history_count"]
        assert "revised marker" not in str(gateway[-1])
    stale = {"expected_updated_at": stamp}
    assert (await c.post(path + "/disable", params=stale)).status_code == 409
    disabled = await c.post(
        path + "/disable", params={"expected_updated_at": edited.json()["updated_at"]}
    )
    assert disabled.json()["disabled"]
    assert (
        await c.patch(path, json={**patch, "expected_updated_at": disabled.json()["updated_at"]})
    ).status_code == 409
    _, after = sse(await c.post(CHAT + "stream", json=opts))
    assert after["workspace"]["summary_count"] == 0
    assert (await c.delete(path, params=stale)).status_code == 409
    assert (
        await c.delete(path, params={"expected_updated_at": disabled.json()["updated_at"]})
    ).status_code == 204
    assert (await c.get(path)).status_code == 404


async def test_long_archive_uses_only_a_matching_earlier_exchange_with_trace(ws, gateway):
    c = ws.client
    threads = []
    for i, key in enumerate(("Amber-871", "Cyan-829")):
        messages = [
            {"role": "user", "content": "最初的档案登记号是什么？"},
            {"role": "assistant", "content": key},
            {"role": "user", "content": "不要误读邻居"},
            {"role": "assistant", "content": "UNRELATED-77"},
            *[
                {"role": "user" if j % 2 == 0 else "assistant", "content": f"summer {j}"}
                for j in range(20)
            ],
        ]
        threads.append({"title": f"Archive {i}", "messages": messages})
    raw = json.dumps(threads, ensure_ascii=False).encode()
    records = (await c.post("history/import", files={"file": ("log.json", raw)})).json()
    archive = records["created"][0]
    branch = (await c.post("history/" + archive + "/continue", json={})).json()
    opts = branch["last_workspace"]
    assert opts["recall_earlier"] and not opts["summaries_enabled"]
    payload = {"conversation_id": branch["id"], "message": "请回忆档案登记号。"}
    _, done = sse(await c.post(CHAT + "stream", json=payload))
    context = str(gateway[-1])
    assert "Amber-871" in context and "Cyan-829" not in context and "UNRELATED-77" not in context
    assert len(done["workspace"]["earlier_ids"]) == 2 and done["workspace"]["history_count"] == 12
    assert "Amber-871" not in str(done["workspace"])
    async with ws.sessions() as db:
        from app.services.earlier_messages import recall

        cid = UUID(branch["id"])
        assert await recall(db, ws.other, cid, payload["message"], 12) is None
        picked = await recall(db, ws.owner, cid, "Amber-871", 12)
        assert picked.ids == done["workspace"]["earlier_ids"]
        assert "档案登记号" in picked.text and "UNRELATED" not in picked.text
    payload["workspace"] = {**opts, "recall_earlier": False}
    _, off = sse(await c.post(CHAT + "stream", json=payload))
    assert "Amber-871" not in str(gateway[-1]) and not off["workspace"].get("earlier_ids")
    payload["workspace"] = {**opts, "model_ids": ["local"]}
    events, _ = sse(await c.post(CHAT + "stream", json=payload))
    assert "Amber-871" in str(events) and "UNRELATED" not in str(events)
    assert len(gateway) == 2


async def test_early_excerpt_requires_explicit_conversation_mode_and_fits_as_a_whole(
    ws, gateway, monkeypatch
):
    from app.workspace_schemas import WorkspaceOptions
    from app.services.earlier_messages import excerpt

    assert not WorkspaceOptions(recall_earlier=True).recall_earlier
    assert not WorkspaceOptions(scope={"mode": "none"}, recall_earlier=True).recall_earlier
    snippet = excerpt("a" * 2000 + "Signal" + "b" * 2000, ["signal"])
    assert "Signal" in snippet and len(snippet) <= 1202
    monkeypatch.setattr(get_settings(), "agent_context_max_chars", 1000)
    monkeypatch.setattr(get_settings(), "agent_memory_message_limit", 2)
    from app.models import Conversation

    async with ws.sessions() as db:
        chat = Conversation(
            user_id=ws.owner, title="test", metadata_={"memory_scope": {"mode": "conversation"}}
        )
        db.add(chat)
        await db.flush()
        for i, content in enumerate(["satellite", "SPLIT" + "x" * 1900, "latest", "OK"]):
            db.add(
                Message(
                    conversation_id=chat.id,
                    role="user" if i % 2 == 0 else "assistant",
                    content=content,
                )
            )
            await db.flush()
        await db.commit()
    _, done = sse(
        await ws.client.post(
            CHAT + "stream",
            json={
                "conversation_id": str(chat.id),
                "workspace": {
                    "scope": {"mode": "conversation"},
                    "recall_earlier": True,
                    "summaries_enabled": False,
                },
                "message": "satellite earlier",
            },
        )
    )
    assert done["workspace"]["earlier_limited"] and not done["workspace"].get("earlier_ids")
    assert "SPLIT" not in str(gateway[-1]) and "latest" in str(gateway[-1])


async def test_auto_routes_once_per_prompt_and_never_combines_service_credentials(
    ws, gateway, monkeypatch
):
    c = ws.client
    settings = get_settings()
    monkeypatch.setattr(settings, "secondary_llm_api_key", "private")
    monkeypatch.setattr(settings, "secondary_llm_base_url", "https://test.local/other")
    monkeypatch.setattr(settings, "secondary_llm_chat_model", "other")
    monkeypatch.setattr(settings, "local_llm_models", ["alpha", "beta"])
    catalog = (await c.get("models")).json()
    primary, loops = catalog["route_groups"]
    assert len(primary) == 3 and len(loops) == 2
    assert "openai" not in primary and not set(primary).intersection(loops)
    auto = {"auto_route": True, "model_ids": primary[:2], "tools_enabled": False}
    url = CHAT + "stream"
    cid = None
    for message, index in (
        ("今天天气？", 0),
        ("帮我逐步推导", 1),
        ("a" * 1200, 1),
        ("短句", 0),
        ("1. alpha\n2. beta\n3. gamma\n4. delta", 1),
        ("debug issue", 1),
    ):
        prompt = {"message": message, "conversation_id": cid}
        if not cid:
            prompt["workspace"] = auto
        events, done = sse(await c.post(url, json=prompt))
        trace = done["workspace"]
        assert trace["auto_choice"]["selected"] == index
        assert trace["options"]["model_ids"] == primary[:2]
        assert [m["id"] for m in trace["models"]] == [primary[index]]
        assert not done.get("answers") and not any("comparison" in event for _, event in events)
        cid = done["conversation_id"]
    assert [m for m, _ in gateway] == ["fast", "slow", "slow", "fast", "slow", "slow"]
    for ids in (
        [],
        ["default"],
        primary,
        ["default", "local"],
        ["default", "openai"],
        [primary[0], loops[0]],
    ):
        bad = {**auto, "model_ids": ids}
        assert (await c.post(url, json={"message": "x", "workspace": bad})).status_code == 422
    assert (
        await c.post(url, json={"message": "x", "workspace": {**auto, "effort": "high"}})
    ).status_code == 422
    _, done = sse(
        await c.post(url, json={"message": "hi", "workspace": {**auto, "model_ids": loops}})
    )
    assert done["workspace"]["models"][0]["provider"] == "loopback"


async def test_frozen_auto_route_keeps_both_candidates_and_does_not_switch_on_resume(
    ws, gateway, monkeypatch
):
    from app.services.workspace_turn import task_workspace, resolve_turn, choose_lane
    from app.workspace_schemas import WorkspaceOptions
    from fastapi import HTTPException

    settings = get_settings()
    keys = (await ws.client.get("models")).json()["route_groups"][0][:2]
    opts = WorkspaceOptions(auto_route=True, model_ids=keys)
    assert choose_lane("甲？乙？丙？")[0] == 1
    async with ws.sessions() as db:
        snapshot = await task_workspace(db, ws.owner, settings, None, opts, "对比分析")
        assert snapshot["auto_choice"]["selected"] == 1
        turn = await resolve_turn(db, ws.owner, settings, opts, snapshot, prompt="hi")
        assert turn.snapshot == snapshot
        assert len(turn.gateways) == 1 and turn.gateways[0].settings.llm_chat_model == "slow"
        with monkeypatch.context() as patch:
            patch.setattr(settings, "llm_base_url", "https://test.local:9010/v1")
            with pytest.raises(HTTPException) as changed:
                await resolve_turn(db, ws.owner, settings, opts, snapshot)
            assert changed.value.status_code == 409
        monkeypatch.setattr(settings, "llm_chat_model", "other")
        with pytest.raises(HTTPException) as exc:
            await resolve_turn(db, ws.owner, settings, opts, snapshot)
        assert exc.value.status_code == 409


async def test_each_model_streams_private_drafts_without_protocol_or_failed_text_in_storage(
    ws, gateway, monkeypatch
):
    async def reply(self, model_name, prompt, context, history):
        yield model_name + " draft-" + "字" * 260
        if model_name == "slow":
            raise RuntimeError("private detail")
        for char in "<｜DSML｜invoke>secret</｜DSML｜invoke>done":
            yield char

    monkeypatch.setattr(ModelGateway, "stream_reply", reply)
    slow = (await ws.client.get("models")).json()["models"][1]["id"]
    response = await ws.client.post(
        CHAT + "stream", json={"message": "hello", "workspace": {"model_ids": [slow, "default"]}}
    )
    events, done = sse(response)
    deltas = [
        data["comparison"]["delta"]
        for name, data in events
        if name == "status" and "delta" in data.get("comparison", {})
    ]
    assert {delta["id"] for delta in deltas} == {slow, "default"}
    assert all(
        delta["text"].startswith("fast" if delta["id"] == "default" else "slow") for delta in deltas
    )
    assert all(word not in response.text for word in ("secret", "DSML", "invoke", "private detail"))
    assert done["answers"][1]["primary"] and done["answers"][1]["content"].endswith("done")
    assert done["answers"][0]["error"] and not done["answers"][0]["content"]
    assert [data["text"] for name, data in events if name == "token"] == [
        done["answers"][1]["content"]
    ]
    async with ws.sessions() as db:
        stored = await db.scalar(
            select(Message).where(
                Message.role == "assistant",
                Message.conversation_id == UUID(done["conversation_id"]),
            )
        )
        assert "slow draft" not in stored.content + json.dumps(stored.metadata_)


async def test_delayed_confirmation_uses_only_original_unchanged_history_and_summary(
    ws, gateway, monkeypatch
):
    calls = install_read_tool(ws)
    c = ws.client
    opts = {"scope": {"mode": "conversation"}, "model_ids": ["default"], "recall_earlier": True}
    cid = UUID(
        (await c.post("http://fixture/api/conversations", json={"workspace": opts})).json()["id"]
    )
    async with ws.sessions() as db:
        summary = MemorySummary(conversation_id=cid, summary="original-summary")
        old = Message(conversation_id=cid, role="user", content="original-question")
        db.add_all([summary, old])
        await db.commit()
        original, sid = old.id, summary.id
    prompt = "Read README.md"
    _, pending = sse(
        await c.post(
            CHAT + "stream",
            json={"conversation_id": str(cid), "workspace": opts, "message": prompt},
        )
    )
    aid = pending["tool_calls"][-1]["approval_id"]
    async with ws.sessions() as db:
        approval = await db.get(Message, UUID(aid))
        refs = approval.metadata_["continuation"]["context_refs"]
        assert list(refs["messages"]) == [str(original)]
        assert list(refs["summaries"]) == [str(sid)]
        assert "original-summary" not in str(approval.metadata_)
        current = await db.get(MemorySummary, sid)
        current.summary = "changed-after-approval"
        db.add_all(
            [
                Message(conversation_id=cid, role="user", content=f"later-private-{i} README.md")
                for i in range(16)
            ]
        )
        db.add(MemorySummary(conversation_id=cid, summary="new-summary"))
        await db.commit()

    from app.agent.runtime import AgentRuntime

    def no_maintenance(*args):
        raise AssertionError("a delayed approval must not compact newer messages")

    monkeypatch.setattr(AgentRuntime, "_maybe_update_memory_summary", no_maintenance)
    payload = {
        "conversation_id": str(cid),
        "message": prompt,
        "approval_id": aid,
        "arguments": {"path": "README.md"},
        "tool_name": "read_file",
    }
    _, done = sse(await c.post(CHAT + "confirm/stream", json=payload))
    assert len(calls) == len(gateway) == 1
    material = str(gateway)
    assert "original-question" in material
    assert all(
        marker not in material
        for marker in ["later-private", "new-summary", "changed-after-approval", "original-summary"]
    )
    assert done["workspace"]["history_count"] == 1 and done["workspace"]["summary_count"] == 0
    assert "earlier_ids" not in done["workspace"]


async def test_follow_up_with_identical_settings_moves_chat_to_top(ws, gateway):
    c = ws.client
    api = "http://fixture/api/conversations"
    data = {"workspace": {"model_ids": ["local"]}, "message": "note"}
    _, first = sse(await c.post(CHAT + "stream", json=data))
    _, other = sse(await c.post(CHAT + "stream", json=data))
    assert (await c.get(api)).json()[0]["id"] == other["conversation_id"]
    sse(await c.post(CHAT + "stream", json={**data, "conversation_id": first["conversation_id"]}))
    assert (await c.get(api)).json()[0]["id"] == first["conversation_id"]
    assert (await c.get("history")).json()["items"][0]["id"] == first["conversation_id"]


async def test_queued_semantic_requests_do_not_follow_service_changes(ws, gateway):
    from app.services.workspace_turn import task_workspace, resolve_turn
    from app.workspace_schemas import WorkspaceOptions
    from fastapi import HTTPException

    settings = get_settings().model_copy(update={
        "embedding_base_url": "https://embed.example/a", "embedding_model": "embed",
        "embedding_api_key": "private-key", "rag_rerank_url": "http://localhost:9000/rerank",
        "rag_rerank_mode": "api", "rag_rerank_model": "rank",
    })
    opts = WorkspaceOptions(model_ids=["default"], semantic=True)
    async with ws.sessions() as db:
        snapshot = await task_workspace(db, ws.owner, settings, None, opts, "资料查询")
        assert "private-key" not in str(snapshot) and "embed.example" not in str(snapshot)
        rotated = settings.model_copy(update={"embedding_api_key": "rotated"})
        await resolve_turn(db, ws.owner, rotated, opts, snapshot)
        for update in (
            {"embedding_base_url": "https://embed.example/b"}, {"embedding_model": "other"},
            {"rag_rerank_url": "http://localhost:9050/rerank"}, {"rag_rerank_model": "new"},
        ):
            with pytest.raises(HTTPException) as changed:
                await resolve_turn(db, ws.owner, settings.model_copy(update=update), opts, snapshot)
            assert changed.value.status_code == 409
