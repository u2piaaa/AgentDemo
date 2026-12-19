"""An explicit comparison can only quote the selected, still-readable revisions."""

from dataclasses import replace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import update

from app.models import KnowledgeDocument, SpaceLink
from app.services import local_encoder
from app.services.rag import RagService
from app.services.workspace_changes import area_for

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    async def no_embeddings(texts):
        return []

    monkeypatch.setattr(local_encoder, "encode", no_embeddings)


async def add(client, text, **extra):
    response = await client.post("items", json={"title": "编目手记", "content": text, **extra})
    assert response.status_code == 201, response.text
    return response.json()


def card(doc):
    return {"id": doc["id"], "version": doc["version"]}


async def test_source_order_history_and_private_metadata(ws):
    c = ws.client
    a = await add(c, "🪶旧卷\r\n手抄本", source_url="https://catalogue.invalid/private/17")
    b = await add(c, "新卷")
    edit = await c.post(
        f"items/{a['id']}/versions", json={"expected_version": 1, "content": "🪶第二版"}
    )
    assert edit.status_code == 200
    a = edit.json()
    # Same title, intentionally opposite to UUID order in MemoryScope.
    selected = sorted([a, b], key=lambda doc: doc["id"], reverse=True)
    payload = {"items": [card(doc) for doc in selected], "unfiled": True}
    preview = await c.post("comparison/preview", json=payload)
    assert preview.status_code == 200 and preview.headers["cache-control"] == "no-store"
    assert preview.json() == [
        {"slot": i, "title": doc["title"], "version": doc["version"]}
        for i, doc in enumerate(selected, 1)
    ]
    for edition in ("first", "current"):
        response = await c.post("comparison/passages", json={**payload, "edition": edition})
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        for i, (doc, result) in enumerate(zip(selected, response.json(), strict=True), 1):
            version = 1 if edition == "first" else doc["version"]
            original = (await c.get(f"items/{doc['id']}?version={version}")).json()["content"]
            assert result == {
                "slot": i,
                "title": doc["title"],
                "version": version,
                "passages": [
                    {
                        "role": "primary",
                        "passage": 1,
                        "content": original,
                        "opening": True,
                        "start": 0,
                        "end": len(original),
                    }
                ],
            }
    for action in ("preview", "passages"):
        assert area_for("/api/workspace/comparison/" + action) is None


async def test_validate_scope_and_current_revision_before_any_retrieval(ws, monkeypatch):
    c = ws.client
    space = (await c.post("spaces", json={"name": "手稿室"})).json()["id"]
    doc = await add(c, "仅供核对", space_ids=[space])
    other = await add(c, "不在手稿室")
    episode = await add(c, "工作摘要", kind="episode")
    payload = {"items": [card(doc)], "space_id": space}

    async def unexpected(*args):
        pytest.fail("Rejected selections must not start retrieval")

    monkeypatch.setattr(RagService, "comparison_passages", unexpected)
    for action in ("comparison/preview", "comparison/passages"):
        for change in (
            {"items": []},
            {"items": [card(doc)] * 2},
            {"items": [card(doc)] + [{"id": str(uuid4()), "version": 1} for _ in range(8)]},
            {"items": [{"id": doc["id"], "version": False}]},
            {"items": [{"id": doc["id"], "version": 0}]},
            {"unfiled": True},
            {"source_uri": "https://catalogue.invalid/private"},
            {"query": "甲" * 513},
        ):
            response = await c.post(action, json={**payload, **change})
            assert response.status_code == 422
            for private in (doc["id"], "catalogue.invalid", "甲" * 32):
                assert private not in response.text
        for body, status in [
            ({"items": [card(doc), card(other)], "space_id": space}, 409),
            ({"items": [card(doc)], "unfiled": True}, 409),
            ({"items": [card(episode)]}, 404),
            ({"items": [{**card(doc), "version": 2}]}, 409),
        ]:
            response = await c.post(action, json=body)
            assert response.status_code == status and "仅供核对" not in response.text
            assert response.headers["cache-control"] == "no-store"
        ws.uid = ws.other
        mine = await add(c, "另一份资料")
        for foreign in (
            {"items": [card(mine), card(doc)]},
            {"items": [card(mine)], "space_id": space},
        ):
            assert (await c.post(action, json=foreign)).status_code == 404
        ws.uid = ws.owner

    assert (await c.post("comparison/preview", json=payload)).status_code == 200
    detach = {"space_id": space, "item_ids": [doc["id"]], "action": "exclude"}
    assert (await c.post("membership", json=detach)).status_code == 204
    assert (await c.post("comparison/preview", json=payload)).status_code == 409
    unfiled = {"items": [card(doc)], "unfiled": True}
    assert (await c.post("comparison/preview", json=unfiled)).status_code == 200


