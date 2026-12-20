"""Evidence delivered to a fake model, active task retries and real workspace boundaries."""

from datetime import UTC, datetime, timedelta
import json
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import ChatOptions, get_settings
from app.models import BodyIndex, KnowledgeChunk, KnowledgeDocument, Message
from app.models.task import EVIDENCE_CHECKPOINT, Task
from app.schemas import TaskRead
from app.services import graph_context, graph_recall
from app.services.agent_task_runner import AgentTaskRunner
from app.services.model_gateway import ModelGateway
from app.services.rag import RagService
from app.services.workspace_turn import task_workspace
from app.workspace_schemas import MemoryScope, WorkspaceOptions

pytestmark = pytest.mark.integration
CHAT = "http://fixture/api/conversations/chat/stream"
QUESTION = "北岸服务所依赖的服务由谁负责？"
A = "北岸服务依赖白塔服务。"
B = "白塔服务的负责人是林溪。"


@pytest.fixture
def calls(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_api_key", "fixture")
    monkeypatch.setattr(settings, "llm_chat_model", "demo")
    monkeypatch.setattr(settings, "llm_base_url", "https://fixture.invalid/v1")
    captured = []

    async def reply(self, model_name, prompt, context, history):
        captured.append(self._build_messages(prompt, context, history)[-1]["content"])
        yield "测试回答 [1] [2]"

    monkeypatch.setattr(ModelGateway, "stream_reply", reply)
    return captured


async def material(ws, texts=(A, B)):
    c = ws.client
    sid = (await c.post("spaces", json={"name": "日常运维"})).json()["id"]
    items = []
    for number, content in enumerate(texts):
        response = await c.post("items", json={
            "title": f"档案 {number}", "content": content, "space_ids": [sid],
        })
        assert response.status_code == 201, response.text
        items.append(response.json()["id"])
    return {"scope": {"mode": "spaces", "space_ids": [sid]}, "tools_enabled": False}, items


async def ask(ws, options, question=QUESTION):
    response = await ws.client.post(CHAT, json={"message": question, "workspace": options})
    assert response.status_code == 200, response.text
    pairs = [
        (part.split("event: ")[-1].splitlines()[0], json.loads(part.split("data: ")[1]))
        for part in response.text.replace("\r\n", "\n").split("\n\n") if "data: " in part
    ]
    assert pairs[-1][0] == "done", pairs[-1]
    return pairs[-1][1]


async def ready(ws):
    async with ws.sessions() as session:
        return await session.scalar(
            select(func.count()).select_from(BodyIndex)
            .join(KnowledgeDocument, KnowledgeDocument.id == BodyIndex.document_id)
            .where(KnowledgeDocument.user_id == ws.owner)
        )


async def test_graph_cold_start_model_input_scope_and_original_numbers(ws, calls):
    options, ids = await material(ws)
    await ws.client.post("items", json={"title": "其他空间", "content": "白塔服务的负责人是江余。"})
    assert await ready(ws) == 0
    off = await ask(ws, {**options, "graph_recall": False})
    assert off["workspace"]["graph_recall"] is False
    assert A in calls[-1] and "Linked evidence" not in calls[-1] and await ready(ws) == 0
    await ask(ws, options, "白塔服务由谁负责？")
    assert await ready(ws) == 0
    done = await ask(ws, options)
    assert await ready(ws) == 2
    assert done["workspace"]["graph_status"] == "used"
    pair = done["citations"]
    assert [c["content"] for c in pair] == [A, B]
    assert [c["metadata"]["item_id"] for c in pair] == ids
    assert [c["source_number"] for c in pair] == [1, 2]
    assert calls[-1].count("Linked evidence") == 2
    assert A in calls[-1] and B in calls[-1] and "江余" not in calls[-1]
    async with ws.sessions() as session:
        answer = await session.scalar(select(Message).where(
            Message.conversation_id == UUID(done["conversation_id"]), Message.role == "assistant",
        ))
        assert answer.metadata_["citations"] == pair
        assert answer.metadata_["context_budget"]["evidence_groups_kept"] == 1


async def test_graph_is_scoped_and_never_replaces_a_pinned_edition(ws, calls):
    _, ids = await material(ws)
    options = {"scope": {"mode": "items", "item_ids": ids}, "tools_enabled": False}
    first = await ask(ws, options)
    assert first["workspace"]["graph_status"] == "used"
    response = await ws.client.post(
        f"items/{ids[1]}/versions", json={"expected_version": 1, "content": "白塔服务的负责人是叶凌。"},
    )
    assert response.status_code == 200, response.text
    await ask(ws, {**options, "scope": {**options["scope"], "edition": "first"}})
    assert "林溪" in calls[-1] and "叶凌" not in calls[-1] and "Linked evidence" not in calls[-1]
    latest = await ask(ws, options)
    assert "叶凌" in calls[-1] and "林溪" not in calls[-1]
    assert latest["citations"][1]["metadata"]["version"] == 2
    await ask(ws, {"scope": {"mode": "items", "item_ids": ids[:1]}, "tools_enabled": False})
    assert "Linked evidence" not in calls[-1] and "叶凌" not in calls[-1]


async def test_no_graph_query_if_first_pass_spent_its_deadline(ws):
    options, _ = await material(ws)
    snapshot = {"graph_recall": True}
    async with ws.sessions() as db:
        direct = []
        assert await graph_context.supplement(
            db, ws.owner, MemoryScope.model_validate(options["scope"]), QUESTION, direct,
            snapshot=snapshot, deadline=0,
        ) is direct
    assert snapshot["graph_status"] == "fallback"
    assert await ready(ws) == 0


async def test_slow_path_does_not_discard_direct_hits(ws, monkeypatch, calls):
    options, _ = await material(ws)

    async def fail(*args, **kwargs):
        raise TimeoutError

    monkeypatch.setattr(graph_recall, "augment", fail)
    result = await ask(ws, options)
    assert result["workspace"]["graph_status"] == "fallback"
    assert result["citations"] and "Linked evidence" not in calls[-1]
    assert any(s in calls[-1] for s in (A, B))


async def test_no_full_corpus_index_or_partial_chain_when_over_budget(ws, calls):
    options, _ = await material(ws, [A, B] + ["普通文章。"] * graph_context.MAX_MISSING)
    result = await ask(ws, options)
    assert result["workspace"]["graph_status"] == "fallback"
    assert await ready(ws) == 0
    assert result["citations"] and "Linked evidence" not in calls[-1]


async def test_incomplete_index_cannot_hide_a_competing_answer(ws, calls):
    opts, _ = await material(ws)
    assert (await ask(ws, opts))["workspace"]["graph_status"] == "used"
    sid = opts["scope"]["space_ids"][0]
    for n in range(graph_context.MAX_MISSING + 1):
        response = await ws.client.post("items", json={
            "title": f"补充材料 {n}", "space_ids": [sid],
            "content": "白塔服务的负责人是江余。" if n == 0 else "其他材料。",
        })
        assert response.status_code == 201
    assert (await ask(ws, opts))["workspace"]["graph_status"] == "fallback"
    assert await ready(ws) == 2
    assert "Linked evidence" not in calls[-1]
    built = await ws.client.post("body-index", params={"space_id": sid})
    assert built.json()["ready"] == 3 + graph_context.MAX_MISSING
    assert (await ask(ws, opts))["workspace"].get("graph_status") != "used"
    assert "Linked evidence" not in calls[-1]


@pytest.mark.parametrize("change", ["unchanged", "replace", "delete", "duplicate", "digest", "outside"])
async def test_background_retry_restores_verified_chunks_and_rechecks_graph(ws, calls, monkeypatch, change):
    options, ids = await material(ws)
    async with ws.sessions() as db:
        task = Task(
            user_id=ws.owner, name="核查负责人", kind="agent", status="queued",
            max_attempts=3, deadline_at=datetime.now(UTC) + timedelta(minutes=5),
        )
        # Freeze the same workspace snapshot used by the queue API.
        task.input_ = {"prompt": QUESTION, "workspace": await task_workspace(
            db, ws.owner, get_settings(), None, WorkspaceOptions.model_validate(options), QUESTION,
        )}
        db.add(task)
        await db.commit()
        task_id = task.id

    searches = []
    original = RagService.search

    async def search(self, *args, **kwargs):
        searches.append(True)
        return await original(self, *args, **kwargs)

    monkeypatch.setattr(RagService, "search", search)
    with monkeypatch.context() as patch:
        async def disconnect(self, **kwargs):
            raise TimeoutError("transient timeout after lookup")
            yield  # pragma: no cover

        patch.setattr(ModelGateway, "stream_reply", disconnect)
        await AgentTaskRunner(ws.sessions, None).run(task_id)
    async with ws.sessions() as db:
        saved = await db.get(Task, task_id)
        assert saved.status == "queued", saved.error
        assert saved.metadata_["evidence_progress"] == {
            "count": 2, "linked": True, "state": "located",
        }
        checkpoint = saved.metadata_[EVIDENCE_CHECKPOINT]
        assert checkpoint["chunks"] and len(checkpoint["links"]) == 2
        assert "白塔" not in json.dumps(checkpoint, ensure_ascii=False)
        assert EVIDENCE_CHECKPOINT not in TaskRead.model_validate(saved).model_dump(by_alias=True)["metadata"]
        if change in {"duplicate", "digest", "outside"}:
            # A damaged pointer must trigger a fresh authorized search even if the
            # scope signature and graph happen to match the previous attempt.
            if change == "duplicate":
                checkpoint["chunks"] = [checkpoint["chunks"][0]] * 2
            elif change == "digest":
                checkpoint["chunks"][0]["digest"] = "invalid"
            else:
                other = await ws.client.post("items", json={"title": "外部", "content": "空间外的负责人是明舟。"})
                assert other.status_code == 201
                outsider = await db.scalar(select(KnowledgeDocument.id).where(
                    KnowledgeDocument.item_id == UUID(other.json()["id"]),
                ))
                assert outsider is not None
                checkpoint["chunks"][0]["doc"] = str(outsider)
            flag_modified(saved, "metadata_")
        saved.next_attempt_at = datetime.now(UTC) - timedelta(seconds=2)
        await db.commit()
    if change == "replace":
        response = await ws.client.post(
            f"items/{ids[1]}/versions", json={"expected_version": 1, "content": "白塔服务的负责人是叶凌。"},
        )
        assert response.status_code == 200
    if change == "delete":
        assert (await ws.client.delete(f"items/{ids[1]}")).is_success
    # A different runner and connection lifetime. Never reuse the first in-memory graph.
    await AgentTaskRunner(ws.sessions, None).run(task_id)
    async with ws.sessions() as db:
        finished = await db.get(Task, task_id)
        assert finished.status == "succeeded", finished.error
        assert EVIDENCE_CHECKPOINT not in finished.metadata_
        state = finished.metadata_["evidence_progress"]
        assert state["state"] == ("resumed" if change == "unchanged" else "refreshed")
        assert state["linked"] == (change != "delete")
        assert finished.attempt_count == 2 and finished.replay_blocked_at
        assert len(searches) == (1 if change == "unchanged" else 2)
        assert len(calls) == 1
        assert ("林溪" in calls[-1]) == (change not in {"replace", "delete"})
        assert "明舟" not in calls[-1]
        assert ("叶凌" in calls[-1]) == (change == "replace")
        assert (await db.scalar(select(func.count(Message.id)).where(
            Message.conversation_id == finished.conversation_id,
        ))) == 2


async def test_explicit_reference_uses_body_passage_without_new_index(ws, calls):
    intro = "松柏计划的交接流程详见《维护手册》。"
    answer = "交接时需要准备验收记录和复核清单。"
    opts, _ = await material(ws, [intro])
    manual = await ws.client.post("items", json={
        "title": "维护手册", "content": "早期安排。\n" * 200 + answer,
        "space_ids": opts["scope"]["space_ids"],
    })
    assert manual.status_code == 201
    result = await ask(ws, opts, "松柏计划交接时需要准备什么？")
    assert result["workspace"]["graph_status"] == "used"
    pair = [c for c in result["citations"] if c["retrieval_method"] == "graph"]
    assert [c["content"] for c in pair] == [intro, answer]
    assert pair[1]["metadata"]["start_char"] == len("早期安排。\n") * 200
    assert answer in calls[-1] and await ready(ws) == 0


async def test_shared_budget_for_compared_providers(ws, calls, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_options", ChatOptions(context_max_chars=6000))
    monkeypatch.setattr(settings, "secondary_llm_api_key", "fixture")
    monkeypatch.setattr(settings, "secondary_llm_base_url", "https://fixture.invalid/other")
    monkeypatch.setattr(settings, "secondary_llm_chat_model", "secondary")
    monkeypatch.setattr(settings, "secondary_llm_options", ChatOptions(context_max_chars=1850))
    opts, _ = await material(ws)
    for ids in (["default", "openai"], ["openai", "default"]):
        result = await ask(ws, {**opts, "model_ids": ids})
        assert result["workspace"]["context_max_chars"] == 1850
        assert result["workspace"]["graph_status"] == "used"
        assert len(calls) == 2 and calls[0] == calls[1]
        assert A in calls[0] and B in calls[0]
        calls.clear()


async def test_configured_model_budget_drops_both_and_preserves_user_message(ws, calls, monkeypatch):
    monkeypatch.setattr(get_settings(), "llm_options", ChatOptions(context_max_chars=1000))
    opts, _ = await material(ws)
    # One very recent turn and long enough titles to make the pair exceed the room left.
    for i, sentence in enumerate(["观星服务依赖松柏服务。", "松柏服务的负责人是青霜。"]):
        r = await ws.client.post("items", json={
            "title": str(i) + "手册" * 119, "content": sentence, "space_ids": opts["scope"]["space_ids"],
        })
        assert r.is_success
    previous = await ask(ws, opts, "上轮背景" + "云" * 418)
    question = "观星服务所依赖的服务由谁负责？"
    response = await ws.client.post(CHAT, json={
        "workspace": opts, "message": question, "conversation_id": previous["conversation_id"],
    })
    assert response.status_code == 200
    async with ws.sessions() as db:
        saved = await db.scalar(select(Message).where(
            Message.conversation_id == UUID(previous["conversation_id"]), Message.role == "assistant",
        ).order_by(Message.created_at.desc()).limit(1))
    assert saved.metadata_["workspace"]["graph_status"] == "budget"
    assert saved.metadata_["context_budget"]["max_chars"] == 1000
    assert saved.metadata_["context_budget"]["evidence_groups_dropped"] == 1
    assert not any(c["retrieval_method"] == "graph" for c in saved.metadata_["citations"])
    assert question in calls[-1] and "Linked evidence" not in calls[-1]


# Freeze both supporting sentences, never just the answer string. Run the same
# input with graph off/on, with and without the optional pinned local encoder.
PAIRS = [
    ("栖雪出身于云枝家族。", "雾桥堡是云枝家族的居城。", "栖雪所属家族的驻地在哪里？"),
    ("Silver Linn comes from House Redwood.", "Mistbridge Castle is the seat of House Redwood.",
     "Where is the seat of Silver Linn's house?"),
    (A, B, QUESTION),
    ("Northwind Service depends on Beacon Service.", "Beacon Service is maintained by Lin Chen.",
     "Who maintains the service that Northwind Service depends on?"),
    ("白鸥家族的封地是雨鸣堡。", "雨鸣堡位于雾枝郡。", "白鸥家族的封地位于哪个地区？"),
    ("方蕊·白枝的父亲是青舟·白枝。", "青舟·白枝的母亲是晴歌·雨泽。", "方蕊·白枝的父亲的母亲是谁？"),
]


async def test_evidence_matrix(ws, calls):
    """Small adversarial regression, not a generation-quality leaderboard."""
    distractions = [
        "秋岭家族的驻地是湖心堡。", "旧港家族的驻地是暮岩堡。",
        "这一页讨论不同家族的驻地。", "驻地在哪里？查询地图。",
        "北岸服务的交接记录。", "白塔服务发生了停机。", "南岸服务依赖灯塔服务。",
        "检修服务的负责人是青禾。", "运营服务所依赖的组件另有记录。",
        "Southwind Service depends on Garden Service.", "House Amber has a historic seat.",
        "白鸥家族的封地记录见旧图。", "白枝的父亲询问母亲的情况。",
    ]
    texts = [q[i] for q in PAIRS for i in (0, 1)] + distractions
    options, _ = await material(ws, texts)
    built = await ws.client.post("body-index", params={"space_id": options["scope"]["space_ids"][0]})
    assert built.json()["ready"] == len(texts)
    async with ws.sessions() as session:
        vectors = await session.scalar(
            select(func.count(KnowledgeChunk.id)).join(KnowledgeDocument)
            .where(KnowledgeDocument.user_id == ws.owner, KnowledgeChunk.local_embedding.is_not(None))
        )
    print(f"Local chunk vectors: {vectors}/{len(texts)}")
    for enabled in (False, True):
        complete = []
        for first, second, query in PAIRS:
            result = await ask(ws, {**options, "graph_recall": enabled}, query)
            assert len(result["citations"]) <= 4
            content = calls[-1]
            complete.append(first in content and second in content)
            if enabled:
                assert result["workspace"].get("graph_status") == "used", query
                assert complete[-1], query
            else:
                assert "Linked evidence" not in content
        print(f"Graph {enabled}, both sentences at model: {sum(complete)}/{len(PAIRS)} {complete}")

    # The two supports cannot establish residence. Presence, hearsay and
    # conflicting historical versions must not trigger automatic expansion.
    for question in ("栖雪住过雾桥堡吗？", "北岸服务的负责人是谁？",
                     "北岸服务曾经依赖的服务由谁负责？", "比较小说和剧版中栖雪所属家族的驻地"):
        result = await ask(ws, options, question)
        assert all(c["retrieval_method"] != "graph" for c in result["citations"])
        assert "Linked evidence" not in calls[-1]


async def test_followup_reresolves_user_subject_from_source_after_revision(ws, calls):
    opts, ids = await material(ws)
    opening = await ask(ws, opts, "北岸服务依赖哪个服务？")
    assert opening["workspace"].get("graph_status") is None
    change = await ws.client.post(
        f"items/{ids[1]}/versions", json={"expected_version": 1, "content": "白塔服务的负责人是青禾。"},
    )
    assert change.status_code == 200
    response = await ws.client.post(CHAT, json={
        "workspace": opts, "message": "那个服务的负责人是谁？",
        "conversation_id": opening["conversation_id"],
    })
    assert response.status_code == 200
    assert A in calls[-1] and "青禾" in calls[-1] and "林溪" not in calls[-1]
    assert "那个服务的负责人是谁？" in calls[-1]
    async with ws.sessions() as db:
        newest = await db.scalar(select(Message).where(
            Message.conversation_id == UUID(opening["conversation_id"]), Message.role == "assistant",
        ).order_by(Message.created_at.desc()).limit(1))
    assert newest.metadata_["workspace"]["graph_followup"] is True
    assert newest.metadata_["workspace"]["graph_status"] == "used"
    await ask(ws, opts, "那个服务的负责人是谁？")
    assert "Linked evidence" not in calls[-1]
