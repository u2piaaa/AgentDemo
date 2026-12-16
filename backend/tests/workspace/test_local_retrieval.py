"""Integration probes for local vectors. The optional test uses the exact installer assets."""

from uuid import UUID

import pytest
from sqlalchemy import select, update

from app.models import KnowledgeChunk
from app.services import local_encoder
from app.services.rag import RagService
from app.workspace_schemas import MemoryScope

pytestmark = pytest.mark.integration


async def fake_vectors(texts):
    return [[1.0 if "工作" in t else 0.99, 0.01] + [0.0] * 510 for t in texts]


async def test_local_ranking_never_exposes_outside_scope_and_preserves_remote(ws, monkeypatch):
    monkeypatch.setattr(local_encoder, "encode", fake_vectors)

    async def forbidden(*args):
        pytest.fail("offline reindex must not use provider credentials")

    monkeypatch.setattr("app.services.model_gateway.ModelGateway.embed_texts", forbidden)
    c = ws.client
    a, b = [(await c.post("spaces", json={"name": name})).json()["id"] for name in ("白鹭", "雪松")]
    for name, scope in [("TK-7819", a), ("TK-7810", b)]:
        result = (
            await c.post(
                "items",
                json={
                    "title": "工作记录",
                    "content": "调查工单 " + name,
                    "space_ids": [scope],
                },
            )
        ).json()
        assert result["local_index"]
    async with ws.sessions() as db:
        local = RagService(
            db, ws.owner, scope=MemoryScope(mode="spaces", space_ids=[a]), offline=True
        )
        assert "TK-7819" in (await local.search("查看工作安排"))[0].content
        assert not await local.search("TK-7810 的工单")
        assert not await RagService(db, ws.other, scope=MemoryScope(), offline=True).search("工作")
        assert not await RagService(
            db, ws.owner, scope=MemoryScope(mode="none"), offline=True
        ).search("工单")
        assert not await RagService(db, ws.owner, offline=True).search("工作")
        all_docs = RagService(db, ws.owner, scope=MemoryScope(), offline=True)
        hits = await all_docs.search("TK-7810 的工单")
        assert len(hits) == 1 and hits[0].evidence["local_rank"] == 1
        document_id = UUID(result["document_id"])
        chunk = KnowledgeChunk
        where = chunk.document_id == document_id
        previous = await db.scalar(select(chunk.id).where(where))
        await db.execute(
            update(chunk).where(where).values(local_embedding=None, embedding=[1.0] * 1536)
        )
        doc = await all_docs.reindex_document(document_id)
        assert doc.metadata_["local_chunks"] == 1 and doc.metadata_["embedded_chunks"] == 1
        assert (
            await db.scalar(select(chunk.id).where(where, chunk.local_embedding.is_not(None)))
            == previous
        )


@pytest.mark.skipif(not local_encoder.available(), reason="requires pinned local encoder")
async def test_real_pgvector_recall_with_held_out_chinese_queries(ws):
    pytest.importorskip("onnxruntime")
    pytest.importorskip("tokenizers")
    corpus = [
        ("搭乘国内航班时允许随身携带的箱子不能超过七公斤。", "坐飞机手提行李能有多重？"),
        ("公司餐厅中午十一点开始供应午餐。", "食堂几点开饭？"),
        ("遗失工牌需要到行政部门补办。", "员工证弄丢了找谁？"),
        ("开发环境通过容器编排启动。", "程序员本机怎么把服务跑起来？"),
    ]
    for i, (body, _) in enumerate(corpus):
        response = await ws.client.post("items", json={"title": f"手册 {i}", "content": body})
        assert response.status_code == 201
    async with ws.sessions() as db:
        rag = RagService(db, ws.owner, scope=MemoryScope(), offline=True)
        for doc, question in corpus:
            hits = await rag.search(question)
            assert hits and hits[0].content == doc, (question, hits)
        assert not await rag.search("木星上有海洋吗？")


@pytest.mark.skipif(not local_encoder.available(), reason="requires pinned local encoder")
async def test_real_pgvector_end_to_end_ranks_and_abstention(ws):
    from pathlib import Path
    from runpy import run_path

    cases = run_path(str(Path(__file__).parents[2] / "scripts/compare_memory_models.py"))
    pairs, misses = cases["PAIRS"], cases["MISSES"]

    pytest.importorskip("onnxruntime")
    pytest.importorskip("tokenizers")
    for i, (text, _) in enumerate(pairs):
        response = await ws.client.post("items", json={"title": f"备忘 {i}", "content": text})
        assert response.status_code == 201
    async with ws.sessions() as db:
        rag = RagService(db, ws.owner, scope=MemoryScope(), offline=True)
        lexical, combined = [], []
        for i, (text, query) in enumerate(pairs, 1):
            keyword_hits = await rag._search_by_keywords(query, None, 3)
            hits = await rag.search(query, limit=3)
            for ranks, result in ((lexical, keyword_hits), (combined, hits)):
                ranks.append(next((n for n, h in enumerate(result, 1) if h.content == text), 0))
            if combined[-1] != 1:
                print(f"#{i} expected {combined[-1]}, first found {[hit.title for hit in hits]}")
        for name, ranks in (("keywords", lexical), ("combined", combined)):
            print(f"{name} top-1 {ranks.count(1)}, top-3 {sum(bool(r) for r in ranks)}")
        assert combined.count(1) >= 21 and combined.count(1) > lexical.count(1)
        for query in misses:
            assert not await rag.search(query), query


