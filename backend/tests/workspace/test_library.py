from io import BytesIO
from uuid import UUID, uuid4
from zipfile import ZipFile

from fastapi import HTTPException
import pytest
from sqlalchemy import select

from app.models import Conversation, KnowledgeChunk, KnowledgeDocument, Message
from app.services.file_import import extract_document, zip_member
from app.services.rag import RagService
from app.workspace_schemas import MemoryScope

pytestmark = pytest.mark.integration


async def test_library_lifecycle_and_explicit_veto(ws):
    c = ws.client
    data = {"name": "山雀", "keywords": ["山雀"]}
    a = (await c.post("spaces", json=data)).json()["id"]
    b = (await c.post("spaces", json={"name": "水系"})).json()["id"]
    assert (await c.post("spaces", json=data)).status_code == 409
    text = "山雀试点日期 2031-07-01。\r\n预算未定。"
    result = await c.post(
        "upload", files={"file": ("一期.txt", text.encode())}, data={"space_ids": b}
    )
    assert result.status_code == 201, result.text
    item = result.json()
    assert set(item["space_ids"]) == {a, b} and item["automatic_ids"] == [a]
    path = "items/" + item["id"]
    assert (await c.post("upload", files={"file": ("一期.txt", text.encode())})).json()[
        "id"
    ] == item["id"]
    assert (await c.get("items", params={"q": "2031-07-01"})).json()["total"] == 1
    assert (await c.get("items", params={"unfiled": True})).json()["total"] == 0
    assert (await c.get("items", params={"space_id": a, "kind": "episode"})).json()["total"] == 0
    assert (await c.get("spaces")).json()[0]["documents"] == 1
    result = await c.put(path, json={"title": "排期", "tags": ["任务"], "space_ids": [b]})
    assert result.json()["excluded_ids"] == [a]
    assert (await c.put(f"spaces/{a}", json=data)).json()["documents"] == 0
    assert (await c.get(path)).json()["item"]["space_ids"] == [b]
    bulk = {"item_ids": [item["id"]], "space_id": a}
    for mode, count in [("reset", 1), ("exclude", 0), ("link", 1)]:
        assert (await c.post("membership", json={**bulk, "action": mode})).status_code == 204
        assert (await c.get("spaces")).json()[0]["documents"] == count
    change = {"expected_version": 1, "content": "山雀试点日期 2031-07-08。"}
    assert (await c.post(path + "/versions", json=change)).json()["version"] == 2
    assert (await c.post(path + "/versions", json=change)).status_code == 409
    assert (await c.get(path + "?version=1")).json()["content"] == text.replace("\r\n", "\n")
    assert (await c.get(path + "?version=3")).status_code == 404
    assert (await c.get(path)).json()["content"] == change["content"]
    async with ws.sessions() as db:
        for edition, expected in (("first", "07-01"), ("current", "07-08")):
            scope = MemoryScope(mode="spaces", space_ids=[a, b], edition=edition)
            hits = await RagService(db, ws.owner, scope=scope, offline=True).search("山雀试点日期")
            assert len(hits) == 1 and expected in hits[0].content
            assert hits[0].evidence["item_id"] == item["id"]
        assert not await RagService(db, ws.owner, offline=True).search("山雀试点日期")
    assert (await c.delete(f"spaces/{a}")).status_code == 204
    assert (await c.get(path)).json()["item"]["space_ids"] == [b]
    assert (await c.delete(path)).status_code == 204
    assert (await c.get(path)).status_code == 404
    async with ws.sessions() as db:
        assert not await db.scalar(
            select(KnowledgeChunk).where(KnowledgeChunk.document_id == UUID(item["document_id"]))
        )


