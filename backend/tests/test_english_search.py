"""Small fictitious records for the offline lexical path."""

import os
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.models import LibraryItem, MemorySpace, SpaceLink, User
from app.models.knowledge import KnowledgeChunk, KnowledgeDocument
from app.services.rag import RagService
from app.workspace_schemas import MemoryScope

QUESTION = "Who was Nivra Folren assisting as coordinator at Plynera?"
ANSWER = "At Plynera, Nivra helped the product lead with a survey."
BIO = "Nivra Folren was assisting in a separate team."
GUIDE = "A coordinator is someone who was assisting project leads."


def test_question_words_do_not_consume_the_keyword_budget():
    terms = RagService._keyword_terms(QUESTION)
    assert set(terms) == {"nivra", "folren", "assisting", "coordinator", "plynera"}
    words = " ".join("subject" + chr(97 + i // 26) + chr(97 + i % 26) for i in range(40))
    long_terms = RagService._keyword_terms(f"Where did Nivra discuss {words} at Plynera?")
    assert {"nivra", "plynera"} <= set(long_terms)
    assert len(long_terms) == 32


def test_technical_and_mixed_queries_keep_their_original_tokens():
    assert RagService._keyword_terms("WHO") == ["who"]
    assert RagService._keyword_terms("Who was using load_config in auth.py?") == [
        "who",
        "was",
        "using",
        "load_config",
        "auth.py",
    ]
    assert RagService._keyword_terms("Who was processing RX-5267?")[0] == "rx-5267"
    assert {"授权", "标识", "who", "was"} <= set(
        RagService._keyword_terms("授权标识 Who was there?")
    )


def fake_session(records):
    rows = []
    for title, text in records:
        doc = KnowledgeDocument(id=uuid4(), title=title, source_type="note")
        rows.append((KnowledgeChunk(chunk_index=0, content=text, document_id=doc.id), doc))
    db = AsyncMock(spec=AsyncSession)
    db.execute.return_value = Mock()
    db.execute.return_value.all.return_value = rows
    return db


async def test_separate_name_mentions_beat_a_job_description_or_one_full_name():
    db = fake_session(
        [
            ("Coordinator", GUIDE),
            ("Nivra Folren", BIO),
            ("Log", ANSWER),
            ("Code", "NivraMap and PlyneraTools are both file names."),
        ]
    )
    rag = RagService(
        db, uuid4(), scope=MemoryScope(mode="spaces", space_ids=[uuid4()]), offline=True
    )
    hits = await rag._search_by_keywords(QUESTION, None, 4)
    assert hits[0].content == ANSWER
    assert hits[0].score > hits[1].score
    assert all(hit.title != "Code" for hit in hits)
    db.execute.assert_awaited_once()
    statement = db.execute.await_args.args[0].compile(dialect=postgresql.dialect())
    assert "space_links" in str(statement) and "knowledge_documents.user_id" in str(statement)
    assert "LIMIT" in str(statement)
    assert "who" not in statement.params.values() and "was" not in statement.params.values()


async def test_complete_name_breaks_ties_between_two_passages_at_the_same_location():
    question = QUESTION.replace("Nivra Folren", "Nivra Bezren Folren")
    complete = ANSWER.replace("Nivra", "Nivra Bezren Folren")
    db = fake_session([("Log", ANSWER), ("Log", complete)])
    hits = await RagService(db, offline=True)._search_by_keywords(question, None, 2)
    assert [hit.content for hit in hits] == [complete, ANSWER]
    assert hits[0].score > hits[1].score


async def test_english_names_touching_han_characters_keep_their_word_boundaries():
    text = "在Plynera，Nivra参与了项目。"
    db = fake_session([("Log", text), ("Log", "记录NivraMap与PlyneraTools。")])
    hits = await RagService(db, offline=True)._search_by_keywords(QUESTION, None, 2)
    assert [hit.content for hit in hits] == [text]


@pytest.mark.integration
async def test_english_chapter_survives_sql_cutoff_and_isolation():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    engine = create_async_engine(url)
    try:
        # No commit. The session rolls back all synthetic records when closed.
        async with AsyncSession(engine) as db:
            owner, space = uuid4(), uuid4()
            handle = "lex_" + owner.hex[:22]
            db.add(
                User(id=owner, username=handle, username_normalized=handle, password_hash="fixture")
            )
            await db.flush()
            db.add(
                MemorySpace(
                    id=space,
                    user_id=owner,
                    name=handle,
                    description="",
                    icon="book",
                    color="iris",
                    keywords=[],
                )
            )
            await db.flush()
            for decision, passages in [
                ("manual", [GUIDE, BIO] * 25 + [ANSWER]),
                ("excluded", [QUESTION]),
            ]:
                item = LibraryItem(user_id=owner, kind="document", title="Log", tags=[], version=1)
                db.add(item)
                await db.flush()
                db.add(SpaceLink(item_id=item.id, space_id=space, decision=decision))
                doc = KnowledgeDocument(
                    user_id=owner,
                    item_id=item.id,
                    version=1,
                    title="Log",
                    source_type="note",
                    status="indexed",
                )
                db.add(doc)
                await db.flush()
                db.add_all(
                    KnowledgeChunk(document_id=doc.id, chunk_index=i, content=text)
                    for i, text in enumerate(passages)
                )
            await db.flush()
            scope = MemoryScope(mode="spaces", space_ids=[space])
            rag = RagService(db, owner, scope=scope, offline=True)
            hits = await rag._search_by_keywords(QUESTION, None, 1)
            assert [hit.content for hit in hits] == [ANSWER]
            other = RagService(db, uuid4(), scope=scope, offline=True)
            assert not await other._search_by_keywords(QUESTION, None, 24)
    finally:
        await engine.dispose()
