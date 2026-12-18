"""Identifiers must survive shortlists and remain exact at the chat/quotation boundary."""

from datetime import UTC, datetime
import json
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.models import Conversation, MemoryFact, Message
from app.schemas import KnowledgeDocumentCreate
from app.services import local_encoder, memory_recall
from app.services.earlier_messages import excerpt, history_window
from app.services.identifier_matching import identifier_bounds, identifiers
from app.services.rag import RagService
from app.services.workspace_turn import WorkspaceTurn
from app.workspace_schemas import MemoryScope, WorkspaceOptions

pytestmark = pytest.mark.integration


async def ask(client, query, scope, conversation=None, earlier=False):
    response = await client.post(
        "http://fixture/api/conversations/chat/stream",
        json={
            "message": query,
            "conversation_id": conversation,
            "workspace": {
                "scope": scope,
                "model_ids": ["local"],
                "tools_enabled": False,
                "recall_earlier": earlier,
            },
        },
    )
    assert response.status_code == 200
    events = [
        (block.split("event: ")[-1].splitlines()[0], json.loads(block.split("data: ")[1]))
        for block in response.text.replace("\r\n", "\n").split("\n\n")
        if "data: " in block
    ]
    assert events[-1][0] == "done", events[-1]
    return events[-1][1], "".join(data["text"] for kind, data in events if kind == "token")


async def test_versions_dates_and_network_addresses_are_not_ticket_prefixes(ws):
    assert not identifiers("2026-12-18 发布记录 release-2026-12-18，192.168.1.2，Node-24.12.1")
    assert identifiers("查TK-7810，tk-7810.md 与 TK_7810") == ("tk-7810", "tk_7810")
    async with ws.sessions() as db:
        rag = RagService(db, ws.owner, scope=MemoryScope(), offline=True)
        await rag.index_text(KnowledgeDocumentCreate(title="Node-24.12.1", content="发布记录"))
        assert not await rag.search("Node-24")
        [hit] = await rag.search("Node-24.12.1")
        assert hit.title == "Node-24.12.1"


async def test_mixed_width_ticket_numbers_have_the_same_boundaries_in_sql_and_python(
    ws, monkeypatch
):
    async def offline(texts):
        return []

    monkeypatch.setattr(local_encoder, "encode", offline)
    plain, extended = "工单TK-7810在北区", "工单TK-7810１在南区"
    neighbors = ("１TK-7810", "TK-7810.１", "TK-7810_１", "TK-7810-１")
    async with ws.sessions() as db:
        rag = RagService(db, ws.owner, scope=MemoryScope(), offline=True)
        for text in (plain, extended, *neighbors):
            await rag.index_text(KnowledgeDocumentCreate(title="工单", content=text), commit=False)
        for code, expected in (("TK-7810", plain), ("TK-7810１", extended)):
            hits = await rag.search(code, limit=8)
            assert [hit.content for hit in hits] == [expected]
            assert identifiers(expected) == (code.lower(),)
    assert not identifiers("，".join(neighbors))


async def test_only_conversation_attachments_can_fill_a_prompt_about_uploaded_material(
    ws, monkeypatch
):
    async def offline(texts):
        return []

    monkeypatch.setattr(local_encoder, "encode", offline)
    c = ws.client
    sid = (await c.post("spaces", json={"name": "茶馆"})).json()["id"]
    for text in ("新到龙井", "红茶喝完了"):
        req = await c.post("items", json={"title": "茶单", "content": text, "space_ids": [sid]})
        assert req.status_code == 201
    async with ws.sessions() as db:
        chat = Conversation(user_id=ws.owner)
        db.add(chat)
        await db.flush()
        scope = MemoryScope(mode="spaces", space_ids=[sid])
        library = RagService(db, ws.owner, scope=scope, offline=True)
        assert not await library.search("资料中有西瓜吗？", chat.id)
        [hit] = await library.search("资料里提到龙井吗？", chat.id)
        assert hit.content == "新到龙井"
        attachments = RagService(db, ws.owner, scope=MemoryScope(mode="conversation"), offline=True)
        await attachments.index_text(
            KnowledgeDocumentCreate(
                title="事记", conversation_id=chat.id, content="工单 TK-7810 已登记"
            )
        )
        [hit] = await attachments.search("总结这份文档", chat.id)
        assert hit.retrieval_method == "conversation_context"
        assert not await attachments.search("请查文档中的工单 TK-781", chat.id)
        [hit] = await attachments.search("请查文档中的工单 TK-7810", chat.id)
        assert hit.retrieval_method == "keyword"


