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
    return {**events[-1][1], "reply_text": "".join(e["text"] for k, e in events if k == "token")}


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
    monkeypatch.setattr(get_settings(), "llm_base_url", "http://127.0.0.1:9000/v1")
    monkeypatch.setattr(get_settings(), "llm_chat_model", "chat")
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


async def test_corrections_revision_forget_and_revoked_citations(ws):
    from fastapi import HTTPException
    from app.core.config import get_settings
    from app.services.workspace_turn import validate_pending_workspace

    c = ws.client
    first = await space(c, "小河")
    await send(c, "项目预算定为17万元", first)
    citation = await send(c, "经费有多少？", first)
    cid = UUID(citation["conversation_id"])
    async with ws.sessions() as db:
        await validate_pending_workspace(db, ws.owner, get_settings(), citation, cid)
    result = (await c.get("memories", params={"space_id": first, "q": "预算"})).json()
    assert result["total"] == 1
    [entry] = result["items"]
    target = "memories/" + entry["id"]
    edit = {"content": "项目预算定为19万元", "revision": 1}
    ws.uid = ws.other
    assert (await c.get("memories")).json()["total"] == 0
    assert (await c.patch(target, json=edit)).status_code == 404
    assert (await c.delete(target + "?revision=1")).status_code == 404
    ws.uid = ws.owner
    assert (await c.patch(target, json={**edit, "content": "密码 abc"})).status_code == 422
    changed = (await c.patch(target, json=edit)).json()
    assert changed["quote"] == entry["content"] and changed["revision"] == 2
    assert "19万" in str(memories(await send(c, "成本上限？", first)))
    assert (await c.patch(target, json=edit)).status_code == 409
    assert (await c.delete(target + "?revision=1")).status_code == 409
    async with ws.sessions() as db:
        with pytest.raises(HTTPException, match="审批中的记忆"):
            await validate_pending_workspace(db, ws.owner, get_settings(), citation, cid)
    assert (await c.delete(target + "?revision=2")).status_code == 204
    assert (await c.get("memories")).json()["total"] == 0
    assert not memories(await send(c, "经费？", first))
    assert (await c.post("memories/preview")).json()["items"] == []


async def test_project_correction_moves_graph_recall_and_timeline_without_rewriting_source(ws):
    c = ws.client
    a, b = await space(c, "青岚"), await space(c, "星海")
    await send(c, "青岚项目的负责人是林夏。", a)
    [original] = (await c.get("memories")).json()["items"]
    target = "memories/" + original["id"]
    edit = {"content": "星海项目的负责人是周遥。", "space_id": b, "revision": 1}
    changed = (await c.patch(target, json=edit)).json()
    assert changed["subject"] == "星海" and changed["space_id"] == b
    for key in ("quote", "message_id", "conversation_id", "recorded_at", "category"):
        assert changed[key] == original[key]
    assert not (await c.get("knowledge-map", params={"space_id": a})).json()["sources"]
    [node] = (await c.get("knowledge-map", params={"space_id": b})).json()["sources"]
    assert node["id"] == original["id"] and node["revision"] == 2
    labels = {link["label"] for link in node["links"]}
    assert {"星海", "周遥"} <= labels and "青岚" not in labels
    assert not memories(await send(c, "青岚项目的负责人是谁？"))
    [answer] = memories(await send(c, "星海项目的负责人是谁？"))
    assert answer["content"] == edit["content"]

    updated = await send(c, "星海项目的负责人改成韩宁。", b)
    assert updated["workspace"]["memory_saved"][0]["action"] == "updated"
    current, earlier = (await c.get("memories", params={"focus": original["id"]})).json()["items"]
    assert "韩宁" in current["content"] and not current["retired_at"]
    assert earlier["id"] == original["id"] and earlier["retired_at"]
    assert earlier["content"] == edit["content"] and earlier["quote"] == original["quote"]
    assert (await c.delete(target + "?revision=2")).status_code == 204
    assert not (await c.post("memories/preview")).json()["items"]


async def test_correction_of_inherited_subject_survives_later_short_edits(ws):
    c = ws.client
    sid = await space(c, "项目汇总")
    await send(c, "青岚项目预算12万元，负责人是林夏。", sid)
    [owner] = (await c.get("memories", params={"q": "负责人"})).json()["items"]
    assert owner["content"] == "青岚 · 负责人是林夏"
    target = "memories/" + owner["id"]
    for revision, content in enumerate(("星海 · 负责人是周遥", "负责人是韩宁", "韩宁"), 1):
        edit = {"content": content, "revision": revision}
        changed = (await c.patch(target, json=edit)).json()
        assert changed["subject"] == "星海" and changed["space_id"] == sid
    [remaining] = (await c.get("memories", params={"q": "青岚"})).json()["items"]
    assert remaining["category"] == "budget"
    duplicate = await send(c, "星海项目的负责人是韩宁。", sid)
    assert not duplicate["workspace"]["memory_saved"]
    removed = await c.delete("http://fixture/api/conversations/" + duplicate["conversation_id"])
    assert removed.status_code == 204
    assert (await c.delete(target + "?revision=4")).status_code == 204
    assert not (await c.post("memories/preview")).json()["items"]