async def test_clipped_identifiers_and_supplementary_context_are_locatable(ws):
    c = ws.client
    text = "🪶" * 779 + "XTK-7819" + "乙" * 200 + "TK-7810" + "丙" * 800
    doc = await add(c, text)
    payload = {"items": [card(doc)], "query": "比较 TK-7810 和 TK-7819"}
    response = await c.post("comparison/passages", json=payload)
    assert response.status_code == 200, response.text
    [source] = response.json()
    parts = source["passages"]
    assert [(part["role"], part["passage"]) for part in parts] == [
        ("primary", 2),
        ("context", 1),
        ("context", 3),
    ]
    assert "TK-7810" in parts[0]["content"] and "TK-7819" not in parts[0]["content"]
    for part in parts:
        assert not part["opening"]
        assert part["content"] == text[part["start"] : part["end"]]


@pytest.mark.parametrize("change", ["version", "space", "unfiled", "original", "title", "deleted"])
async def test_edits_during_retrieval_invalidate_the_entire_comparison(ws, monkeypatch, change):
    c = ws.client
    space = (await c.post("spaces", json={"name": "流转区"})).json()["id"]
    unfiled = change == "unfiled"
    doc = await add(c, "馆藏手记", space_ids=[] if unfiled else [space])
    payload = {
        "items": [card(doc)],
        "edition": "first",
        "space_id": None if unfiled else space,
        "unfiled": unfiled,
    }
    retrieve = RagService.comparison_passages

    async def racing(self, query):
        found = await retrieve(self, query)
        if change == "version":
            edit = await c.post(
                f"items/{doc['id']}/versions",
                json={"expected_version": 1, "content": "另一修订"},
            )
            assert edit.status_code == 200
        elif change == "deleted":
            assert (await c.delete(f"items/{doc['id']}")).status_code == 204
        elif unfiled:
            link = {"space_id": space, "item_ids": [doc["id"]], "action": "link"}
            assert (await c.post("membership", json=link)).status_code == 204
        else:
            async with ws.sessions() as other:
                if change == "title":
                    # A metadata correction must not leave a valid passage with a stale label.
                    await other.execute(
                        update(KnowledgeDocument)
                        .where(KnowledgeDocument.id == UUID(doc["document_id"]))
                        .values(title="修订后的标题")
                    )
                elif change == "original":
                    # The index still contains the old words at a valid position.
                    await other.execute(
                        update(KnowledgeDocument)
                        .where(KnowledgeDocument.id == UUID(doc["document_id"]))
                        .values(library_text="不同文字")
                    )
                else:
                    await other.execute(
                        update(SpaceLink)
                        .where(SpaceLink.item_id == UUID(doc["id"]))
                        .values(decision="excluded")
                    )
                await other.commit()
        return found

    monkeypatch.setattr(RagService, "comparison_passages", racing)
    response = await c.post("comparison/passages", json=payload)
    assert response.status_code == 409 and "馆藏手记" not in response.text


async def test_inconsistent_citations_reject_the_whole_response(ws, monkeypatch):
    c = ws.client
    a = await add(c, "甲" * 1500)
    b = await add(c, "乙" * 1500)
    payload = {"items": [card(a), card(b)]}
    retrieve = RagService.comparison_passages

    async def mixed(self, query):
        groups = await retrieve(self, query)
        parts = groups[a["id"]]
        role, hit = parts[1]
        if query == "missing":
            groups.pop(b["id"])
        elif query == "empty":
            parts.clear()
        elif query == "excess":
            parts.extend([parts[1], parts[1]])
        elif query == "gap":
            parts[1] = role, replace(hit, chunk_index=parts[0][1].chunk_index + 2)
        elif query == "foreign":
            parts[1] = groups[b["id"]][1]
        elif query == "repeat":
            parts.append(parts[1])
        elif query == "position":
            # Same characters at many possible offsets. Only the indexed one is valid.
            parts[1] = (
                role,
                replace(
                    hit,
                    evidence={
                        **hit.evidence,
                        "start_char": 1,
                        "end_char": 1 + len(hit.content),
                    },
                ),
            )
        elif query == "version":
            parts[1] = role, replace(hit, evidence={**hit.evidence, "version": 3})
        elif query == "document":
            parts[1] = role, replace(hit, document_id=b["document_id"])
        else:
            parts[1] = role, replace(hit, content="伪" * len(hit.content))
        return groups

    monkeypatch.setattr(RagService, "comparison_passages", mixed)
    for case in (
        "missing",
        "empty",
        "excess",
        "foreign",
        "repeat",
        "position",
        "version",
        "document",
        "content",
        "gap",
    ):
        response = await c.post("comparison/passages", json={**payload, "query": case})
        assert response.status_code == 409, case
        assert "编目手记" not in response.text and b["id"] not in response.text