# Kept separate from the original 24-question model selection sample.
GENERALIZATION = [
    ("在职同事每年有十天带薪休假。", "公司一年能休几天年假？"),
    ("南区门店的无线网络出现问题请联系信息中心。", "店里的 WiFi 连不上该找谁？"),
    ("线上培训录像会保留三个月。", "上课的回放可以看多久？"),
    ("退货时寄回上海青浦的售后仓。", "买的东西想退掉要发到哪里？"),
    ("黑白打印选择设备 Print-220，彩色选用 Print-305。", "打彩色照片要选哪台机器？"),
    ("小羽出生在九月二十二日。", "小羽的生日是什么时候？"),
    ("公司车辆仅限预约后在工作日使用。", "周日能借公车吗？"),
    ("行远项目的储存引擎选了 MariaDB。", "行远用什么数据库？"),
    ("雁南计划由杜航牵头，叶宁负责审核。", "雁南的负责人是谁？"),
    ("雁南的开发经费为八万元整。", "雁南的研发预算有多少？"),
    ("行远的年度经费为九万元。", "行远的预算是多少？"),
    ("远程接入需要先连接公司的虚拟专用网络。", "在家怎么访问内网？"),
]
UNRELATED = ["夏至几点日落？", "西湖边有什么景点？", "怎样烘焙酸面包？", "冥王星有几颗卫星？"]


@pytest.mark.skipif(not local_encoder.available(), reason="requires pinned local encoder")
@pytest.mark.parametrize("check_new", [False, True], ids=["model_selection", "independent"])
async def test_offline_chat_preserves_evidence_on_paraphrases(ws, check_new):
    """Exercise the actual user-facing citation list, after the fact filters."""
    import json
    from pathlib import Path
    from runpy import run_path

    pytest.importorskip("onnxruntime")
    pytest.importorskip("tokenizers")
    cases = run_path(str(Path(__file__).parents[2] / "scripts/compare_memory_models.py"))
    pairs = GENERALIZATION if check_new else cases["PAIRS"]
    for i, (body, _) in enumerate(pairs):
        response = await ws.client.post("items", json={"title": f"备忘 {i + 1}", "content": body})
        assert response.status_code == 201

    async def query(question):
        response = await ws.client.post(
            "http://fixture/api/conversations/chat/stream",
            json={
                "message": question,
                "workspace": {
                    "scope": {"mode": "universal"},
                    "model_ids": ["local"],
                    "tools_enabled": False,
                },
            },
        )
        assert response.status_code == 200
        end = response.text.replace("\r\n", "\n").split("event: done\ndata: ")
        assert len(end) == 2, response.text[-180:]
        return json.loads(end[1].splitlines()[0])["citations"]

    ranks = []
    for i, (body, question) in enumerate(pairs, 1):
        evidence = await query(question)
        rank = next((n for n, h in enumerate(evidence, 1) if h["content"] == body), 0)
        if rank != 1:
            print(i, question, "rank", rank, "returned", [h["title"] for h in evidence])
        ranks.append(rank)
    print("Chat first", ranks.count(1), "any", sum(bool(n) for n in ranks))
    for unrelated in UNRELATED if check_new else cases["MISSES"]:
        assert not await query(unrelated)
    assert ranks.count(1) >= (8 if check_new else 23)


async def test_retrieval_prefix_only_breaks_accepted_ties_in_the_same_scope(ws, monkeypatch):
    import math

    calls = []

    async def vectors(texts):
        result = []
        for text in texts:
            calls.append(text)
            x, y = {
                "甲表": (0.72, 0.03),
                "乙表": (0.70, 0.70),
                "丙表": (0.12, 0.98),
                "其他空间": (0.7, 0.71),
            }.get(text, (0, 1) if text.startswith("为这个句子生成表示") else (1, 0))
            result.append([x, y, math.sqrt(max(0, 1 - x * x - y * y))] + [0.0] * 509)
        return result

    monkeypatch.setattr(local_encoder, "encode", vectors)
    c = ws.client
    sid = (await c.post("spaces", json={"name": "春天"})).json()["id"]
    for text in ("甲表", "乙表", "丙表", "其他空间"):
        response = await c.post(
            "items",
            json={
                "title": text,
                "content": text,
                "space_ids": [] if text == "其他空间" else [sid],
            },
        )
        assert response.status_code == 201

    async with ws.sessions() as db:
        rag = RagService(
            db, ws.owner, scope=MemoryScope(mode="spaces", space_ids=[sid]), offline=True
        )
        result = await rag.search("应该去哪办理？")
        assert [item.content for item in result] == ["乙表", "甲表"]
        assert result[0].evidence["local_raw_score"] < result[1].evidence["local_raw_score"]
        calls.clear()
        assert not await rag.search("查找 XR-7301")
        assert len(calls) == 1


async def test_equal_score_shortlist_is_repeatable_across_fresh_imports(ws, monkeypatch):
    """Ties crossing SQL LIMIT and RRF must not use freshly generated IDs as relevance."""
    from app.schemas import KnowledgeDocumentCreate

    monkeypatch.setattr(local_encoder, "encode", fake_vectors)
    contents = [f"工作记录 项目 N{i:02d}" for i in range(24)]

    async def import_and_search(items):
        async with ws.sessions() as db:
            rag = RagService(db, ws.owner, scope=MemoryScope(mode="universal"), offline=True)
            for content in items:
                await rag.index_text(KnowledgeDocumentCreate(title="周会", content=content), commit=False)
            await db.flush()
            lexical = await rag._search_by_keywords("工作记录", None, 9)
            dense = await rag._search_by_local_vector("工作记录", None, 9)
            combined = rag._fuse([], lexical, 4, dense)
            await db.rollback()
            assert len(lexical) == len(dense) == 9 and len(combined) == 4
            return [[row.content for row in group] for group in (lexical, dense, combined)]

    assert await import_and_search(contents) == await import_and_search(reversed(contents))
