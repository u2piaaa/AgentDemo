"""Opt-in 2026 retrieval and evidence tests. See docs/agent/rag-2026.md."""

from collections import Counter
import json
import os
from pathlib import Path
from statistics import median, quantiles
from time import perf_counter

import pytest
from sqlalchemy import text

from app.schemas import KnowledgeDocumentCreate
from app.services import local_encoder, memory_query, memory_recall, retrieval_plan
from app.workspace_schemas import MemoryScope
from rag2026.datasets import fingerprint
from rag2026.pools import pools
from rag_probe import ObservedSearch


ROOT = os.getenv("AGENTDEMO_RAG_BENCH")
STAGES = ("lexical", "dense", "fused", "hybrid", "evidence")


def metrics(ranked, gold):
    # Each chunk consumes a slot. Repeated hits cannot inflate document recall.
    first = next((i for i, doc in enumerate(ranked[:3], 1) if doc in gold), 0)
    covered = set(ranked[:3]) & gold
    return {
        "hit1": int(first == 1),
        "hit3": int(bool(first)),
        "mrr3": 1 / first if first else 0,
        "recall3": len(covered) / len(gold),
        "all3": int(gold == covered),
        "all4": int(gold <= set(ranked[:4])),
    }


def summary(rows):
    positives = [row for row in rows if row["gold"]]
    report = {"n": len(positives)}
    for stage in STAGES:
        scores = Counter()
        for row in positives:
            scores.update(metrics(row[stage], set(row["gold"])))
        report[stage] = {k: round(v / len(positives), 5) for k, v in scores.items()}
    negative = [row for row in rows if not row["gold"]]
    if negative:
        report["unanswerable"] = len(negative)
        report["empty_evidence"] = sum(not r["evidence"] for r in negative)
    return report


async def search(rag, query, task, doc_ids):
    start = perf_counter()
    adaptive = os.getenv("AGENTDEMO_RAG_ADAPTIVE") == "1"
    limit = retrieval_plan.evidence_limit(query) if adaptive else 4
    hits = await rag.search(query, limit=limit)
    evidence = await memory_recall.supporting_documents(
        rag.session, rag.user_id, rag.scope, query, hits, []
    )
    ms = (perf_counter() - start) * 1000
    assert await rag.local_query(query) is not None
    result = {"ms": ms, "group": task["group"], "id": task["id"], "gold": task["gold"]}
    for key, stage in zip(STAGES, (rag.lexical, rag.dense, rag.fused, hits, evidence), strict=True):
        result[key] = [doc_ids[doc.title] for doc in stage[:limit]]
    if adaptive:
        result["limit"] = limit
    return result, evidence


async def benchmark(db, owner, name, root):
    rag = ObservedSearch(db, owner, scope=MemoryScope(mode="universal"), offline=True)
    rows, expanded = [], []
    count = chunks = 0
    elapsed = 0
    for docs, tasks in pools(name, root):
        start = perf_counter()
        # Source paths and published row order can leak titles or gold labels.
        ids = {f"{i:06d}": k for i, k in enumerate(sorted(docs, key=fingerprint))}
        for title, key in ids.items():
            doc = await rag.index_text(
                KnowledgeDocumentCreate(title=title, content=docs[key]),
                commit=False,
            )
            meta = doc.metadata_
            assert meta["chunk_count"] == meta["local_chunks"] > 0
            assert meta["embedded_chunks"] == 0
            chunks += meta["chunk_count"]
            count += 1
            if count % 500 == 0:
                print(name, "indexed", count, flush=True)
        await db.flush()
        if len(docs) > 100:
            # Give a freshly migrated test DB statistics for the bulk import.
            await db.execute(text("ANALYZE knowledge_documents, knowledge_chunks"))
        elapsed += perf_counter() - start
        for task in tasks:
            assert (
                task["gold"]
                or task.get("answerability") == "UNANSWERABLE"
                or task["group"] == "null_query"
            )
            assert set(task["gold"]) <= docs.keys()
            prev = task.get("prev")
            history = [{"role": "user", "content": prev}] if prev else []
            query = memory_query.contextualize(task["query"], history)
            row, evidence = await search(rag, query, task, ids)
            if os.getenv("AGENTDEMO_RAG_REPLAY"):
                row["citations"] = [item.model_dump() for item in evidence]
            rows.append(row)
            alternate = task.get("expanded") or (prev + "\n" + task["query"] if prev else "")
            if alternate and alternate != query:
                other, _ = await search(rag, alternate, task, ids)
                expanded.append(other)
            if len(rows) % 50 == 0:
                print(name, "queries", len(rows), flush=True)
        # Each strat_local question gets exactly its own pool.
        await db.rollback()
    times = [r["ms"] for r in rows]
    details = {
        "documents": count,
        "chunks": chunks,
        "index_s": round(elapsed, 2),
        "median_ms": round(median(times), 1),
        "p95_ms": round(quantiles(times, n=100)[94], 1),
        "primary": summary(rows),
        "groups": {
            g: summary([r for r in rows if r["group"] == g])
            for g in sorted({r["group"] for r in rows})
        },
    }
    if os.getenv("AGENTDEMO_RAG_ADAPTIVE") == "1":
        positives = [r for r in rows if r["gold"]]
        details["adaptive"] = {
            "requested": dict(Counter(r["limit"] for r in rows)),
            "all_returned": sum(set(r["gold"]) <= set(r["evidence"]) for r in positives),
        }
    if expanded:
        changed = {r["id"] for r in expanded}
        details["paired"] = summary([r for r in rows if r["id"] in changed])
        details["expanded"] = summary(expanded)
    print(name, json.dumps(details, ensure_ascii=False), flush=True)
    if folder := os.getenv("AGENTDEMO_RAG_RESULTS"):
        path = Path(folder) / f"{name}.json"
        with path.open("x", encoding="utf-8") as output:
            json.dump(dict(details, rows=rows, other=expanded), output)
    return rows


