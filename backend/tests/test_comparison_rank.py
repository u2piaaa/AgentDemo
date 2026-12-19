"""Selection-only comparison: no downloaded models, database or network."""

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.services import multilingual, rag
from app.workspace_schemas import MemoryScope


def document(*texts, version=1):
    doc = SimpleNamespace(
        id=uuid4(),
        title="Notes",
        source_type="text",
        source_uri=None,
        item_id=uuid4(),
        version=version,
        conversation_id=None,
        metadata_={"chunker_version": "paragraph-v1", "chunk_count": len(texts)},
    )
    pieces = []
    pos = 0
    for index, text in enumerate(texts):
        part = SimpleNamespace(
            chunk_index=index,
            content=text,
            metadata_={"start_char": pos, "end_char": pos + len(text)},
        )
        pieces.append((part, doc))
        pos += len(text)
    return pieces


def offline(monkeypatch, *docs):
    scope = MemoryScope(mode="items", item_ids=[d[0][1].item_id for d in docs])
    gateway = SimpleNamespace(settings=SimpleNamespace(rag_rerank_candidates=20))
    monkeypatch.setattr(rag, "ModelGateway", lambda: gateway)
    service = rag.RagService(
        SimpleNamespace(execute=AsyncMock()), uuid4(), scope=scope, offline=True
    )
    for channel in ("keywords", "local_vector", "vector"):
        monkeypatch.setattr(service, f"_search_by_{channel}", AsyncMock(return_value=[]))
    return service


def result(rows):
    return SimpleNamespace(all=lambda: rows)


def pick(groups, doc):
    return groups[str(doc[0][1].item_id)]


async def test_same_primary_and_one_multilingual_run_per_selection(monkeypatch):
    book = document("出发通知。", "换乘地点。", "延误说明。", version=4)
    guide = document("Market", "Onward service", "Station", "Clock", "Bus")
    service = offline(monkeypatch, book, guide)
    service._search_by_keywords.return_value = [service._citation(*book[1], 1, "keyword")]
    service.session.execute.side_effect = [
        result(book + guide),
        result(book + guide),
        result([book[2], book[0]]),
    ]
    calls = []

    def score(query, windows, deadline):
        calls.append(windows)
        return [0.87, 0.78, 0.91, 0.90, 0.65]

    monkeypatch.setattr(multilingual, "available", lambda: True)
    monkeypatch.setattr(multilingual, "run", score)
    query = "在哪里换乘夜班车？"
    original = await service.selected_passages(query)
    groups = await service.comparison_passages(query)
    assert len(calls) == 2 and calls[0] == calls[1] == [c.content for c, _ in guide]
    assert len(original) == len(groups) == 2
    for item in original:
        assert groups[item.evidence["item_id"]][0] == ("primary", item)
    assert [(r, c.chunk_index) for r, c in pick(groups, guide)] == [
        ("primary", 2),
        ("match", 3),
        ("match", 0),
    ]
    assert [(r, c.chunk_index) for r, c in pick(groups, book)] == [
        ("primary", 1),
        ("context", 0),
        ("context", 2),
    ]
    assert service.session.execute.await_count == 3
    for doc in (book, guide):
        for _, hit in pick(groups, doc):
            chunk, source = doc[hit.chunk_index]
            assert hit.content == chunk.content
            assert hit.evidence["start_char"] == chunk.metadata_["start_char"]
            assert hit.evidence["end_char"] == chunk.metadata_["end_char"]
            assert hit.evidence["version"] == source.version


async def test_ranked_alternatives_are_distinct_and_bounded(monkeypatch):
    shared = "The address of the new terminal.".ljust(120)
    texts = ["Tickets.", "Tickets.", "Trail.", "Fees.", "Route: " + shared, shared + "\nCC BY-SA"]
    monkeypatch.setattr(multilingual, "available", lambda: True)
    monkeypatch.setattr(multilingual, "run", lambda *args: [0.9, 0.89, 0.81, 0.72, 0.87, 0.96])
    ranks = await multilingual.shortlist("车站搬到哪里？", {"notes": texts})
    assert [i for i, _ in ranks["notes"]] == [4, 0, 2]
    assert ranks["notes"][0][1] == pytest.approx(0.96)
    monkeypatch.setattr(multilingual, "run", lambda *args: [0.91, 0.72, 0.24])
    ranks = await multilingual.shortlist("车站搬到哪里？", {"notes": texts[:3]})
    assert [i for i, _ in ranks["notes"]] == [0]


@pytest.mark.parametrize("query", ["", "QZ-7042", "可能在哪里换乘？"])
async def test_opening_and_neighbor_are_not_matches(monkeypatch, query):
    doc = document("A mountain path.", "The bell tower.")
    service = offline(monkeypatch, doc)
    monkeypatch.setattr(multilingual, "available", lambda: False)
    service.session.execute.side_effect = [result(doc[:1]), result(doc[1:])]
    groups = await service.comparison_passages(query)
    (role, anchor), (label, other) = pick(groups, doc)
    assert (role, anchor.retrieval_method) == ("primary", "selected_excerpt")
    assert (label, other.retrieval_method) == ("context", "selected_context")
    assert other.chunk_index == 1


