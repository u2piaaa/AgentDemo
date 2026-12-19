"""Only synthetic material. Test the full projection on the same schema as the client."""

import asyncio
from datetime import timedelta
import os
from uuid import uuid4

from fastapi import HTTPException
import pytest
from sqlalchemy import delete, func, select, text as sql, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models import (
    BodyIndex,
    BodyLink,
    BodyTerm,
    KnowledgeDocument,
    LibraryItem,
    MemorySpace,
    SpaceLink,
    User,
)
from app.services import body_index
from app.services.body_index import analyze, build_batch
from app.services.body_map import balance_scripts, body_map, projection_plan

INTRO = "伊苓·白鹭出身于白鹭家族。白鹭家族与砂鲸家族联姻。"
WEST = "银隼家族的封地是雨鸣堡。雨鸣堡位于雾枝郡。"
EAST = "银隼家族的封地是松竹堡。"


def test_a_named_subject_replaces_the_same_generic_term():
    nodes, _, _ = analyze("远行", "洛茵持有琉光权杖。寒枝剑是洛茵的佩剑。")
    subject = [n for n in nodes if n["label"] == "洛茵"]
    assert len(subject) == 1
    assert subject[0]["kind"] == "person" and subject[0]["mentions"] == 2
    assert not any(n["label"] == "佩剑" for n in nodes)


def test_balance_does_not_merge_names_or_overpromote_an_isolated_mention():
    english = [
        dict(id=f"town{i}", label=f"Town {i}", documents=50, score=100 - i * 0.5)
        for i in range(120)
    ]
    chinese = [dict(id=f"place{i}", label=f"云港{i}", documents=6, score=30 - i) for i in range(7)]
    rare = dict(id="rare", label="城西", documents=1, score=1)
    assert balance_scripts(english + [rare])[-1]["score"] == 1
    mixed = balance_scripts(sorted([*english, *chinese, rare], key=lambda row: -row["score"]))
    assert any(n["label"].startswith("云港") for n in mixed[:4])
    assert any(n["label"].startswith("Town") for n in mixed[:4])
    assert len(mixed) == 128 and mixed[-1]["score"] <= 4


def test_private_lines_preserve_positions_without_stitching_people_together():
    body = "🌐 编年史\n" + INTRO + "\n密码 夏冰家族与风钩家族联姻。\n" + WEST
    nodes, edges, redacted = analyze("正文", body)
    assert redacted and nodes and edges
    assert "夏冰" not in str(nodes) and "风钩" not in str(edges)
    for node in nodes:
        assert node["label"] == body[node["start_char"] : node["end_char"]]
    for link in edges:
        excerpt = body[link["start_char"] : link["end_char"]]
        assert "\n" not in excerpt and "密码" not in excerpt
        assert (link["predicate"] == body_index.CO_MENTION) is link["inferred"]
    assert analyze("我的密钥", body) == ([], [], True)


def test_no_terms_without_body_no_edges_across_paragraphs():
    assert analyze("银隼家族", "") == ([], [], False)
    nodes, edges, _ = analyze("说明", "白鹭家族。\n银隼家族。")
    assert len(nodes) >= 2 and not edges


def test_context_does_not_compete_with_an_assertion():
    _, edges, _ = analyze("编年", WEST)
    assert any(r["inferred"] for r in edges)
    assert {r["predicate"] for r in edges if not r["inferred"]} >= {"封地", "位于"}
    assert not any(
        r["inferred"] and {r["left_node"], r["right_node"]} == {"house:银隼家族", "place:雨鸣堡"}
        for r in edges
    )