@pytest.mark.parametrize("move", [False, True])
async def test_project_correction_conflict_does_not_overwrite_either_fact(ws, move):
    c = ws.client
    a, b = (await space(c, "青岚"), await space(c, "星海")) if move else (None, None)
    await send(c, "青岚项目的负责人是林夏。", a)
    [original] = (await c.get("memories")).json()["items"]
    await send(c, "星海项目的负责人是韩宁。", b)
    before = (await c.get("memories")).json()
    edit = {"content": "星海项目的负责人是周遥。", "revision": 1}
    if move:
        edit["space_id"] = b
    response = await c.patch("memories/" + original["id"], json=edit)
    assert response.status_code == 409
    assert (await c.get("memories")).json() == before


async def test_correction_does_not_duplicate_an_earlier_value_from_the_same_message(ws):
    c = ws.client
    await send(c, "青岚项目的负责人是林夏。星海项目的负责人是韩宁。")
    [original] = (await c.get("memories", params={"q": "青岚"})).json()["items"]
    await send(c, "星海项目的负责人是周遥。")
    [current] = (await c.get("memories", params={"q": "星海"})).json()["items"]
    assert (await c.delete("memories/" + current["id"] + "?revision=1")).status_code == 204
    edit = {"content": "星海项目的负责人是韩宁。", "revision": 1}
    response = await c.patch("memories/" + original["id"], json=edit)
    assert response.status_code == 409
    assert (await c.get("memories")).json()["items"] == [original]


async def test_explicit_history_preview_is_subset_bound_and_cannot_overwrite_newer(ws):
    from app.models import Conversation

    c = ws.client
    async with ws.sessions() as db:
        for scope in ("none", "conversation", "universal"):
            chat = Conversation(user_id=ws.owner, metadata_={"memory_scope": {"mode": scope}})
            db.add(chat)
            await db.flush()
            db.add(Message(role="user", content="我叫" + scope, conversation_id=chat.id))
            db.add(Message(role="assistant", content="我住在模型村", conversation_id=chat.id))
        db.add(Message(role="user", content="我喜欢拿铁", conversation_id=chat.id))
        db.add(
            Message(
                role="user",
                content="我家的猫叫团团",
                conversation_id=chat.id,
                metadata_={"agent_task_id": "task"},
            )
        )
        await db.commit()
    preview = (await c.post("memories/preview")).json()["items"]
    assert len(preview) == 2 and "universal" in str(preview)
    assert (await c.get("memories")).json()["total"] == 0
    key = next(p["key"] for p in preview if "拿铁" in p["content"])
    name = next(p["key"] for p in preview if p["key"] != key)
    ws.uid = ws.other
    assert (await c.post("memories/apply", json={"keys": [key]})).status_code == 409
    ws.uid = ws.owner
    saved = (await c.post("memories/apply", json={"keys": [key]})).json()
    assert len(saved["saved"]) == 1 and (await c.get("memories")).json()["total"] == 1
    assert (await c.post("memories/apply", json={"keys": [key]})).status_code == 409
    await send(c, "我叫小叶")
    assert (await c.post("memories/apply", json={"keys": [name]})).status_code == 409
    assert "小叶" in str(memories(await send(c, "我叫什么？")))


async def test_one_click_backfill_only_touches_owned_library_and_is_resumable(ws, monkeypatch):
    c = ws.client

    async def unavailable(texts):
        return []

    monkeypatch.setattr(local_encoder, "encode", unavailable)
    result = await c.post("items", json={"title": "资料", "content": "航站楼" * 5000})
    assert result.status_code == 201 and not result.json()["local_index"]
    stats = (await c.get("memories/index")).json()
    assert stats["total"] == stats["missing"] > 16
    assert (await c.post("memories/index")).status_code == 503
    ws.uid = ws.other
    assert (await c.post("memories/index")).json()["total"] == 0
    ws.uid = ws.owner

    async def fake(texts):
        return [[1.0] + [0.0] * 511 for _ in texts]

    monkeypatch.setattr(local_encoder, "encode", fake)
    first = (await c.post("memories/index")).json()
    assert first["missing"] == stats["missing"] - 16
    assert not (await c.post("memories/index")).json()["missing"]
    assert not (await c.post("memories/index")).json()["missing"]
    assert (await c.get("items")).json()["items"][0]["local_index"]


