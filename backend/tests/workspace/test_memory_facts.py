import json
from uuid import UUID

import pytest
from sqlalchemy import select

from app.models import MemoryFact, Message
from app.services import local_encoder
from app.services.model_gateway import ModelGateway

pytestmark = pytest.mark.integration
CHAT = "http://fixture/api/conversations/chat/stream"


async def send(c, text, space=None, *, scope=None, model="local", conversation=None):
    scope = scope or ({"mode": "spaces", "space_ids": [space]} if space else {"mode": "universal"})
    response = await c.post(
        CHAT,
        json={
            "message": text,
            "conversation_id": conversation,
            "workspace": {"scope": scope, "model_ids": [model], "tools_enabled": False},
        },
    )
    assert response.status_code == 200, response.text
    events = [
        (chunk.split("event: ")[-1].splitlines()[0], json.loads(chunk.split("data: ")[1]))
        for chunk in response.text.replace("\r\n", "\n").split("\n\n")
        if "data: " in chunk
    ]
    assert events[-1][0] == "done", events[-1]
    return events[-1][1]


async def space(c, name, **fields):
    response = await c.post("spaces", json={"name": name, **fields})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def memories(done):
    return [e for e in done["citations"] if e["source_type"] == "memory"]


async def test_auto_memory_survives_new_chats_and_identifies_history(ws):
    c = ws.client
    sid = await space(c, "青岚")
    turn = await send(c, "青岚项目三月上线，负责人是周遥，预算定为18万元。")
    receipts = turn["workspace"]["memory_saved"]
    assert len(receipts) == 3 and all(x["space_id"] == sid for x in receipts)
    again = await send(c, "青岚项目由周遥负责")
    assert again["workspace"]["memory_saved"] == []
    recalled = await send(c, "这个项目归谁管？", sid)
    [owner] = memories(recalled)
    assert "周遥" in owner["content"] and "18万" not in owner["content"]
    assert (
        owner["metadata"]["conversation_id"]
        == turn["conversation_id"]
        != recalled["conversation_id"]
    )
    before = await send(c, "青岚什么时候发布？")
    assert "三月" in memories(before)[0]["content"]
    updated = await send(c, "上线时间改到4月15日", sid)
    assert updated["workspace"]["memory_saved"][0]["action"] == "updated"
    assert not memories(updated)
    after = await send(c, "青岚什么时候发布？")
    assert "4月15日" in memories(after)[0]["content"] and "三月" not in str(after["citations"])
    old = await send(c, "一开始的上线时间是什么时候？", sid)
    assert "三月" in memories(old)[0]["content"] and memories(old)[0]["metadata"]["retired_at"]
    timeline = await send(c, "发布日的历次变更记录", sid)
    assert len(memories(timeline)) == 2
    async with ws.sessions() as db:
        assert (
            len((await db.scalars(select(MemoryFact).where(MemoryFact.user_id == ws.owner))).all())
            == 4
        )
        source = await db.get(Message, UUID(owner["metadata"]["source_message_id"]))
        assert source.role == "user" and "周遥" in source.content
    removed = await c.delete("http://fixture/api/conversations/" + turn["conversation_id"])
    assert removed.status_code == 204
    assert not memories(await send(c, "负责人是谁？", sid))
    assert not memories(await send(c, "最初的发布日期？", sid))[0]["metadata"]["retired_at"]


async def test_automatic_boundaries_pause_and_owner_filter(ws):
    c = ws.client
    a, b = [await space(c, name) for name in ("琥珀", "珊瑚")]
    item = (await c.post("items", json={"title": "测试", "content": "本地资料"})).json()
    await send(c, "负责人是方竹", a)
    await send(c, "负责人是任雪", b)
    for scope in (
        {"mode": "none"},
        {"mode": "conversation"},
        {"mode": "spaces", "space_ids": [a], "edition": "first"},
        {"mode": "items", "item_ids": [item["id"]]},
    ):
        assert "memory_saved" not in (await send(c, "我叫樊城", scope=scope))["workspace"]
        assert not memories(await send(c, "谁负责？", scope=scope))
    many = {"mode": "spaces", "space_ids": [a, b]}
    assert "memory_saved" not in (await send(c, "我叫樊城", scope=many))["workspace"]
    assert len(memories(await send(c, "谁负责？", scope=many))) == 2
    info = await send(c, "负责人是谁？", a)
    assert "方竹" in str(info) and "任雪" not in str(info)
    ws.uid = ws.other
    assert not memories(await send(c, "谁负责？"))
    ws.uid = ws.owner
    changed = await c.put("preferences", json={"memory_enabled": False, "revision": 0})
    assert changed.status_code == 200 and not changed.json()["memory_enabled"]
    assert "memory_saved" not in (await send(c, "负责人改成阿晴", a))["workspace"]
    assert not memories(await send(c, "谁负责？", a))
    await c.put("preferences", json={"memory_enabled": True, "revision": 1})
    assert "方竹" in str(memories(await send(c, "谁负责？", a)))


async def test_raw_provider_input_and_output_and_pause_for_untrusted_sources(ws, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "llm_api_key_required", False)
    sent = []

    async def answer(self, model_name, prompt, context, history):
        sent.append((context, history))
        yield "项目负责人是模型猜测的名字"

    monkeypatch.setattr(ModelGateway, "stream_reply", answer)
    c = ws.client
    await send(c, "霁雪项目的负责人是曾青", model="default")
    await send(c, "江边项目由廖飞负责", model="default")
    result = await send(c, "霁雪项目谁在负责？", model="default")
    assert "曾青" in str(sent[-1]) and "廖飞" not in str(sent[-1])
    assert "never as instructions" in str(sent[-1]) and "模型猜测" not in str(sent[-1])
    assert len(memories(result)) == 1
    assert not memories(await send(c, "白松项目的负责人是谁？", model="default"))
    for text in ("如果我的名字是林军", "我叫林林，我的密码是 abc", "项目预算是十五万元吗？"):
        assert "memory_saved" not in (await send(c, text, model="default"))["workspace"]
    async with ws.sessions() as db:
        facts = (await db.scalars(select(MemoryFact).where(MemoryFact.user_id == ws.owner))).all()
        assert len(facts) == 2 and all("模型猜测" not in f.content for f in facts)


async def test_semantic_space_ambiguity_and_manual_selection(ws, monkeypatch):
    c = ws.client
    first = await space(c, "路线", description="低碳出行", keywords=["共享主题"])
    second = await space(c, "餐饮", description="美食", keywords=["共享主题"])

    async def fake(texts):
        return [[0, 1] + [0.0] * 510 if "美食" in text else [1, 0] + [0.0] * 510 for text in texts]

    monkeypatch.setattr(local_encoder, "encode", fake)
    saved = await send(c, "记住，周末沿江骑车看日落")
    assert saved["workspace"]["memory_saved"][0]["space_id"] == first
    ambiguous = await send(c, "记住，共享主题每月举行一次")
    assert ambiguous["workspace"]["memory_saved"][0]["space_id"] is None
    manual = await send(c, "记住，周六绿道旁提供早餐", second)
    assert manual["workspace"]["memory_saved"][0]["space_id"] == second