@pytest.fixture
async def archive():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    engine = create_async_engine(url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    owners = [uuid4(), uuid4()]
    spaces = [uuid4(), uuid4()]
    async with sessions() as db:
        for owner, space in zip(owners, spaces, strict=True):
            name = "map_" + owner.hex[:24]
            db.add(
                User(
                    id=owner,
                    username=name,
                    username_normalized=name,
                    password_hash="synthetic-fixture",
                )
            )
            await db.flush()
            db.add(
                MemorySpace(
                    id=space,
                    user_id=owner,
                    name=name,
                    description="",
                    icon="spark",
                    color="plum",
                    keywords=[],
                )
            )
        await db.commit()
    try:
        yield sessions, owners, spaces
    finally:
        async with sessions() as db:
            await db.execute(delete(User).where(User.id.in_(owners)))
            await db.commit()
        await engine.dispose()


async def add(
    db, owner, space, tag, text, *, decision="manual", kind="document", status="indexed", version=1
):
    item = LibraryItem(user_id=owner, kind=kind, title="只在标题的冬蕨家族", tags=[tag], version=1)
    db.add(item)
    await db.flush()
    if space:
        db.add(SpaceLink(item_id=item.id, space_id=space, decision=decision))
    doc = KnowledgeDocument(
        user_id=owner,
        item_id=item.id,
        source_type="note",
        title=item.title,
        version=version,
        library_text=text,
        status=status,
    )
    db.add(doc)
    await db.flush()
    return item.id, doc.id


@pytest.mark.integration
async def test_current_owner_scope_tag_direction_and_exact_unicode_evidence(archive):
    sessions, (owner, other), (space, outside) = archive
    body = "🌐" + "页首注记。" * 230 + "\n" + INTRO + WEST + "\n密码 羽河家族和星宿家族"
    async with sessions() as db:
        item, _ = await add(db, owner, space, "初版", body)
        await add(db, owner, space, "改编", EAST, decision="automatic")
        await add(db, owner, None, "未归类", "白鹭家族与纸鹤家族联姻。")
        await add(db, owner, space, "排除", "金桑家族", decision="excluded")
        await add(db, owner, space, "片段", "银灯家族", kind="episode")
        await add(db, owner, space, "待处理", "紫鹭家族", status="pending")
        await add(db, owner, space, "旧版", "墨雨家族", version=2)
        await add(db, other, outside, "异主", "远灯家族")
        await db.commit()
        assert (await body_map(db, owner, space))["ready"] == 0
        for operation in (body_map, build_batch):
            with pytest.raises(HTTPException) as error:
                await operation(db, owner, outside)
            assert error.value.status_code == 404
        await build_batch(db, other, outside)
        assert (await build_batch(db, owner, space, "初版"))["processed"] == 1
        assert (await build_batch(db, owner, space)) == {
            "processed": 1,
            "total": 2,
            "ready": 2,
            "redacted": 1,
        }
        assert (await build_batch(db, owner, space))["processed"] == 0
        both = await body_map(db, owner, space)
        assert set(both["tags"]) == {"初版", "改编"}
        assert next(n for n in both["nodes"] if n["id"] == "house:银隼家族")["documents"] == 2
        assert all(
            forbidden not in str(both)
            for forbidden in ["羽河", "远灯", "紫鹭", "银灯", "墨雨", "金桑", "纸鹤", "密码"]
        )
        assert not any(n["label"] == "冬蕨家族" for n in both["nodes"])
        assert (await body_map(db, owner, space, query="%"))["nodes"] == []
        assert (await body_map(db, owner, space, query="不存在"))["edges"] == []
        assert (await body_map(db, owner, space, tag="其他"))["total"] == 0
        first = await body_map(db, owner, space, "初版", query="银隼")
        assert first["nodes"][0]["id"] == "house:银隼家族" and "松竹堡" not in str(first)
        link = next(e for e in first["edges"] if e["predicate"] == "封地")
        assert (link["left"], link["right"]) == ("house:银隼家族", "place:雨鸣堡")
        for part in first["edges"] + first["nodes"]:
            for ref in part["evidence"]:
                assert ref["item_id"] == str(item) and ref["tags"] == ["初版"]
                assert ref["excerpt"] == body[ref["start"] : ref["end"]]
        houses = await body_map(db, owner, space, kind="house")
        assert houses["nodes"][0]["kind"] == "house" and houses["edges"]
        assert not (await body_map(db, owner, space, query="银隼", kind="event"))["nodes"]
        castles = await body_map(db, owner, space, focus="house:银隼家族", kind="place")
        assert {n["id"] for n in castles["nodes"]} == {
            "house:银隼家族",
            "place:松竹堡",
            "place:雨鸣堡",
        }
        focus = await body_map(db, owner, space, focus="house:银隼家族")
        assert {e["right"] for e in focus["edges"] if e["predicate"] == "封地"} == {
            "place:雨鸣堡",
            "place:松竹堡",
        }
        assert all("house:银隼家族" in (e["left"], e["right"]) for e in focus["edges"])
        assert (await build_batch(db, owner, None))["total"] == 4
        assert "远灯" not in str(await body_map(db, owner, None))


@pytest.mark.integration
async def test_exclusion_stale_text_revision_and_removal_are_immediate(archive):
    sessions, (owner, _), (space, _) = archive
    async with sessions() as db:
        item, doc = await add(db, owner, space, "资料", WEST)
        await db.commit()
        await build_batch(db, owner, space)
        await db.execute(
            update(KnowledgeDocument)
            .where(KnowledgeDocument.id == doc)
            .values(
                library_text=EAST, updated_at=KnowledgeDocument.updated_at + timedelta(seconds=1)
            )
        )
        await db.commit()
        stale = await body_map(db, owner, space)
        assert not stale["nodes"] and stale["ready"] == 0
        await build_batch(db, owner, space)
        refreshed = await body_map(db, owner, space)
        assert "松竹堡" in str(refreshed) and "雨鸣堡" not in str(refreshed)
        await db.execute(
            update(SpaceLink).where(SpaceLink.item_id == item).values(decision="excluded")
        )
        await db.commit()
        assert (await body_map(db, owner, space))["total"] == 0
        assert (await body_map(db, owner, None))["ready"] == 1
        await db.execute(update(LibraryItem).where(LibraryItem.id == item).values(version=2))
        await db.commit()
        assert (await body_map(db, owner, None))["ready"] == 0
        await db.execute(delete(LibraryItem).where(LibraryItem.id == item))
        await db.commit()
        for model in (BodyIndex, BodyLink, BodyTerm):
            assert (
                await db.scalar(
                    select(func.count()).select_from(model).where(model.document_id == doc)
                )
                == 0
            )


@pytest.mark.integration
async def test_batched_build_is_resumable_through_parallel_tabs(archive, monkeypatch):
    sessions, (owner, _), (space, _) = archive
    monkeypatch.setattr(body_index, "BATCH_DOCS", 16)
    async with sessions() as db:
        for _ in range(137):
            await add(db, owner, space, "资料", WEST)
        await db.commit()

        async def run():
            async with sessions() as other:
                return await build_batch(other, owner, space)

        attempts = await asyncio.gather(run(), run(), run())
        assert all(r["processed"] <= 16 for r in attempts)
        for _ in range(10):
            result = await build_batch(db, owner, space)
            if not result["processed"]:
                break
        assert result["total"] == result["ready"] == 137
        chart = await body_map(db, owner, space)
        assert chart["ready"] == 137 and chart["edges"]
        for edge in chart["edges"]:
            assert edge["documents"] == 137 and len(edge["evidence"]) == 3


@pytest.mark.integration
async def test_body_http_controls_are_bounded_private_and_authenticated(archive):
    from fastapi import FastAPI
    import httpx
    from app.api.routes.auth import get_current_user
    from app.api.routes.workspace import router
    from app.db.database import get_session
    from app.services.workspace_changes import area_for

    sessions, (owner, _), (space, _) = archive
    app = FastAPI()
    app.include_router(router, prefix="/api")
    async with sessions() as db:
        item, doc = await add(db, owner, space, "初版", WEST)
        await db.commit()
        user = await db.get(User, owner)
        app.dependency_overrides[get_session] = lambda: db
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as http:
            root = "/api/workspace/"
            path = root + "body-map"
            build = root + "body-index"
            assert (await http.get(path)).status_code == 401
            assert (await http.post(build)).status_code == 401
            app.dependency_overrides[get_current_user] = lambda: user
            for params in (
                {"space_id": "-"},
                {"q": "k" * 109},
                {"focus": "x" * 145},
                {"neighbor": "未指定焦点"},
                {"focus": "ok", "neighbor": "x" * 109},
                {"focus": "ok", "neighbor": "\x00"},
                {"q": "\x00"},
                {"kind": "invalid"},
            ):
                assert (await http.get(path, params=params)).status_code == 422
            for tag in ["\x00", "q" * 41]:
                assert (await http.post(build, params={"tag": tag})).status_code == 422
            params = {"space_id": str(space), "tag": "初版"}
            response = await http.post(build, params=params)
            assert response.headers["cache-control"] == "no-store" and response.json()["ready"] == 1
            response = await http.get(path, params=dict(params, kind="region"))
            assert response.headers["cache-control"] == "no-store"
            assert response.json()["nodes"][0]["label"] == "雾枝郡"
            nearby = await http.get(
                path, params=dict(params, focus="place:雨鸣堡", neighbor="雾枝")
            )
            assert nearby.status_code == 200 and nearby.headers["cache-control"] == "no-store"
            assert [n["label"] for n in nearby.json()["nodes"]] == ["雨鸣堡", "雾枝郡"]
            assert area_for(build) is None

            # A saved citation must not silently follow the same item to a new revision.
            old = dict(params, item_id=str(item), item_version=1)
            await db.execute(
                update(KnowledgeDocument)
                .where(KnowledgeDocument.id == doc)
                .values(status="superseded")
            )
            await db.execute(update(LibraryItem).where(LibraryItem.id == item).values(version=2))
            db.add(
                KnowledgeDocument(
                    user_id=owner,
                    item_id=item,
                    version=2,
                    status="indexed",
                    source_type="note",
                    title="修订卷",
                    library_text=EAST,
                )
            )
            await db.commit()
            current = dict(old, item_version=2)
            assert (await http.get(path, params=old)).status_code == 404
            assert (await http.get(path, params=current)).status_code == 409
            assert (await http.post(build, params=params)).json()["processed"] == 1
            response = await http.get(path, params=current)
            assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
            assert response.json()["source"] == {
                "item_id": str(item),
                "version": 2,
                "title": "修订卷",
            }
            assert "松竹堡" in response.text and "雨鸣堡" not in response.text
            assert (await http.get(path, params=old)).status_code == 404


@pytest.mark.integration
async def test_exact_name_precedes_more_than_one_window_of_popular_substrings(archive):
    sessions, (owner, _), (space, _) = archive
    async with sessions() as db:
        # Text includes all names. Force a long tail using the projection tables so that
        # this test is independent of the number of per-file extraction candidates.
        labels = ["雾港", *(f"雾港第{i}航道" for i in range(100))]
        body = "\n".join(labels)
        _, doc = await add(db, owner, space, "记录", body)
        row = await db.get(KnowledgeDocument, doc)
        db.add(
            BodyIndex(
                document_id=doc,
                algorithm=body_index.ALGORITHM,
                source_time=row.updated_at,
                redacted=False,
            )
        )
        await db.flush()
        for i, label in enumerate(labels):
            start = body.index(label)
            db.add(
                BodyTerm(
                    document_id=doc,
                    node="place:" + label,
                    label=label,
                    kind="place",
                    mentions=1 if i == 0 else 14,
                    start_char=start,
                    end_char=start + len(label),
                )
            )
        await db.commit()
        result = await body_map(db, owner, space, query="雾港")
        assert result["limited"] and len(result["nodes"]) == 90
        assert result["nodes"][0]["label"] == "雾港"
        assert [n["label"] for n in result["nodes"] if n["exact"]] == ["雾港"]


@pytest.mark.integration
async def test_statement_displaces_only_the_in_scope_hint_for_the_same_pair(archive):
    sessions, (owner, _), (space, _) = archive
    async with sessions() as db:
        await add(db, owner, space, "叙事", WEST)
        await add(db, owner, space, "索引", "雨鸣堡、银隼家族。")
        await db.commit()
        assert (await build_batch(db, owner, space))["ready"] == 2
        focus = "house:银隼家族"
        all_tags = await body_map(db, owner, space, focus=focus)
        pairs = [e for e in all_tags["edges"] if "place:雨鸣堡" in (e["left"], e["right"])]
        assert {e["predicate"] for e in pairs} == {"封地"}
        single = await body_map(db, owner, space, tag="索引", focus=focus)
        assert [e["predicate"] for e in single["edges"]] == ["同段出现"]


@pytest.mark.integration
async def test_focus_keeps_a_less_frequent_kind_of_claim_before_both_limits(archive, monkeypatch):
    from app.services import body_map as projection

    sessions, (owner, _), (space, _) = archive
    focus = "house:银隼家族"
    async with sessions() as db:
        # All five locations occur more often than the marriage. A first
        # pass by frequency alone would drop it even at double the limit.
        for i, name in enumerate(("雨鸣堡", "松竹堡", "雨声堡", "砂叶堡", "雾石堡")):
            for _ in range(3 if i == 0 else 2):
                await add(db, owner, space, "初版", f"银隼家族的封地是{name}。")
        await add(db, owner, space, "初版", "银隼家族与砂鲸家族联姻。")
        await add(db, owner, space, "改编", "银隼家族与白鹭家族联姻。")
        await db.commit()
        while (await build_batch(db, owner, space))["processed"]:
            pass
        monkeypatch.setattr(projection, "NODE_LIMIT", 3)
        monkeypatch.setattr(projection, "EDGE_LIMIT", 2)
        graph = await body_map(db, owner, space, tag="初版", focus=focus)
        assert graph["limited"]
        assert [e["predicate"] for e in graph["edges"]] == ["封地", "联姻"]
        assert [n["id"] for n in graph["nodes"]] == [focus, "place:雨鸣堡", "house:砂鲸家族"]
        assert all(e["inferred"] is False for e in graph["edges"])
        assert graph["edges"][0]["documents"] == 3
        assert graph["edges"][1]["evidence"][0]["excerpt"] == "银隼家族与砂鲸家族联姻。"
        assert all(ref["tags"] == ["初版"] for e in graph["edges"] for ref in e["evidence"])
        places = await body_map(db, owner, space, tag="初版", focus=focus, kind="place")
        assert [e["predicate"] for e in places["edges"]] == ["封地", "封地"]
        assert all(n["kind"] == "place" for n in places["nodes"][1:])


@pytest.mark.integration
async def test_neighbor_search_filters_before_both_caps_and_keeps_the_exact_tail(archive):
    sessions, (owner, _), (space, _) = archive
    root = "region:白桦郡"
    # The last, exact label has only a proximity hint and would fall outside
    # both caps. Its siblings have stronger edges to the same region.
    labels = [*(f"Heron Bay {i}" for i in range(310)), "Heron Bay", "Port_7%", "PortX70"]
    body = "\n".join(f"{label} · 白桦郡" for label in labels)
    async with sessions() as db:
        _, doc = await add(db, owner, space, "初版", body)
        row = await db.get(KnowledgeDocument, doc)
        db.add(
            BodyIndex(
                document_id=doc,
                algorithm=body_index.ALGORITHM,
                source_time=row.updated_at,
                redacted=False,
            )
        )
        await db.flush()
        start = body.index("白桦郡")
        db.add(
            BodyTerm(
                document_id=doc,
                node=root,
                label="白桦郡",
                kind="region",
                mentions=len(labels),
                start_char=start,
                end_char=start + 3,
            )
        )
        offset = 0
        for label in labels:
            node = "place:" + body_index.normalize(label)
            end = offset + len(label)
            db.add(
                BodyTerm(
                    document_id=doc,
                    node=node,
                    label=label,
                    kind="place",
                    mentions=1,
                    start_char=offset,
                    end_char=end,
                )
            )
            weak = label == "Heron Bay"
            db.add(
                BodyLink(
                    document_id=doc,
                    left_node=node,
                    right_node=root,
                    predicate=body_index.CO_MENTION if weak else "位于",
                    inferred=weak,
                    start_char=offset,
                    end_char=end + 6,
                )
            )
            offset = end + 7
        await db.commit()
        full = await body_map(db, owner, space, focus=root)
        assert len(full["nodes"]) == 90 and full["limited"]
        assert "Heron Bay" not in {n["label"] for n in full["nodes"]}
        filtered = await body_map(db, owner, space, focus=root, neighbor=" Ｈｅｒｏｎ  BAY ")
        assert filtered["limited"] and len(filtered["nodes"]) == 90
        assert [n["id"] for n in filtered["nodes"][:2]] == [root, "place:heron bay"]
        assert [n["label"] for n in filtered["nodes"] if n["exact"]] == ["Heron Bay"]
        assert filtered["edges"][0]["inferred"] is True
        assert filtered["edges"][0]["evidence"][0]["excerpt"] == "Heron Bay · 白桦郡"
        for needle in ("_", "%", "port_7%"):
            literal = await body_map(db, owner, space, focus=root, kind="place", neighbor=needle)
            assert [r["label"] for r in literal["nodes"]] == ["白桦郡", "Port_7%"]
            assert len(literal["edges"]) == 1 and not literal["limited"]
        for needle in ("place:", "白桦", "not here"):
            absent = await body_map(db, owner, space, focus=root, neighbor=needle)
            assert [n["id"] for n in absent["nodes"]] == [root]
            assert not absent["edges"]


@pytest.mark.integration
async def test_neighbor_search_is_scoped_in_both_directions(archive):
    sessions, (owner, other), (space, outside) = archive
    async with sessions() as db:
        # A co-mention is a real, weak edge. In another edition the two
        # sentences sit in separate paragraphs with no direct edge.
        await add(db, owner, space, "连写", WEST)
        await add(db, owner, space, "初版", WEST.replace("。雨鸣堡", "。\n雨鸣堡"))
        await add(db, owner, space, "改编", EAST)
        await add(db, other, outside, "初版", "银隼家族的封地是翠湖堡。")
        await db.commit()
        await build_batch(db, owner, space)
        await build_batch(db, other, outside)
        for focus, label, kind, expected in [
            ("house:银隼家族", "堡", "place", ["雨鸣堡"]),
            ("place:雨鸣堡", "银隼", "house", ["银隼家族"]),
            ("place:雨鸣堡", "银隼", "region", []),
            ("house:银隼家族", "翠湖", "", []),
            ("house:银隼家族", "松竹", "", []),
            ("house:银隼家族", "雾枝郡", "", []),
        ]:
            data = await body_map(
                db, owner, space, tag="初版", focus=focus, query="原查询", neighbor=label, kind=kind
            )
            assert data["nodes"][0]["id"] == focus
            assert [n["label"] for n in data["nodes"][1:]] == expected
            assert all(e["left"] == focus or e["right"] == focus for e in data["edges"])
            assert all(r["tags"] == ["初版"] for e in data["edges"] for r in e["evidence"])
            assert "松竹" not in str(data) and "翠湖" not in str(data)
        weak = await body_map(
            db, owner, space, tag="连写", focus="house:银隼家族", neighbor="雾枝郡"
        )
        assert [e["predicate"] for e in weak["edges"]] == [body_index.CO_MENTION]
        assert weak["edges"][0]["inferred"] and weak["nodes"][1]["label"] == "雾枝郡"
        missing = await body_map(db, owner, space, focus="house:无名家族", neighbor="雨鸣堡")
        assert missing["nodes"] == [] and missing["edges"] == []


@pytest.mark.integration
async def test_neighbor_search_omits_unverifiable_connections(archive):
    sessions, (owner, _), (space, _) = archive
    async with sessions() as db:
        _, doc = await add(db, owner, space, "初版", WEST)
        await db.commit()
        await build_batch(db, owner, space)
        baseline = await body_map(db, owner, space, focus="house:银隼家族", neighbor="雨鸣堡")
        assert len(baseline["edges"]) == 1
        # A label on its own does not establish a direct connection. Simulate
        # an unusable evidence offset without changing either valid name.
        await db.execute(
            update(BodyLink).where(BodyLink.document_id == doc).values(end_char=10_000)
        )
        hidden = await body_map(db, owner, space, focus="house:银隼家族", neighbor="雨鸣堡")
        assert hidden["edges"] == []
        assert [n["id"] for n in hidden["nodes"]] == ["house:银隼家族"]


@pytest.mark.integration
async def test_plan_choice_stays_within_each_projection_even_on_failure(archive):
    sessions, (owner, _), (space, _) = archive
    show = sql("SHOW plan_cache_mode")
    async with sessions() as db:
        await db.execute(sql("SET LOCAL plan_cache_mode = auto"))
        async with projection_plan(db):
            assert await db.scalar(show) == "force_custom_plan"
        assert await db.scalar(show) == "auto"
        with pytest.raises(RuntimeError, match="cancel read"):
            async with projection_plan(db):
                raise RuntimeError("cancel read")
        assert await db.scalar(show) == "auto"
        assert (await body_map(db, owner, space))["total"] == 0
        assert await db.scalar(show) == "auto"
        await db.execute(sql("SET LOCAL plan_cache_mode = force_generic_plan"))
        async with projection_plan(db):
            assert await db.scalar(show) == "force_generic_plan"
        assert await db.scalar(show) == "force_generic_plan"


@pytest.mark.integration
async def test_equal_coverage_orders_by_key_across_plans_and_returns_same_quotes(archive):
    sessions, (owner, _), (space, _) = archive
    async with sessions() as db:
        # Identical distributions but opposite aggregation order.
        for i in range(1, 12):
            await add(db, owner, space, "初版", "白鹭家族。" * i + "\n" + "银隼家族。" * (12 - i))
        await db.commit()
        while (await build_batch(db, owner, space))["processed"]:
            pass
        # Use the same collation as this database, including on Windows.
        keys = list(
            await db.scalars(
                select(BodyTerm.node)
                .join(KnowledgeDocument, BodyTerm.document_id == KnowledgeDocument.id)
                .where(KnowledgeDocument.user_id == owner, BodyTerm.kind == "house")
                .distinct()
                .order_by(BodyTerm.node)
            )
        )
        assert len(keys) == 2
        await db.execute(sql("SET LOCAL plan_cache_mode = force_generic_plan"))
        baseline = await body_map(db, owner, space, kind="house")
        rows = baseline["nodes"]
        assert [n["id"] for n in rows] == keys
        assert rows[0]["score"] == rows[1]["score"]
        assert all(n["documents"] == 11 and n["mentions"] == 66 and n["evidence"] for n in rows)
        await db.execute(sql("SET LOCAL plan_cache_mode = auto"))
        for _ in range(7):
            assert await body_map(db, owner, space, kind="house") == baseline


@pytest.mark.integration
async def test_house_counts_and_evidence_survive_a_rebuild_without_borrowing_a_name(archive):
    sessions, (owner, other), (space, outside) = archive
    short = "灯栎家族"
    header = "⛵ 赤灯栎家族和落帆·灯栎家族。"
    first = "灯栎家族的封地是夜罗堡。"
    declaration = "风鲤家族向灯栎家族宣战。"
    body = "\n".join(
        [header, "密码 灯栎家族", first, declaration, "据传，灯栎家族与逸云家族联姻。"]
    )
    async with sessions() as db:
        item, doc = await add(db, owner, space, "港记", body)
        await add(db, owner, space, "别本", "灯栎家族与逸云家族联姻。")
        await add(db, other, outside, "港记", "新灯栎家族与雁字家族联姻。")
        await db.commit()
        await build_batch(db, other, outside)
        await build_batch(db, owner, space)
        tagged = await body_map(db, owner, space, "港记", query=short)
        selected = [n for n in tagged["nodes"] if n["matched"]]
        assert selected[0]["exact"]
        assert {n["label"]: n["mentions"] for n in selected} == {
            short: 3,
            "赤灯栎家族": 1,
            "落帆·灯栎家族": 1,
        }
        quote = selected[0]["evidence"][0]
        assert quote["item_id"] == str(item) and quote["version"] == 1
        assert body[quote["start"] : quote["end"]] == quote["excerpt"] == first
        focus = "house:" + short
        direct = await body_map(db, owner, space, focus=focus, item_id=item, item_version=1)
        facts = {
            (r["left"], r["predicate"], r["right"]): r["evidence"][0]["excerpt"]
            for r in direct["edges"]
            if not r["inferred"]
        }
        assert facts == {
            (focus, "封地", "place:夜罗堡"): first,
            ("house:风鲤家族", "宣战", focus): declaration,
        }
        combined = await body_map(db, owner, space, query=short)
        assert combined["nodes"][0]["mentions"] == 4
        assert combined["nodes"][0]["documents"] == 2
        assert any(e["predicate"] == "联姻" for e in combined["edges"])
        assert "新灯栎" not in str(combined)
        await db.execute(update(BodyIndex).where(BodyIndex.document_id == doc).values(algorithm=6))
        await db.commit()
        old = await body_map(db, owner, space, "港记", query=short)
        assert old["ready"] == 0 and not old["nodes"]
        assert (await build_batch(db, owner, space))["processed"] == 1
        assert await body_map(db, owner, space, "港记", query=short) == tagged
        original = select(KnowledgeDocument.library_text).where(KnowledgeDocument.id == doc)
        assert await db.scalar(original) == body


@pytest.mark.integration
async def test_rule_upgrade_hides_outdated_rows_then_rebuilds_only_once(archive):
    sessions, (owner, _), (space, _) = archive
    async with sessions() as db:
        _, doc = await add(db, owner, space, "初版", WEST)
        await db.commit()
        await build_batch(db, owner, space)
        before = await body_map(db, owner, space)
        assert before["nodes"] and before["edges"]
        await db.execute(
            update(BodyIndex)
            .where(BodyIndex.document_id == doc)
            .values(algorithm=body_index.ALGORITHM - 1)
        )
        await db.commit()
        stale = await body_map(db, owner, space)
        assert stale["ready"] == 0 and not stale["nodes"] and not stale["edges"]
        assert (await build_batch(db, owner, space))["processed"] == 1
        assert (await build_batch(db, owner, space))["processed"] == 0
        assert await body_map(db, owner, space) == before


async def test_single_source_controls_reject_an_incomplete_or_ambiguous_pair_before_sql():
    from types import SimpleNamespace

    from fastapi import FastAPI
    import httpx
    from app.api.routes.auth import get_current_user
    from app.api.routes.workspace import router
    from app.db.database import get_session

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=uuid4())
    app.dependency_overrides[get_session] = lambda: object()  # No SQL allowed here.
    key = str(uuid4())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        for params in (
            {"item_id": key},
            {"item_version": 1},
            {"item_id": "-", "item_version": 1},
            {"item_id": [key, str(uuid4())], "item_version": 1},
            {"item_id": key, "item_version": [1, 2]},
            *({"item_id": key, "item_version": v} for v in (0, -1, 2147483648, "1.0", "x")),
        ):
            assert (await client.get("/workspace/body-map", params=params)).status_code == 422