async def test_exact_fact_is_not_lost_at_memory_shortlist_limit(ws):
    async with ws.sessions() as db:
        chat = Conversation(user_id=ws.owner)
        db.add(chat)
        await db.flush()
        message = Message(role="user", content="合成工单记录", conversation_id=chat.id)
        db.add(message)
        await db.flush()
        target = "工单 TK-910 位于王府街"
        notes = [f"查快递工单 TK-910{i} 收货位置在哪里" for i in range(100)]
        for i, content in enumerate([*notes, target]):
            db.add(
                MemoryFact(
                    user_id=ws.owner,
                    message_id=message.id,
                    assignment="general",
                    category="note",
                    subject="",
                    slot=str(i),
                    fingerprint=str(i),
                    content=content,
                    quote=content,
                    recorded_at=datetime.now(UTC),
                )
            )
        await db.flush()
        hits = await memory_recall.recall(
            db, ws.owner, MemoryScope(), "查快递工单 TK-910 收货位置在哪里", None
        )
        assert [h.content for h in hits] == [target]


async def test_identifiers_are_matched_before_shortlist_and_keyword_budget(ws, monkeypatch):
    async def offline(texts):
        return []

    monkeypatch.setattr(local_encoder, "encode", offline)
    async with ws.sessions() as db:
        rag = RagService(db, ws.owner, scope=MemoryScope(), offline=True)
        for n in range(30):
            await rag.index_text(
                KnowledgeDocumentCreate(
                    title="检修记录", content=f"查询主机检修工单的恢复地点 TK-7810{n:02d}"
                ),
                commit=False,
            )
        target = await rag.index_text(
            KnowledgeDocumentCreate(title="任务", content="主机编号tk-7810在北区机房。")
        )
        queries = [
            "查询主机检修工单 TK-7810 的恢复地点？",
            "请在所选的维修清单中查找负责服务器故障恢复和修复后的状态跟踪的部门并提供工单 TK-7810 的地点。",
        ]
        for q in queries:
            hits = await rag.search(q, conversation_id=uuid4(), limit=1)
            assert [(h.document_id, h.content) for h in hits] == [
                (str(target.id), "主机编号tk-7810在北区机房。")
            ]


@pytest.mark.parametrize("mode", ["spaces", "items"])
async def test_exact_chat_does_not_fill_misses_with_unrelated_openings(ws, mode):
    c = ws.client
    sid = (await c.post("spaces", json={"name": "检修"})).json()["id"]
    ids = []
    for code, location in (("TK-7810", "北区"), ("TK-78101", "南区")):
        response = await c.post(
            "items",
            json={
                "title": "记录",
                "content": f"主机检修工单 {code} 的恢复地点是{location}机房。",
                "space_ids": [sid],
            },
        )
        assert response.status_code == 201
        ids.append(response.json()["id"])
    scope = (
        {"mode": "spaces", "space_ids": [sid]}
        if mode == "spaces"
        else {
            "mode": "items",
            "item_ids": ids,
        }
    )
    query = "资料中主机检修工单 TK-7810 的恢复地点是哪儿？"
    exact, answer = await ask(c, query, scope)
    assert [h["metadata"]["item_id"] for h in exact["citations"]] == [ids[0]]
    assert "北区机房" in answer and "南区机房" not in answer
    missing, answer = await ask(c, query.replace("7810", "7819"), scope, exact["conversation_id"])
    assert missing["citations"] == []
    assert "没有找到" in answer and "机房" not in answer
    both, _ = await ask(c, "比较工单 TK-78101 和 tk-7810 的恢复地点", scope)
    assert {h["metadata"]["item_id"] for h in both["citations"]} == set(ids)
    # The explicit passage preview is a separate contract, one labelled excerpt per item.
    previews = await c.post("passages", json={"item_ids": ids, "query": query})
    assert previews.status_code == 200
    assert [p["opening"] for p in previews.json()] == [False, True]