async def test_ownership_and_atomicity(ws):
    c = ws.client
    data = {"name": "Signal"}
    space = (await c.post("spaces", json=data)).json()["id"]
    doc = {"title": "Plan", "content": "radio 42"}
    path = "items/" + (await c.post("items", json=doc)).json()["id"]
    preset = {
        "kind": "persona",
        "name": "Editor",
        "instructions": "short",
        "traits": [{"label": "Technical", "enabled": False}],
    }
    profile = "presets/" + (await c.post("presets", json=preset)).json()["id"]
    assert (await c.put(profile, json={**preset, "name": "New"})).json()["name"] == "New"
    ws.uid = ws.other
    assert (await c.get("items")).json()["total"] == 0
    assert (await c.get("presets")).json() == []
    assert (await c.get("spaces")).json() == []
    for private in [path, "spaces/" + space, profile]:
        assert (await c.delete(private)).status_code == 404
    assert (await c.get(path)).status_code == 404
    assert (await c.post("items", json={**doc, "space_ids": [space]})).status_code == 404
    assert (await c.post("items", json={**doc, "source_url": "file:///tmp"})).status_code == 422
    assert (await c.get("items")).json()["total"] == 0
    ws.uid = ws.owner
    assert (await c.delete(profile)).status_code == 204
    assert (await c.get(path)).status_code == 200


async def test_vector_and_fallback_are_scoped_before_limit(ws):
    c = ws.client
    a = (await c.post("spaces", json={"name": "A"})).json()["id"]
    b = (await c.post("spaces", json={"name": "B"})).json()["id"]
    vector = [1.0] + [0.0] * 1535
    for sid, content in [(a, "only alice"), (b, "only bob")]:
        doc = (
            await c.post("items", json={"title": "Plan", "content": content, "space_ids": [sid]})
        ).json()
        async with ws.sessions() as db:
            chunk = await db.scalar(
                select(KnowledgeChunk).where(KnowledgeChunk.document_id == UUID(doc["document_id"]))
            )
            chunk.embedding = vector
            await db.commit()

    async def embed(texts):
        return [vector]

    async with ws.sessions() as db:
        for mode, ids, expected in [("spaces", [a], ["only alice"]), ("none", [], [])]:
            rag = RagService(db, ws.owner, scope=MemoryScope(mode=mode, space_ids=ids))
            rag.model_gateway.embed_texts = embed
            assert [h.content for h in await rag.search("bob", uuid4())] == expected
            assert [
                h.content for h in await rag._conversation_document_context(uuid4(), 1)
            ] == expected
        other = RagService(db, ws.other, scope=MemoryScope(mode="spaces", space_ids=[a]))
        other.model_gateway.embed_texts = embed
        assert not await other.search("alice")


async def test_message_to_episode_and_cascade(ws):
    async with ws.sessions() as db:
        conversation = Conversation(user_id=ws.owner)
        db.add(conversation)
        await db.flush()
        msg = Message(conversation_id=conversation.id, role="assistant", content="Only one.")
        db.add(msg)
        await db.commit()
    data = {"message_id": str(msg.id), "title": "Remember"}
    c = ws.client
    ws.uid = ws.other
    assert (await c.post("bookmarks", json=data)).status_code == 404
    ws.uid = ws.owner
    item = (await c.post("bookmarks", json=data)).json()
    assert item["kind"] == "episode" and item["conversation_id"] == str(conversation.id)
    assert (await c.post("bookmarks", json=data)).status_code == 409
    async with ws.sessions() as db:
        await db.delete(await db.get(Message, msg.id))
        await db.commit()
        assert not await db.get(KnowledgeDocument, UUID(item["document_id"]))


def test_import_formats_and_invalid_input():
    data = BytesIO()
    with ZipFile(data, "w") as bundle:
        bundle.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:p><w:r><w:t>秋天</w:t></w:r></w:p></w:document>",
        )
        bundle.writestr("../other", "ignored")
    assert extract_document("notes.docx", data.getvalue()) == ("秋天", "docx")
    with pytest.raises(HTTPException):
        zip_member(data.getvalue(), "word/document.xml", 10)
    for name in ("bad.txt", "bad.docx", "bad.pdf", "bad.exe"):
        with pytest.raises(HTTPException):
            extract_document(name, b"\x00\xff")


