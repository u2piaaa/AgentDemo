"""Cross-document lookups against an isolated, migrated PostgreSQL database."""

from datetime import UTC, datetime
import os
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.models import (
    BodyIndex,
    BodyLink,
    KnowledgeChunk,
    LibraryItem,
    MemorySpace,
    SpaceLink,
    User,
)
from app.services import body_index, library, local_encoder
from app.services.graph_recall import augment
from app.services.rag import Citation
from app.workspace_schemas import MemoryScope

pytestmark = pytest.mark.integration

A = "栖雪出身于云枝家族。"
B = "雾桥堡是云枝家族的居城。"
Q = "栖雪所属家族的驻地在哪里？"


@pytest.fixture
async def session(monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    monkeypatch.setattr(local_encoder, "encode", AsyncMock(return_value=[]))
    engine = create_async_engine(url)
    try:
        async with engine.connect() as connection:
            # The ordinary application builder commits as it goes. Keep each case
            # inside an outer test transaction, including any failed assertions.
            root = await connection.begin()
            async with AsyncSession(
                connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
            ) as db:
                yield db
            await root.rollback()
    finally:
        await engine.dispose()


async def user(db):
    name = "graph_" + uuid4().hex[:22]
    member = User(username=name, username_normalized=name, password_hash="synthetic-fixture")
    db.add(member)
    await db.flush()
    return member.id


async def space(db, owner):
    item = MemorySpace(
        user_id=owner, name=uuid4().hex, description="", keywords=[], icon="folder", color="blue"
    )
    db.add(item)
    await db.flush()
    return item.id


async def add(db, owner, text, *, spaces=(), tags=(), title=None):
    item = LibraryItem(
        user_id=owner, kind="document", title=title or "资料 " + uuid4().hex[:6], tags=list(tags)
    )
    db.add(item)
    await db.flush()
    await library.add_links(db, item, list(spaces))
    return await library.index_revision(db, item, text, "note", None, False)


def hit(doc):
    return Citation(str(doc.id), doc.title, 0, "direct", "note", None, 0.5, "keyword")


@pytest.mark.parametrize(
    ("first", "second", "question", "roles"),
    [
        (A, B, Q, ["出身于", "驻地"]),
        (
            "Silver Linn comes from House Redwood.",
            "Mistbridge Castle is the seat of House Redwood.",
            "Where is the seat of Silver Linn's house?",
            ["出身于", "驻地"],
        ),
        (
            "北岸服务依赖白塔服务。",
            "白塔服务的负责人是林溪。",
            "北岸服务所依赖的服务由谁负责？",
            ["依赖", "负责人"],
        ),
        (
            "Northwind Service depends on Beacon Service.",
            "Beacon Service is maintained by Lin Chen.",
            "Who maintains the service that Northwind Service depends on?",
            ["依赖", "负责人"],
        ),
        (
            "白鸥家族的封地是雨鸣堡。",
            "雨鸣堡位于雾枝郡。",
            "白鸥家族的封地位于哪个地区？",
            ["封地", "位于"],
        ),
        (
            "方蕊·白枝的父亲是青舟·白枝。",
            "青舟·白枝的母亲是晴歌·雨泽。",
            "方蕊·白枝的父亲的母亲是谁？",
            ["父亲", "母亲"],
        ),
    ],
)
async def test_only_the_two_typed_literal_spans_are_added(session, first, second, question, roles):
    db, owner = session, await user(session)
    room = await space(db, owner)
    scope = MemoryScope(mode="spaces", space_ids=[room])
    preface = "🌙细雨。" * 267 + "\n密码：私人内容\n"
    docs = [
        await add(db, owner, preface + text + "\n无关的附录。", spaces=[room], tags=[category])
        for text, category in [(first, "人物"), (second, "地理")]
    ]
    direct = [hit(await add(db, owner, "另一份直接命中文本", spaces=[room])) for _ in range(4)]
    assert await augment(db, owner, scope, question, direct) is direct  # No on-read rebuild
    await body_index.build_batch(db, owner, room)
    joined = await augment(db, owner, scope, question, direct)
    assert [c.content for c in joined[:2]] == [first, second]
    assert joined[2:] == direct[:2]
    for step, (doc, citation) in enumerate(zip(docs, joined[:2], strict=True), 1):
        assert citation.document_id == str(doc.id)
        assert citation.chunk_index == 1
        assert citation.retrieval_method == "graph"
        assert citation.evidence == {
            "item_id": str(doc.item_id),
            "version": doc.version,
            "graph_step": step,
            "graph_predicate": roles[step - 1],
            "start_char": len(preface),
            "end_char": len(preface) + len(citation.content),
        }


async def test_no_cross_account_or_disjoint_space_path_even_when_both_requested(session):
    db, owner, other = session, await user(session), await user(session)
    main, aux, private = await space(db, owner), await space(db, owner), await space(db, other)
    await add(db, owner, A, spaces=[main])
    target = await add(db, owner, B, spaces=[aux])
    await add(db, other, B, spaces=[private])
    await body_index.build_batch(db, owner, None)
    await body_index.build_batch(db, other, None)
    for ids in ([main], [aux], [main, aux], [main, private], []):
        scope = MemoryScope(mode="spaces", space_ids=ids) if ids else MemoryScope()
        assert not await augment(db, owner, scope, Q, [])
    await db.execute(delete(LibraryItem).where(LibraryItem.id == target.item_id))
    await db.flush()
    assert not await augment(db, owner, MemoryScope(), Q, [])


async def test_only_current_explicit_selection_and_shared_non_excluded_links(session):
    db, owner = session, await user(session)
    main = await space(db, owner)
    origin = await add(db, owner, A, spaces=[main])
    target = await add(db, owner, B, spaces=[main])
    other = await add(db, owner, "附加选中的直接命中。", spaces=[main])
    await body_index.build_batch(db, owner, main)
    pinned = MemoryScope(mode="items", item_ids=[origin.item_id, other.item_id])
    assert not await augment(db, owner, pinned, Q, [])
    selected = MemoryScope(mode="items", item_ids=[origin.item_id, target.item_id, other.item_id])
    exact = [hit(origin), hit(other), hit(target)]
    assert await augment(db, owner, selected, Q, exact, limit=2) is exact
    joined = await augment(db, owner, selected, Q, exact, limit=3)
    assert [c.content for c in joined] == [A, B, "direct"]
    await db.execute(
        update(SpaceLink).where(SpaceLink.item_id == target.item_id).values(decision="excluded")
    )
    assert not await augment(db, owner, MemoryScope(mode="spaces", space_ids=[main]), Q, [])
    assert not await augment(db, owner, MemoryScope(), Q, [])


@pytest.mark.parametrize(
    "bad",
    ["云枝家族的驻地不是雾桥堡。", "传闻云枝家族的驻地是雾桥堡。", "云枝家族与雾桥堡。"],
)
async def test_no_co_mentions_rumours_or_negations(session, bad):
    db, owner = session, await user(session)
    doc = await add(db, owner, A)
    await add(db, owner, bad)
    await body_index.build_batch(db, owner, None)
    original = [hit(doc)]
    assert await augment(db, owner, MemoryScope(), Q, original) is original


@pytest.mark.parametrize(
    ("left", "right", "ok"),
    [
        ("小说", "剧版", False),
        ("原著", "原著 Wiki", False),
        ("版本:甲", "版本:乙", False),
        ("影视", "剧集", True),
        ("人物", "地理", True),
        ("改编", "无标签", False),
    ],
)
async def test_never_use_a_different_source_layer(session, left, right, ok):
    db, owner = session, await user(session)
    await add(db, owner, A, tags=[left])
    await add(db, owner, B, tags=[right])
    await body_index.build_batch(db, owner, None)
    assert bool(await augment(db, owner, MemoryScope(), Q, [])) == ok
    assert not await augment(db, owner, MemoryScope(), "根据原著，" + Q, [])


@pytest.mark.parametrize("conflict", ["栖雪出身于沉月家族。", "云枝家族的驻地是青石堡。"])
async def test_namesake_or_disputed_destination_is_not_a_single_path(session, conflict):
    db, owner = session, await user(session)
    await add(db, owner, A)
    await add(db, owner, B)
    await add(db, owner, conflict)
    await body_index.build_batch(db, owner, None)
    assert not await augment(db, owner, MemoryScope(), Q, [])


async def test_never_decide_uniqueness_from_truncated_candidates(session):
    db, owner = session, await user(session)
    for _ in range(25):
        await add(db, owner, A)
    await add(db, owner, B)
    await body_index.build_batch(db, owner, None)
    assert not await augment(db, owner, MemoryScope(), Q, [])


@pytest.mark.parametrize("reason", ["version", "algorithm", "stamp", "span", "chunk", "mismatch"])
async def test_invalid_or_stale_evidence_has_no_graph_result(session, reason):
    db, owner = session, await user(session)
    await add(db, owner, A)
    doc = await add(db, owner, B)
    await body_index.build_batch(db, owner, None)
    assert len(await augment(db, owner, MemoryScope(), Q, [])) == 2
    if reason == "version":
        stmt = update(LibraryItem).where(LibraryItem.id == doc.item_id).values(version=2)
    elif reason == "algorithm":
        stmt = update(BodyIndex).where(BodyIndex.document_id == doc.id).values(algorithm=-1)
    elif reason == "stamp":
        stmt = (
            update(BodyIndex)
            .where(BodyIndex.document_id == doc.id)
            .values(source_time=datetime(2000, 1, 1, tzinfo=UTC))
        )
    elif reason == "span":
        stmt = update(BodyLink).where(BodyLink.document_id == doc.id).values(start_char=2)
    elif reason == "mismatch":
        stmt = (
            update(KnowledgeChunk)
            .where(KnowledgeChunk.document_id == doc.id)
            .values(content=B.replace("雾桥堡", "石桥堡"))
        )
    else:
        stmt = (
            update(KnowledgeChunk)
            .where(KnowledgeChunk.document_id == doc.id)
            .values(metadata_={"start_char": "invalid", "end_char": 100})
        )
    await db.execute(stmt)
    assert not await augment(db, owner, MemoryScope(), Q, [])