@pytest.mark.parametrize("earlier", [True, False])
async def test_local_history_requires_exact_identifier_even_beyond_recent_window(ws, earlier):
    c = ws.client
    messages = [
        {"role": "user", "content": "恢复地点是哪儿？"},
        {
            "role": "assistant",
            "content": "工单 TK_12345 对应南区机房。"
            + "其他说明。" * 300
            + "工单 TK_123 对应西区机房。",
        },
    ]
    if earlier:
        messages += [
            {"role": "user" if i % 2 == 0 else "assistant", "content": f"周末安排 {i}"}
            for i in range(20)
        ]
    archive = json.dumps({"title": "记录", "messages": messages}, ensure_ascii=False).encode()
    stored = (await c.post("history/import", files={"file": ("sample.json", archive)})).json()
    branch = (await c.post("history/" + stored["created"][0] + "/continue", json={})).json()
    scope = {"mode": "conversation"}
    missing, answer = await ask(c, "工单 TK_1234 的恢复地点？", scope, branch["id"], earlier)
    assert "没有找到" in answer and "南区" not in answer
    assert not missing["workspace"].get("earlier_ids")
    _, answer = await ask(c, "工单 tk_12345 的恢复地点？", scope, branch["id"], earlier)
    assert "南区机房" in answer
    # A substring of an earlier code must not determine the quoted window.
    _, answer = await ask(c, "工单 TK_123 的恢复地点？", scope, branch["id"], earlier)
    assert "西区机房" in answer and "南区机房" not in answer


async def test_multi_code_lookup_reports_only_missing_evidence_and_never_requotes_the_prompt(ws):
    c = ws.client
    scope = {"mode": "conversation"}
    async with ws.sessions() as db:
        chat = Conversation(user_id=ws.owner)
        db.add(chat)
        await db.flush()
        cid = chat.id
        rag = RagService(db, ws.owner, scope=MemoryScope(**scope), offline=True)
        await rag.index_text(
            KnowledgeDocumentCreate(
                title="TK-7810.md",
                content="恢复地点为北区。相邻工单 TK-78190 在南区。",
                conversation_id=cid,
            )
        )
    done, answer = await ask(c, "比较工单 TK-7810 和 TK-7819 的恢复地点", scope, str(cid))
    [citation] = done["citations"]
    assert citation["title"] == "TK-7810.md" and citation["content"] in answer
    assert "本轮引文未覆盖 TK-7819。" in answer and "不存在" not in answer
    assert answer.count("TK-7810") == 1
    async with ws.sessions() as db:
        saved = await db.scalar(
            select(Message).where(Message.conversation_id == cid, Message.role == "assistant")
        )
        assert saved.content == answer and saved.metadata_["citations"] == done["citations"]

    for earlier in (False, True):
        if earlier:
            async with ws.sessions() as db:
                db.add_all(
                    Message(
                        conversation_id=cid,
                        role="user" if i % 2 == 0 else "assistant",
                        content=f"普通对话 {i}",
                    )
                    for i in range(20)
                )
                await db.commit()
        missing, reply = await ask(c, "工单 TK-7819 的恢复地点？", scope, str(cid), earlier)
        assert not missing["citations"] and not missing["workspace"].get("earlier_ids")
        assert "没有找到" in reply and "匹配到本对话" not in reply


async def test_multi_code_lookup_uses_visible_citations_after_budget_trimming(ws, monkeypatch):
    c = ws.client
    sid = (await c.post("spaces", json={"name": "工作记录"})).json()["id"]
    scope = {"mode": "spaces", "space_ids": [sid]}
    for code in ("TK-7810", "TK-7819"):
        content = f"工单 {code} 的恢复地点已登记。" + "确认完毕。" * 172
        response = await c.post(
            "items", json={"title": "设备记录", "content": content, "space_ids": [sid]}
        )
        assert response.status_code == 201
    monkeypatch.setattr(get_settings(), "agent_context_max_chars", 1000)
    done, reply = await ask(c, "比较工单 TK-7810 和 TK-7819 的恢复地点", scope)
    [visible] = done["citations"]
    assert visible["source_number"] == 2
    assert "**[2] 设备记录**" in reply and visible["content"] in reply
    missing = "TK-7819" if "TK-7810" in visible["content"] else "TK-7810"
    assert f"本轮引文未覆盖 {missing}。" in reply


async def test_multi_code_lookup_handles_a_shared_passage_and_no_evidence(ws):
    c = ws.client
    item = await c.post(
        "items", json={"title": "清单", "content": "TK-7810 在北区，TK_7820 在南区。"}
    )
    assert item.status_code == 201
    scope = {"mode": "items", "item_ids": [item.json()["id"]]}
    both, reply = await ask(c, "比较工单 TK-7810 和 tk_7820 的恢复地点", scope)
    assert len(both["citations"]) == 1 and "未覆盖" not in reply
    empty, reply = await ask(c, "比较 TK-7819、TK_7821 和 tk-7819", scope)
    assert not empty["citations"] and "本轮引文未覆盖 TK-7819、TK_7821。" in reply