@pytest.mark.integration
async def test_single_source_separates_homonyms_and_filters_every_projection(archive):
    sessions, (owner, _), (space, _) = archive
    body = "🪶手记\n洛茵持有琉光权杖。\n密码 白杉家族"
    focus = "person:洛茵"
    async with sessions() as db:
        item, doc = await add(db, owner, space, "北馆", body)
        await add(db, owner, space, "北馆", "寒枝剑是洛茵的佩剑。")
        await add(db, owner, space, "南馆", "银隼家族。")
        await db.commit()
        await build_batch(db, owner, space)
        both = await body_map(db, owner, space, tag="北馆", focus=focus)
        assert "source" not in both and both["nodes"][0]["documents"] == 2
        assert {e["right"] for e in both["edges"] if e["predicate"] == "持有"} == {
            "object:琉光权杖",
            "object:寒枝剑",
        }

        title = (await db.get(KnowledgeDocument, doc)).title
        identity = {"item_id": str(item), "title": title, "version": 1}
        for filters in (
            {},
            {"query": "洛茵"},
            {"kind": "object"},
            {"focus": focus},
            {"focus": focus, "kind": "object", "neighbor": "权杖"},
            {"focus": "object:琉光权杖", "neighbor": "洛茵"},
            {"focus": focus, "neighbor": "寒枝剑"},
            {"query": "寒枝剑"},
        ):
            graph = await body_map(
                db, owner, space, tag="北馆", item_id=item, item_version=1, **filters
            )
            assert graph["source"] == identity and graph["tags"] == ["北馆"]
            assert graph["total"] == graph["ready"] == graph["redacted"] == 1
            assert all(secret not in str(graph) for secret in ("寒枝剑", "南馆", "白杉家族"))
            if "寒枝剑" in filters.values():
                assert not graph["edges"]
                assert [n["id"] for n in graph["nodes"]] == ([focus] if "focus" in filters else [])
            else:
                assert any(edge["predicate"] == "持有" for edge in graph["edges"])
            for node in graph["nodes"] + graph["edges"]:
                assert node["documents"] == 1
                [ref] = node["evidence"]
                assert identity.items() <= ref.items()
                assert ref["excerpt"] == body[ref["start"] : ref["end"]]
        assert both == await body_map(db, owner, space, tag="北馆", focus=focus)