async def test_local_attachment_keeps_text_off_the_embedding_service(ws, monkeypatch):
    from app.services.rag import ModelGateway

    requests = []

    async def spy(self, texts):
        requests.extend(texts)
        return []

    monkeypatch.setattr(ModelGateway, "embed_texts", spy)
    c = ws.client
    chat = (await c.post("http://fixture/api/conversations", json={"title": "附件"})).json()
    url = "http://fixture/api/knowledge/documents/upload"
    data = {"conversation_id": chat["id"], "embed": "false"}
    file = {"file": ("clip.txt", b"private text", "text/plain")}
    uploaded = await c.post(url, files=file, data=data)
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["retrieval_mode"] == "keyword"
    assert not requests
    endpoint = "http://fixture/api/knowledge/documents/" + uploaded.json()["id"] + "/reindex"
    assert (await c.post(endpoint, params={"embed": False})).status_code == 200
    assert not requests
    assert (
        await c.post(url, files={"file": ("bad.pdf", b"invalid")}, data=data)
    ).status_code == 422
    assert (await c.post(url, files=file, data={**data, "embed": "true"})).status_code == 200
    assert any("private text" in text for text in requests)
    ws.uid = ws.other
    assert (await c.post(url, files=file, data=data)).status_code == 404


async def test_identical_pages_keep_distinct_provenance_and_reimport_is_idempotent(ws):
    doc = {"title": "same", "content": "same", "source_url": "https://example.org/first"}
    first = (await ws.client.post("items", json=doc)).json()
    repeated = (await ws.client.post("items", json=doc)).json()
    assert repeated["id"] == first["id"]
    doc["source_url"] = "https://example.org/second"
    second = (await ws.client.post("items", json=doc)).json()
    assert second["id"] != first["id"]
    assert second["source_uri"] == doc["source_url"]
    doc["source_url"] = "https://user:pw@example.org/private"
    assert (await ws.client.post("items", json=doc)).status_code == 422


async def test_literal_search_keeps_the_matching_passage_in_the_bounded_preview(ws):
    c = ws.client
    start = "😺" * 400
    middle = "found %_Q1" + "!" * 800
    for name, text in (("alpha", start + middle), ("beta", "found abQ1")):
        await c.post("items", json={"title": name, "content": text})
    results = (await c.get("items", params={"q": " %_q1 "})).json()
    assert results["total"] == 1
    snippet = results["items"][0]["preview"]
    assert len(snippet) == 280 and "found %_Q1" in snippet
    title_hit = (await c.get("items", params={"q": "alpha"})).json()
    assert title_hit["items"][0]["preview"] == start[:280]


async def test_context_handoff_is_local_explicit_versioned_and_contains_no_paths(ws, monkeypatch):
    from app.services.model_gateway import ModelGateway

    c = ws.client

    async def offline(*args, **kwargs):
        pytest.fail("Context preview cannot use a remote service")

    monkeypatch.setattr(ModelGateway, "embed_texts", offline)
    monkeypatch.setattr(ModelGateway, "stream_reply", offline)
    a = (
        await c.post(
            "upload",
            files={"file": ("notes.txt", b"opening")},
            data={"relative_path": "private/notes.txt"},
        )
    ).json()["id"]
    b = (await c.post("items", json={"title": "Second", "content": "second body"})).json()["id"]
    text = "sample " * 250 + "hummingbird"
    await c.post(f"items/{a}/versions", json={"expected_version": 1, "content": text})
    options = {"item_ids": [b, a, a], "query": "hummingbird"}
    response = await c.post("passages", json=options)
    assert response.status_code == 200, response.text
    assert "private" not in response.text and a not in response.text
    first, second = response.json()
    assert first == {
        "title": "Second",
        "version": 1,
        "passage": 1,
        "content": "second body",
        "opening": True,
    }
    assert not second["opening"] and second["version"] == 2 and second["passage"] > 1
    assert "hummingbird" in second["content"]
    options.update(edition="first", query="")
    assert (await c.post("passages", json=options)).json()[1]["content"] == "opening"
    assert (await c.post("passages", json={"item_ids": []})).status_code == 422
    ws.uid = ws.other
    other = (await c.post("items", json={"title": "Other", "content": "x"})).json()["id"]
    assert (await c.post("passages", json={"item_ids": [other, a]})).status_code == 404