async def test_second_code_can_displace_a_repeated_hit_from_same_candidate_pool(ws, monkeypatch):
    async def offline(texts):
        return []

    monkeypatch.setattr(local_encoder, "encode", offline)
    async with ws.sessions() as db:
        rag = RagService(db, ws.owner, scope=MemoryScope(), offline=True)
        for i in range(8):
            await rag.index_text(
                KnowledgeDocumentCreate(
                    title=f"工作记录{i}",
                    content=f"工单 TK-7810 的恢复地点登记在北区，备份编号是 {i}。",
                ),
                commit=False,
            )
        await rag.index_text(
            KnowledgeDocumentCreate(title="另一地点", content="TK-7819 在南区。"), commit=False
        )
        found = await rag.search("比较工单 TK-7810 和 TK-7819 的恢复地点", limit=2)
        assert len(found) == 2
        assert "TK-7810" in found[0].content and "TK-7819" in found[1].content


async def test_multi_code_lookup_preserves_explicit_file_quota(ws, monkeypatch):
    async def offline(texts):
        return []

    monkeypatch.setattr(local_encoder, "encode", offline)
    ids = []
    for title, content in (
        ("主清单", "工单 TK-7810 的恢复地点在北区。" * 60 + "TK-7819 在南区。"),
        ("外勤记录", "工单 TK-7810 另有现场记录。"),
    ):
        item = await ws.client.post("items", json={"title": title, "content": content})
        assert item.status_code == 201
        ids.append(item.json()["id"])
    scope = MemoryScope(mode="items", item_ids=ids)
    async with ws.sessions() as db:
        rag = RagService(db, ws.owner, scope=scope, offline=True)
        query = "比较工单 TK-7810 和 TK-7819 的恢复地点"
        for limit in (2, 3):
            found = await rag.search(query, limit=limit)
            assert len(found) <= limit and {hit.evidence["item_id"] for hit in found} == set(ids)
            if limit == 3:
                assert any("TK-7819" in hit.content for hit in found)


async def history_chat(ws, text, earlier, *, attachment=None):
    async with ws.sessions() as db:
        chat = Conversation(user_id=ws.owner, metadata_={"memory_scope": {"mode": "conversation"}})
        db.add(chat)
        await db.flush()
        cid = chat.id
        db.add(Message(conversation_id=cid, role="user", content=text))
        db.add(Message(conversation_id=cid, role="assistant", content="已收到说明。"))
        if attachment:
            rag = RagService(db, ws.owner, scope=MemoryScope(mode="conversation"), offline=True)
            await rag.index_text(
                KnowledgeDocumentCreate(title="附注", content=attachment, conversation_id=cid),
                commit=False,
            )
        await db.commit()
    if earlier:
        await age_history(ws, cid)
    return cid


async def age_history(ws, cid):
    async with ws.sessions() as db:
        db.add_all(
            Message(
                conversation_id=cid,
                role="user" if i % 2 == 0 else "assistant",
                content=f"普通对话 {i}",
            )
            for i in range(20)
        )
        await db.commit()


@pytest.mark.parametrize("earlier", [False, True])
async def test_genuine_multi_code_statement_remains_available_in_conversation(ws, earlier):
    cid = await history_chat(ws, "TK-7810 在北区，TK-7819 在西区。", earlier)
    scope = {"mode": "conversation"}
    _, reply = await ask(ws.client, "工单 TK-7819 在哪儿？", scope, str(cid), earlier)
    assert "TK-7819 在西区" in reply and "未覆盖" not in reply
    _, both = await ask(ws.client, "比较 TK-7810 和 TK-7819", scope, str(cid), earlier)
    assert "TK-7810 在北区" in both and "TK-7819 在西区" in both and "未覆盖" not in both


@pytest.mark.parametrize("earlier", [False, True])
async def test_partial_history_notice_is_not_recalled_as_evidence(ws, earlier):
    cid = await history_chat(ws, "工单 TK-7810 在北区。", earlier)
    scope = {"mode": "conversation"}
    done, reply = await ask(ws.client, "比较 TK-7810 和 TK-7819", scope, str(cid), earlier)
    assert not done["citations"] and bool(done["workspace"].get("earlier_ids")) == earlier
    assert "TK-7810 在北区" in reply and reply.endswith("本轮引文未覆盖 TK-7819。")
    if earlier:
        await age_history(ws, cid)
    followup, answer = await ask(ws.client, "TK-7819 在哪儿？", scope, str(cid), earlier)
    assert not followup["workspace"].get("earlier_ids")
    assert "没有找到" in answer and "未覆盖" not in answer and "北区" not in answer