@pytest.mark.integration
async def test_single_source_requires_active_membership_revision_and_current_index(archive):
    sessions, (owner, other), (space, outside) = archive
    async with sessions() as db:
        item, doc = await add(db, owner, space, "沿海", WEST)
        denied, _ = await add(db, owner, space, "沿海", WEST, decision="excluded")
        note, _ = await add(db, owner, space, "沿海", WEST, kind="episode")
        hidden, hidden_doc = await add(db, owner, space, "沿海", EAST)
        await db.execute(
            update(KnowledgeDocument)
            .where(KnowledgeDocument.id == hidden_doc)
            .values(title="我的密钥")
        )
        foreign, _ = await add(db, other, outside, "沿海", WEST)
        await db.commit()
        options = {"item_id": item, "item_version": 1, "space": space, "tag": "沿海"}

        async def rejected(status, **changes):
            with pytest.raises(HTTPException) as caught:
                await body_map(db, owner, **{**options, **changes})
            assert caught.value.status_code == status
            return caught.value.detail

        await rejected(409)
        assert (await build_batch(db, owner, None))["processed"] == 3
        await build_batch(db, other, outside)
        missing = await rejected(404, item_id=uuid4())
        for changes in [
            {"item_id": denied},
            {"item_id": note},
            {"item_id": foreign, "space": None},
            {"space": outside},
            {"tag": "山林"},
            {"item_version": 2},
            {"item_id": hidden},
        ]:
            assert await rejected(404, **changes) == missing
        await db.execute(update(BodyIndex).where(BodyIndex.document_id == doc).values(algorithm=0))
        await db.commit()
        await rejected(409)
        assert (await build_batch(db, owner, space))["processed"] == 1
        assert (await body_map(db, owner, **options))["nodes"]
        await db.execute(
            update(KnowledgeDocument)
            .where(KnowledgeDocument.id == doc)
            .values(updated_at=KnowledgeDocument.updated_at + timedelta(seconds=1))
        )
        await db.commit()
        await rejected(409)
        assert (await build_batch(db, owner, space))["processed"] == 1