async def test_neighbor_keeps_identifier_boundaries_and_offsets(monkeypatch):
    doc = document("工单 QZ-7042", "其他编号 QZ-7042", "１ 后续说明")
    service = offline(monkeypatch, doc)
    service._search_by_keywords.return_value = [service._citation(*doc[0], 2, "keyword")]
    service.session.execute.side_effect = [result([doc[1]])]
    groups = await service.comparison_passages("查 QZ-7042")
    (_, primary), (_, context) = pick(groups, doc)
    assert primary.content.endswith("QZ-7042")
    assert "QZ-7042" not in context.content
    assert context.evidence["truncated"]
    assert context.evidence["end_char"] == len(primary.content) + len(context.content)


@pytest.mark.parametrize("reason", ["unscoped", "spaces", "online", "anonymous", "overlong"])
async def test_comparison_requires_bounded_owned_offline_selection(monkeypatch, reason):
    service = offline(monkeypatch, document("One page."))
    if reason == "unscoped":
        service.scope = None
    if reason == "spaces":
        service.scope = MemoryScope(mode="spaces", space_ids=[uuid4()])
    if reason == "online":
        service.offline = False
    if reason == "anonymous":
        service.user_id = None
    with pytest.raises(ValueError):
        await service.comparison_passages("词" * 513 if reason == "overlong" else "换乘车站")
    service.session.execute.assert_not_awaited()
    service._search_by_keywords.assert_not_awaited()


@pytest.mark.parametrize("reason", ["too_long", "timeout", "flat", "no_model", "many_items"])
async def test_fallback_keeps_lexical_primary_and_one_batch_of_neighbors(monkeypatch, reason):
    count = multilingual.MAX_CHUNKS + 1 if reason == "too_long" else 4
    docs = [
        document(*[f"Schedule {i} page {j}" for j in range(count)])
        for i in range(8 if reason == "many_items" else 1)
    ]
    service = offline(monkeypatch, *docs)
    hits = [service._citation(*doc[1], 4, "keyword") for doc in docs]
    service._search_by_keywords.return_value = hits
    calls = []

    def encode(query, samples, deadline):
        calls.append(samples)
        if reason == "timeout":
            raise TimeoutError
        return [0.87] * len(samples)

    monkeypatch.setattr(multilingual, "available", lambda: reason != "no_model")
    monkeypatch.setattr(multilingual, "run", encode)
    reads = [] if reason in {"many_items", "no_model"} else [result(docs[0])]
    reads.append(result([d[i] for d in docs for i in (0, 2)]))
    service.session.execute.side_effect = reads
    groups = await service.comparison_passages("换乘信息在哪里？")
    assert len(groups) == len(docs)
    assert len(calls) == int(reason in {"timeout", "flat"})
    assert service.session.execute.await_count == len(reads)
    for doc in docs:
        group = pick(groups, doc)
        assert group[0][1].retrieval_method == "keyword"
        assert [(r, c.chunk_index) for r, c in group] == [
            ("primary", 1),
            ("context", 0),
            ("context", 2),
        ]


async def test_repeated_tail_does_not_return_as_an_adjacent_passage(monkeypatch):
    shared = "The map of the bus stop.".ljust(120)
    doc = document("Ticket office. " + shared, shared + "\nCC BY-SA")
    service = offline(monkeypatch, doc)
    monkeypatch.setattr(multilingual, "available", lambda: True)
    monkeypatch.setattr(multilingual, "run", lambda *args: [0.81, 0.91])
    service.session.execute.side_effect = [result(doc), result([doc[1]])]
    groups = await service.comparison_passages("巴士停在哪里？")
    [(kind, hit)] = pick(groups, doc)
    assert kind == "primary" and hit.content == doc[0][0].content


async def test_partial_shortlist_cannot_mix_neighbors_and_matches_from_other_revisions(monkeypatch):
    doc = document("Opening", "Market", "Ferry", "Temple")
    stale = document("Changed", "Old market", version=2)
    stale[0][1].item_id = doc[0][1].item_id
    service = offline(monkeypatch, doc)
    monkeypatch.setattr(multilingual, "available", lambda: True)
    monkeypatch.setattr(multilingual, "run", lambda *args: [0.60, 0.78, 0.92, 0.71])
    service.session.execute.side_effect = [result(doc), result([doc[0], stale[1], doc[1], doc[3]])]
    groups = await service.comparison_passages("轮渡几点开船？")
    assert [(r, c.content) for r, c in pick(groups, doc)] == [
        ("primary", "Ferry"),
        ("match", "Market"),
        ("context", "Temple"),
    ]