async def test_graph_follows_current_evidence_memberships_and_owner(ws):
    c = ws.client
    a, b = [await space(c, name) for name in ("青岚", "红叶")]
    await send(c, "青岚项目的负责人是北川，预算定为12万元，正式上线时间定在2027年5月20日")
    await send(c, "负责人改为小陈", a)
    await send(c, "红叶项目的负责人是白晓")
    doc = (
        await c.post(
            "items",
            json={
                "title": "测试纪要",
                "content": "说明文字" * 180 + "唯一字段月光",
                "space_ids": [a, b],
                "tags": ["里程碑", "纪要"],
            },
        )
    ).json()
    await c.post("items", json={"title": "红叶文档", "content": "远方", "space_ids": [b]})
    url = "knowledge-map?space_id=" + a
    result = await c.get(url)
    assert result.status_code == 200
    graph = result.json()
    assert graph["counts"] == {"document": 1, "episode": 0, "memory": 3}
    assert not any(label in result.text for label in ("红叶", "白晓", "北川", b))
    edges = {(t["kind"], t["label"]) for s in graph["sources"] for t in s["links"]}
    assert {
        ("person", "小陈"),
        ("date", "2027年5月20日"),
        ("amount", "12万元"),
        ("tag", "里程碑"),
        ("space", "青岚"),
    } <= edges
    assert not graph["limited"]
    assert (await c.get(url + "&q=红叶")).json()["sources"] == []
    [hit] = (await c.get(url + "&q=唯一字段")).json()["sources"]
    assert hit["id"] == doc["id"] and "月光" in hit["preview"]
    assert (await c.get(url + "&kind=memory")).json()["counts"]["document"] == 0
    ws.uid = ws.other
    assert (await c.get(url)).status_code == 404
    assert not (await c.get("knowledge-map")).json()["sources"]
    ws.uid = ws.owner
    response = await c.delete("items/" + doc["id"])
    assert response.status_code == 204 and "里程碑" not in (await c.get(url)).text
    assert (await c.delete("spaces/" + a)).status_code == 204
    assert "小陈" not in (await c.get("knowledge-map")).text


async def test_map_similarity_edges_are_supported_and_scoped(ws, monkeypatch):
    c = ws.client
    a, b = [await space(c, name) for name in ("雨", "星")]

    async def fake(texts):
        return [[1.0] + [0.0] * 511 for _ in texts]

    monkeypatch.setattr(local_encoder, "encode", fake)
    ids = []
    for i, sid in enumerate([a, a, b]):
        doc = (
            await c.post(
                "items",
                json={
                    "title": str(i),
                    "content": "晚上看星星" + str(i),
                    "space_ids": [sid],
                },
            )
        ).json()
        ids.append(doc["id"])
    graph = (await c.get("knowledge-map")).json()
    [edge] = graph["similar"]
    assert {edge["left"], edge["right"]} == set(ids[:2]) and edge["score"] == 1
    assert not (await c.get("knowledge-map?space_id=" + b)).json()["similar"]


async def test_person_to_project_to_current_attribute_follows_both_evidence_edges(ws):
    c = ws.client
    a, b = [await space(c, name) for name in ("沙洲", "蔚蓝")]
    await send(c, "沙洲项目由叶秋负责，预算为18万元", a)
    await send(c, "蔚蓝项目由西风负责，预算为35万元", b)
    question = "叶秋负责的项目预算是多少？"
    path = memories(await send(c, question))
    assert len(path) == 2 and "叶秋" in path[0]["content"] and "18万" in path[1]["content"]
    assert path[1]["metadata"]["via_memory_id"] == path[0]["document_id"]
    assert "35万" not in str(path) and not memories(await send(c, question, b))
    await send(c, "负责人换成杨敏", a)
    assert not memories(await send(c, question))
    after = memories(await send(c, "杨敏负责的项目预算是多少？"))
    assert "18万" in after[-1]["content"]


