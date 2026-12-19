"""Database boundaries for extra passages from a selected version."""

from uuid import UUID

import pytest

from app.services import local_encoder, multilingual
from app.services.rag import RagService
from app.workspace_schemas import MemoryScope


@pytest.mark.integration
async def test_neighbors_stay_in_the_same_selected_revision_and_account(ws, monkeypatch):
    async def lexical_only(texts):
        return []

    monkeypatch.setattr(local_encoder, "encode", lexical_only)
    monkeypatch.setattr(multilingual, "available", lambda: False)
    client = ws.client
    code = "CD-4181"
    old = "甲" * 1000 + code + "乙" * 800 + "丙" * 350
    new = "丁" * 950 + code + "戊" * 890 + "己" * 450
    item = (await client.post("items", json={"title": "换乘", "content": old})).json()
    item_id = UUID(item["id"])
    changed = await client.post(
        f"items/{item_id}/versions", json={"content": new, "expected_version": 1}
    )
    assert changed.is_success
    other = await client.post("items", json={"title": "换乘", "content": "无关记录" + code})
    assert other.is_success
    async with ws.sessions() as db:
        for edition, version, text in (("first", 1, old), ("current", 2, new)):
            scope = MemoryScope(mode="items", item_ids=[item_id], edition=edition)
            service = RagService(db, ws.owner, scope=scope, offline=True)
            [original] = await service.selected_passages(code)
            groups = await service.comparison_passages(code)
            assert set(groups) == {str(item_id)}
            rows = groups[str(item_id)]
            assert rows[0] == ("primary", original)
            assert [(r, c.chunk_index) for r, c in rows] == [
                ("primary", 1),
                ("context", 0),
                ("context", 2),
            ]
            for _, citation in rows:
                assert citation.document_id == original.document_id
                info = citation.evidence
                assert info["version"] == version and info["item_id"] == str(item_id)
                assert citation.content == text[info["start_char"] : info["end_char"]]
            denied = RagService(db, ws.other, scope=scope, offline=True)
            assert not await denied.comparison_passages(code)