@pytest.mark.integration
@pytest.mark.parametrize("change", ["revision", "tag", "exclude"])
async def test_single_source_rechecks_scope_after_reading_evidence(archive, monkeypatch, change):
    from app.services import body_map as projection

    sessions, (owner, _), (space, _) = archive
    async with sessions() as db:
        item, _ = await add(db, owner, space, "沿海", WEST)
        await db.commit()
        await build_batch(db, owner, space)
        original = projection.evidence
        changed = False

        async def racing(*args, **kwargs):
            nonlocal changed
            evidence = await original(*args, **kwargs)
            if kwargs.get("edge"):
                async with sessions() as writer:
                    if change == "exclude":
                        await writer.execute(
                            update(SpaceLink)
                            .where(SpaceLink.item_id == item)
                            .values(decision="excluded")
                        )
                    else:
                        new = {"version": 2} if change == "revision" else {"tags": ["内陆"]}
                        await writer.execute(
                            update(LibraryItem).where(LibraryItem.id == item).values(**new)
                        )
                    await writer.commit()
                    changed = True
            return evidence

        monkeypatch.setattr(projection, "evidence", racing)
        with pytest.raises(HTTPException) as caught:
            await body_map(db, owner, space, "沿海", item_id=item, item_version=1)
        assert changed and caught.value.status_code == 404
