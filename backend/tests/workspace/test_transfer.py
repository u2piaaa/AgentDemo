import json

import pytest
from fastapi import HTTPException

from app.models import Conversation, Message
from app.services import library, transfer

pytestmark = pytest.mark.integration


async def read(client, raw, stamp=None):
    return await client.post(
        "transfer/import" if stamp else "transfer/preview",
        files={"file": ("library.json", raw)},
        data={"stamp": stamp} if stamp else {},
    )


async def test_scoped_portable_archive_restores_without_external_ids_or_runtime_state(
    ws, monkeypatch
):
    c = ws.client
    a = (await c.post("spaces", json={"name": "Bay", "keywords": ["bay"]})).json()["id"]
    b = (await c.post("spaces", json={"name": "Snow"})).json()["id"]
    item = (
        await c.post(
            "upload",
            files={"file": ("road.txt", b"bay v1")},
            data={"relative_path": "docs/road.txt", "space_ids": b},
        )
    ).json()
    await c.post(
        "items/" + item["id"] + "/versions",
        json={
            "content": "bay v2",
            "expected_version": 1,
        },
    )
    await c.post("membership", json={"space_id": b, "item_ids": [item["id"]], "action": "exclude"})
    await c.post(
        "items",
        json={
            "title": "Site",
            "content": "Public",
            "source_url": "https://example.org/news?secret=abc#private",
        },
    )
    async with ws.sessions() as db:
        chat = Conversation(user_id=ws.owner, title="not-exported")
        db.add(chat)
        await db.flush()
        msg = Message(conversation_id=chat.id, role="user", content="Sail on Monday")
        db.add(msg)
        await db.commit()
    await c.post(
        "bookmarks",
        json={"title": "When", "message_id": str(msg.id), "tags": ["Today"], "space_ids": [a]},
    )
    traits = [{"label": "Short", "source_message_id": str(msg.id)}]
    await c.put(
        "preferences", json={"revision": 0, "traits": traits, "defaults": {"model_ids": ["local"]}}
    )
    await c.post(
        "presets",
        json={"name": "Writer", "kind": "persona", "instructions": "Clear", "traits": traits},
    )
    scoped = (await c.get(f"transfer/export?space_id={a}")).json()
    assert not scoped["presets"] and not scoped["traits"] and len(scoped["items"]) == 2
    assert "Snow" not in str(scoped) and "Public" not in str(scoped)
    download = await c.get("transfer/export?profiles=true")
    assert download.headers["cache-control"] == "no-store"
    assert all(
        s not in download.text
        for s in [
            "secret",
            "private",
            str(msg.id),
            str(chat.id),
            item["id"],
            "not-exported",
            "model_ids",
        ]
    )
    assert "https://example.org/news" in download.text
    raw = download.content
    own = (await read(c, raw)).json()
    assert len(own["skipped"]) == 3 and not own["traits"] and not own["presets"]
    ws.uid = ws.other
    assert (await c.get(f"transfer/export?space_id={a}")).status_code == 404
    assert (await read(c, raw, own["stamp"])).status_code == 409
    await c.post("spaces", json={"name": "Bay", "description": "unrelated"})
    await c.post("presets", json={"name": "Writer", "kind": "persona", "instructions": "other"})
    plan = (await read(c, raw)).json()
    assert plan["documents"] == 2 and plan["episodes"] == plan["detached"] == 1
    assert plan["versions"] == 4 and len(plan["renamed"]) == 2 and plan["traits"] == ["Short"]
    assert (await c.get("items")).json()["total"] == 0
    assert (await read(c, raw + b" ", plan["stamp"])).status_code == 409

    async def no_network(*args, **kwargs):
        pytest.fail("migration must not call the embedding provider")

    monkeypatch.setattr("app.services.rag.ModelGateway.embed_texts", no_network)
    assert (await read(c, raw, plan["stamp"])).json() == plan
    spaces = {s["name"]: s["id"] for s in (await c.get("spaces")).json()}
    assert len(spaces) == 3
    new_a = next(v for k, v in spaces.items() if k.startswith("Bay ·"))
    page = (await c.get("items", params={"space_id": new_a})).json()
    assert page["total"] == 2
    doc = next(i for i in page["items"] if i["kind"] == "document")
    assert doc["automatic_ids"] == [new_a] and doc["excluded_ids"] == [spaces["Snow"]]
    assert doc["source_uri"] == "upload:docs/road.txt" and doc["retrieval_mode"] == "keyword"
    path = "items/" + doc["id"]
    assert (await c.get(path)).json()["content"] == "bay v2"
    assert (await c.get(path + "?version=1")).json()["content"] == "bay v1"
    clip = next(i for i in page["items"] if i["kind"] == "episode")
    assert clip["tags"] == ["Today"] and not clip["message_id"] and not clip["source_uri"]
    prefs = (await c.get("preferences")).json()
    assert not prefs["traits"][0]["enabled"] and not prefs["defaults"]
    assert (await c.get("presets")).json()[1]["traits"][0]["source_message_id"] is None
    await c.post(path + "/versions", json={"expected_version": 2, "content": "locally edited"})
    again = (await read(c, raw)).json()
    assert not any(again[k] for k in ("presets", "spaces", "versions", "traits"))
    assert len(again["skipped"]) == 3
    assert (await read(c, raw, again["stamp"])).status_code == 200
    assert (await c.get(path)).json()["content"] == "locally edited"
    back = (await c.get("transfer/export")).content
    ws.uid = ws.owner
    assert len((await read(c, back)).json()["skipped"]) == 3


async def test_transfer_rejects_incoherent_untrusted_and_stale_files(ws, monkeypatch):
    c = ws.client
    await c.post(
        "upload", files={"file": ("ad.txt", b"summer")}, data={"relative_path": "docs/ad.txt"}
    )
    bundle = (await c.get("transfer/export")).json()
    ws.uid = ws.other
    item = bundle["items"][0]
    for patch in [
        {"location": "upload:../secrets"},
        {"location": "file:///private"},
        {"links": {"unknown": "manual"}},
        {"source_type": "dialogue"},
        {"user_id": str(ws.owner)},
        {"source_type": "javascript"},
    ]:
        bad = json.dumps({**bundle, "items": [{**item, **patch}]}).encode()
        result = await read(c, bad)
        assert result.status_code == 422
        assert "summer" not in result.text and "secrets" not in result.text
    assert (await read(c, b"{}")).status_code == 422
    raw = json.dumps(bundle).encode()
    plan = (await read(c, raw)).json()
    await c.post(
        "upload", files={"file": ("ad.txt", b"winter")}, data={"relative_path": "docs/ad.txt"}
    )
    assert (await read(c, raw, plan["stamp"])).status_code == 409
    assert "路径相同" in (await read(c, raw)).json()["skipped"][0]
    monkeypatch.setattr(transfer, "MAX_CHARS", 2)
    assert (await read(c, raw)).status_code == 413
    assert (await c.get("transfer/export")).status_code == 413


async def test_interrupted_transfer_rolls_back_every_change(ws, monkeypatch):
    c = ws.client
    await c.post("spaces", json={"name": "new"})
    await c.post("items", json={"title": "draft", "content": "source"})
    raw = (await c.get("transfer/export")).content
    ws.uid = ws.other
    plan = (await read(c, raw)).json()

    async def fail(*args):
        raise HTTPException(503, "offline")

    monkeypatch.setattr(library, "index_revision", fail)
    assert (await read(c, raw, plan["stamp"])).status_code == 503
    assert not (await c.get("spaces")).json()
    assert not (await c.get("items")).json()["total"]