async def test_short_project_names_and_followups_exclude_neighbours(ws):
    c = ws.client
    a, b = [await space(c, name) for name in ("青岚", "小满")]
    for name, sid in [("青岚", a), ("小满", b)]:
        response = await c.post(
            "items",
            json={
                "title": name + "首发清单",
                "content": name + "项目正式发布前，产品和设计需要确认字体大小。",
                "space_ids": [sid],
            },
        )
        assert response.status_code == 201
    await send(c, "青岚项目由周遥负责，预算定为18万元，发布日期定在5月20日。")
    await send(c, "小满项目负责人是林溪，预算定为26万元。")
    owner = await send(c, "青岚负责人是谁？")
    [hit] = owner["citations"]
    assert "周遥" in hit["content"]
    cid = owner["conversation_id"]
    for question, value in [
        ("那预算呢？", "18万"),
        ("什么时候对外开放？", "5月20日"),
        ("小满项目负责的是谁？", "林溪"),
        ("经费有多少？", "26万"),
        ("青岚的预算是多少？", "18万"),
    ]:
        [hit] = (await send(c, question, conversation=cid))["citations"]
        assert value in hit["content"], (question, hit)
    for question in ["海棠的负责人是谁？", "叶秋负责的项目预算是多少？"]:
        result = await send(c, question, conversation=cid)
        assert not result["citations"]
        assert result["reply_text"].startswith("在当前范围内没有找到")
    for query in ["青岚和小满的预算分别是多少？", "对比青岚项目和小满项目的预算"]:
        matches = (await send(c, query))["citations"]
        assert len(matches) == 2 and "18万" in str(matches) and "26万" in str(matches)
    assert len((await send(c, "周遥负责的项目预算是多少？"))["citations"]) == 2
    assert not (await send(c, "青岚的预算是多少？", b))["citations"]


async def test_attribute_evidence_can_be_named_in_a_membership_or_the_document(ws):
    c = ws.client
    a, b = [await space(c, name) for name in ("青岚", "小满")]
    for content, spaces in [
        ("项目预算为18万元。", [a]),
        ("小满项目预算是26万元。", [b]),
        ("青岚开发预算中有测试费用2万元。", []),
        ("青岚在周五举办读书会。", [a]),
    ]:
        assert (
            await c.post(
                "items",
                json={
                    "title": "备忘",
                    "content": content,
                    "space_ids": spaces,
                },
            )
        ).status_code == 201
    hits = (await send(c, "青岚的预算多少？"))["citations"]
    assert len(hits) == 2 and "18万" in str(hits) and "2万" in str(hits)
    assert not (await send(c, "海棠的预算多少？"))["citations"]


async def test_asking_about_an_exact_graph_label_respects_scope_and_distinct_types(ws):
    c = ws.client
    a, b = [await space(c, name) for name in ("青岚", "小满")]
    await send(c, "青岚项目负责人是周遥，预算定为18万元，发布日期定在5月20日。", a)
    await send(c, "小满项目由林溪负责，预算定为26万元。", b)
    for phrase, expect in [("周遥", "周遥"), ("18万元", "18万"), ("5月20日", "5月20日")]:
        question = f"关于「{phrase}」，有哪些已确认的信息？请列出依据。"
        [hit] = (await send(c, question))["citations"]
        assert expect in hit["content"]
        assert not (await send(c, question, b))["citations"]
    for prompt in ["谁负责青岚？", "谁负责青岚项目？", "谁是青岚负责人？"]:
        [hit] = (await send(c, prompt))["citations"]
        assert "周遥" in hit["content"]
    assert len((await send(c, "关于「青岚」，有哪些已确认的信息？"))["citations"]) == 3


async def test_draft_graph_uses_only_supplied_text_without_storing_or_embedding(ws, monkeypatch):
    c = ws.client
    await send(c, "青岚项目的负责人是晏北，预算定为9万元。")
    before = (await c.get("knowledge-map")).json()

    async def forbidden(*args):
        raise AssertionError("Draft preview must not invoke an encoder")

    monkeypatch.setattr(local_encoder, "encode", forbidden)
    url = "knowledge-map/preview"
    content = (
        "青岚项目的负责人是周遥，预算定为18万元，正式上线时间定在2027年6月12日。"
        "小满项目由林溪负责，预算定为26万元。"
    )
    result = await c.post(url, json={"text": content})
    assert result.status_code == 200 and result.headers["cache-control"] == "no-store"
    graph = result.json()
    assert graph["counts"] == {"memory": 5, "document": 0, "episode": 0}
    assert graph["similar"] == []
    assert "晏北" not in result.text and "9万元" not in result.text
    edges = {(t["kind"], t["label"]) for s in graph["sources"] for t in s["links"]}
    assert {
        ("person", "周遥"),
        ("person", "林溪"),
        ("date", "2027年6月12日"),
        ("amount", "18万元"),
        ("amount", "26万元"),
        ("project", "青岚"),
        ("project", "小满"),
    } <= edges
    assert all(s["id"].startswith("draft-") and "message_id" not in s for s in graph["sources"])
    for draft in ["青岚项目负责人是谁？", "如果青岚项目的预算为88万元。", content + "密码"]:
        graph = (await c.post(url, json={"text": draft})).json()
        assert graph["sources"] == []
    for invalid in ["  ", "青" * 1601, "text\x00"]:
        assert (await c.post(url, json={"text": invalid})).status_code == 422
    assert (await c.post(url, json={"text": content, "space_id": "x"})).status_code == 422
    assert (await c.get("knowledge-map")).json() == before
    ws.uid = ws.other
    assert not (await c.get("knowledge-map")).json()["sources"]