@pytest.mark.integration
@pytest.mark.skipif(not ROOT, reason="opt-in public RAG benchmarks")
@pytest.mark.parametrize(
    "name,expected",
    [
        ("zh", 500),
        ("strat_local", 200),
        ("strat_shared", 200),
        ("ragbench", 92),
        ("mtrag", 429),
        ("enterprise", 130),
        ("ecom", 150),
        ("du", 150),
        ("t2", 150),
        ("hotpotqa", 99),
        ("musique", 90),
        ("multihoprag", 100),
        ("crud", 90),
        ("rgb", 100),
    ],
)
async def test_benchmark(ws, name, expected):
    assert local_encoder.available()
    async with ws.sessions() as db:
        rows = await benchmark(db, ws.owner, name, Path(ROOT))
    assert len(rows) == len({r["id"] for r in rows}) == expected


def test_metrics():
    scores = metrics(["x", "a", "a", "b"], {"a", "b"})
    assert scores == {"hit1": 0, "hit3": 1, "mrr3": 0.5, "recall3": 0.5, "all3": 0, "all4": 1}
    assert metrics([], {"a"})["mrr3"] == 0
    assert metrics(["x", "x", "x", "a"], {"a"})["hit3"] == 0


def test_absent_labels_are_not_retrieval_misses():
    yes = dict(id="p", gold=["doc"], **{k: ["doc"] for k in STAGES})
    no = dict(id="n", gold=[], **{k: [] for k in STAGES})
    report = summary([yes, no])
    assert report["n"] == report["unanswerable"] == report["empty_evidence"] == 1
    assert report["evidence"]["recall3"] == 1
    assert summary([no])["evidence"] == {}


def test_multiline_law_passage():
    from rag2026.datasets import law_articles

    assert law_articles("0\t甲\n乙\\n丙\n1\t丁\n") == {"0": "甲\n乙\n丙", "1": "丁"}


def test_answer_scoring():
    from rag2026.answers import normalize
    from rag2026.cn_answers import char_f1, judge

    assert normalize("The Paris [1][3].") == "paris"
    assert normalize("two [1, 2]") == "two"
    assert char_f1("甲乙乙 [1]", "乙甲") == pytest.approx(0.8)
    task = {"answers": [["甲", "A"], ["乙"]], "gold": ["doc"]}
    assert judge(task, "A 乙") == 1
    assert judge(task, "甲") == 0
    assert judge(dict(task, fake="丙"), "甲乙") == 0
    assert judge(dict(task, fake="丙"), "事实性错误，甲乙") == 1
    assert judge(dict(task, gold=[]), "信息不足。") == 1
    assert judge(dict(task, gold=[]), "甲。信息不足。") == 0