@pytest.mark.parametrize("earlier", [False, True])
@pytest.mark.parametrize("position, other", [(1260, "TK-7819"), (1193, "TK-78190")])
async def test_history_coverage_excludes_codes_outside_the_displayed_window(
    ws, earlier, position, other
):
    text = "工单 TK-7810 在北区。".ljust(position, "注") + other + " 在西区。"
    cid = await history_chat(ws, text, earlier)
    _, reply = await ask(
        ws.client, "比较 TK-7810 和 TK-7819", {"mode": "conversation"}, str(cid), earlier
    )
    assert "北区" in reply and "西区" not in reply
    assert reply.endswith("本轮引文未覆盖 TK-7819。") and reply.count("TK-7819") == 1


def test_identifier_bounds_trim_only_the_cut_codes_and_keep_source_offsets():
    assert identifier_bounds("ATK-7819与TK-7820１", 1, 16) == (8, 9)
    assert identifier_bounds("前TK-7819后", 1, 8) == (1, 8)
    assert identifier_bounds("前TK-7819.１", 1, 9) == (1, 1)
    assert identifier_bounds("TK-78190", 0, 7) == (0, 0)


def test_history_window_preserves_complete_codes_next_to_chinese_text():
    visible = "TK-7819".ljust(1193, "中") + "TK-7820"
    codes = identifiers(visible)
    assert history_window("前" + visible + "后", 401, codes, before=400) == visible
    assert history_window("A" + visible + "１", 401, (), before=400) == visible


@pytest.mark.parametrize("earlier", [False, True])
@pytest.mark.parametrize(
    "prefix, visible_end, rest, complete",
    [
        ("A", "TK-7820", "1", False),
        ("１", "TK-7820", "１", False),
        ("A", "TK-7820", "-12", False),
        ("A", "TK-7820.", "１", False),
        ("１", "TK-7820_", "1", False),
        ("A", "TK-7820", "在西区", True),
        ("A", "TK-7820.", "md", True),
    ],
)
async def test_history_window_does_not_create_codes_by_cutting_edges(
    earlier, prefix, visible_end, rest, complete
):
    query = "比较 TK-7810、TK-7819 和 TK-7820 的恢复地点"
    before = 250 if earlier else 400
    # Both windows start immediately after a longer code's leading character.
    window = "TK-7819".ljust(before, "前") + "TK-7810在北区"
    text = prefix + window.ljust(1200 - len(visible_end), "后") + visible_end + rest
    options = WorkspaceOptions(scope=MemoryScope(mode="conversation"), model_ids=["local"])
    turn = WorkspaceTurn(options, {}, [])
    if earlier:
        quoted = excerpt(text, [], identifiers(query))
        reply = turn.local_answer(query, [], [], earlier=quoted)
    else:
        reply = turn.local_answer(query, [], [{"role": "user", "content": text}])
    shown, _, notice = reply.partition("本轮引文未覆盖 ")
    assert "TK-7810在北区" in shown and "TK-7819" not in shown
    assert ("TK-7820" in shown) == complete
    assert notice == ("TK-7819。" if complete else "TK-7819、TK-7820。")


async def test_combined_attachment_and_earlier_history_have_one_visible_coverage_notice(ws):
    cid = await history_chat(ws, "TK-7810 在北区。", True, attachment="TK-7819 在西区。")
    scope = {"mode": "conversation"}
    done, both = await ask(ws.client, "比较 TK-7810 和 TK-7819", scope, str(cid), True)
    assert len(done["citations"]) == 1 and done["workspace"]["earlier_ids"]
    assert "西区" in both and "北区" in both and "未覆盖" not in both
    _, partial = await ask(ws.client, "比较 TK-7810、TK-7819 和 TK-7820", scope, str(cid), True)
    assert "西区" in partial and "北区" in partial
    assert partial.count("本轮引文未覆盖") == 1 and partial.endswith("本轮引文未覆盖 TK-7820。")
    _, private = await ask(ws.client, "比较 TK-7810 和 TK-7819", {"mode": "none"})
    assert "无记忆模式" in private and "未覆盖" not in private
