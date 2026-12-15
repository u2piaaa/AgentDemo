from uuid import UUID

import pytest
from sqlalchemy import func, select
from fastapi import HTTPException

from app.core.config import get_settings
from app.models import KnowledgeChunk, KnowledgeDocument
from app.services.attachments import reassemble
from app.services.rag import RagService
from app.services.workspace_turn import resolve_turn, validate_pending_workspace
from app.workspace_schemas import WorkspaceOptions


@pytest.mark.parametrize(
    "text",
    [
        "第一句。🌊风从海面来。\r\n" * 700,
        "x" * 5100,
        ("# Title\n\n    let value = 5\n\n" * 121) + "end",
        "  开头\n" + "   测试短句。" * 280 + "  ",
    ],
    ids=["unicode-crlf", "no-break", "markdown", "repeating"],
)
def test_reassemble_uses_character_offsets_without_duplicating_overlap(text):
    pieces = RagService(None)._split_spans(text)
    chunks = [
        (i, piece, {"start_char": start, "end_char": end})
        for i, (piece, start, end) in enumerate(pieces)
    ]
    assert reassemble(chunks) == (text.replace("\r\n", "\n").strip(), True)


def test_reassemble_marks_old_or_inconsistent_chunks():
    for meta in [None, {}, {"start_char": 2, "end_char": 5}]:
        chunks = [(0, "abc", {"start_char": 0, "end_char": 3}), (1, "xyz", meta)]
        assert reassemble(chunks) == ("abc\n\nxyz", False)


@pytest.mark.integration
async def test_attachment_preview_delete_and_stale_approval_are_conversation_scoped(ws):
    c = ws.client
    chat = "http://fixture/api/conversations"
    opts = {"scope": {"mode": "conversation"}, "model_ids": ["local"]}
    cid = (await c.post(chat, json={"title": "附件", "workspace": opts})).json()["id"]
    other = (await c.post(chat, json={"title": "其他"})).json()["id"]
    url = "http://fixture/api/knowledge/documents/upload"
    text = "林下漫步 🌲\n" * 210 + "档案口令 Rain-902"
    doc = (
        await c.post(
            url,
            files={"file": ("forest.txt", text.encode())},
            data={"conversation_id": cid, "embed": "false"},
        )
    ).json()
    path = "attachments/" + doc["id"] + "?conversation_id="
    assert (await c.get(path + cid)).json() == {
        "title": "forest.txt",
        "content": text,
        "contiguous": True,
    }
    assert (await c.delete(path + other)).status_code == 404
    ws.uid = ws.other
    assert (await c.get(path + cid)).status_code == 404
    assert (await c.delete(path + cid)).status_code == 404
    ws.uid = ws.owner
    copy = (await c.post("items", json={"title": "留存", "content": text})).json()
    library_path = "attachments/" + copy["document_id"] + "?conversation_id=" + cid
    assert (await c.get(library_path)).status_code == 404
    assert (await c.delete(library_path)).status_code == 404

    async with ws.sessions() as db:
        scope = WorkspaceOptions.model_validate(opts)
        turn = await resolve_turn(db, ws.owner, get_settings(), scope)
        hits = await RagService(db, ws.owner, scope=scope.scope, offline=True).search(
            "档案口令", UUID(cid)
        )
        assert hits and hits[0].evidence["attachment"]
        metadata = {"workspace": turn.snapshot, "citations": [hits[0].model_dump()]}
        await validate_pending_workspace(db, ws.owner, get_settings(), metadata, UUID(cid))
    assert (await c.delete(path + cid)).status_code == 204
    assert (await c.get(path + cid)).status_code == 404
    assert (await c.get("items/" + copy["id"])).json()["content"] == text
    async with ws.sessions() as db:
        assert await db.get(KnowledgeDocument, UUID(doc["id"])) is None
        assert (
            await db.scalar(
                select(func.count())
                .select_from(KnowledgeChunk)
                .where(KnowledgeChunk.document_id == UUID(doc["id"]))
            )
            == 0
        )
        with pytest.raises(HTTPException) as exc:
            await validate_pending_workspace(db, ws.owner, get_settings(), metadata, UUID(cid))
        assert exc.value.status_code == 409
