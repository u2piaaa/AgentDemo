"""A cut through a code cannot establish evidence, even in an existing index."""

import pytest

from app.schemas import KnowledgeDocumentCreate
from app.services import local_encoder
from app.services.rag import RagService
from app.workspace_schemas import MemoryScope


pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def lexical_only(monkeypatch):
    async def offline(texts):
        return []

    monkeypatch.setattr(local_encoder, "encode", offline)


@pytest.mark.parametrize(("position", "token"), [
    (893, "TK-78190"),
    (893, "TK-7819１"),
    (892, "TK-7819.１"),
    (893, "TK-7819_2"),
    (779, "XTK-7819"),
    (779, "１TK-7819"),
])
async def test_an_overlapping_paragraph_edge_cannot_invent_a_shorter_code(
    ws, position, token
):
    text = "甲" * position + token + "乙" * 200
    async with ws.sessions() as db:
        rag = RagService(db, ws.owner, scope=MemoryScope(), offline=True)
        await rag.index_text(KnowledgeDocumentCreate(title="工单", content=text))
        assert not await rag.search("TK-7819")
        if token in {"TK-78190", "TK-7819１", "XTK-7819"}:
            [hit] = await rag.search(token)
            assert token in hit.content


@pytest.mark.parametrize("position", [0, 780, 893, 1100])
async def test_recover_complete_code_from_either_overlap_and_document_edges(ws, position):
    text = "甲" * position + "TK-7819" + "乙" * (1100 - position)
    async with ws.sessions() as db:
        rag = RagService(db, ws.owner, scope=MemoryScope(), offline=True)
        await rag.index_text(KnowledgeDocumentCreate(title="工单", content=text))
        hits = await rag.search("TK-7819")
        assert hits and all("TK-7819" in h.content for h in hits)


@pytest.mark.parametrize("left", [True, False])
async def test_other_exact_hit_cannot_expose_a_partial_code_at_the_edge(ws, left):
    text = (
        "甲" * 779 + "XTK-7819" + "乙" * 200 + "TK-7810"
        if left else "TK-7810" + "甲" * 886 + "TK-78190" + "乙" * 200
    )
    async with ws.sessions() as db:
        rag = RagService(db, ws.owner, scope=MemoryScope(), offline=True)
        await rag.index_text(KnowledgeDocumentCreate(title="工单", content=text))
        [hit] = await rag.search("比较 TK-7810 和 TK-7819")
        assert "TK-7810" in hit.content and "TK-7819" not in hit.content
        assert hit.content == text[hit.evidence["start_char"]:hit.evidence["end_char"]]


async def test_partial_numbers_cannot_fill_the_shortlist_or_generate_an_extra_digit(ws):
    async with ws.sessions() as db:
        rag = RagService(db, ws.owner, scope=MemoryScope(), offline=True)
        for i in range(28):
            # The first chunk ends with TK-781 and the next contains TK-7819.
            text = "甲" * 894 + "TK-7819" + "乙" * 190
            await rag.index_text(KnowledgeDocumentCreate(title=str(i), content=text), commit=False)
        assert not await rag.search("TK-7810", limit=1)
        right = "正确编号TK-781"
        await rag.index_text(KnowledgeDocumentCreate(title="真实", content=right), commit=False)
        [hit] = await rag.search("TK-781", limit=1)
        assert hit.content == right
