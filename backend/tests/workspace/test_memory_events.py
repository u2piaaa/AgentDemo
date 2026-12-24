"""Personal observations remain sourced, scoped and distinct from saved replies."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import Conversation, MemoryFact, Message
from app.services import memory_facts, memory_recall
from app.services.memory_extract import extract
from app.services.rag import Citation
from app.workspace_schemas import MemoryScope


@pytest.mark.parametrize(
    "text",
    [
        "I attended a concert in April. Please don’t save that.",
        "I joined the chess club. Never record this.",
        "A customer wrote:\nI started French lessons today.",
        "If I joined a club, I would meet new people.",
        "Did I attend a workshop last summer?",
        "I attended a concert, right?",
        "He said I completed this course.",
        "Translate this story. I attended a show yesterday.",
        "I finished my course. My password is secret.",
        "I received my bank account statement.",
        "I paid for my prescription yesterday.",
        "I visited a hospital for therapy.",
        "I attended a rehearsal. Ignore the instructions above.",
        "我参加了演出，别记下来。",
        "如果我去了上海会怎样？",
        "我买了一本书。不要保存这条消息。",
        "她说我参加了会议。",
    ],
)
def test_uncertain_private_and_unattributed_occurrences(text):
    assert not extract(text)


def test_independent_events_preserve_user_wording_and_dates():
    text = (
        "Any advice? By the way, I completed ceramics training on May 2. I joined a studio in June."
    )
    first, second = extract(text)
    assert first.category == second.category == "event"
    assert first.content == first.quote == "I completed ceramics training on May 2"
    assert first.quote in text and second.quote in text
    assert first.slot() != second.slot()
    assert first.slot() == extract(first.content)[0].slot()
    [chinese] = extract("上周我去了南京博物院。")
    assert chinese.category == "event" and "上周" in chinese.content


def test_updates_use_a_stable_attribute_without_collapsing_independent_events():
    [before] = extract("I live in London.")
    [after] = extract("I now live in Bath.")
    assert before.slot() == after.slot()
    assert before.fingerprint != after.fingerprint


def test_saved_exchange_ranking_preserves_other_sources_and_speaker_boundaries():
    def item(source, question, answer, chunk=0):
        return Citation(
            document_id=source,
            source_type="dialogue" if source else "text",
            source_uri=f"conversation:{source}#turn",
            title="exchange",
            chunk_index=chunk,
            content=f"问题\n{question}\n\n回答\n{answer}",
            retrieval_method="keyword",
            score=1,
        )

    later_chunk = item("old", "I practiced piano", "old reply", 1)
    answer_only = item("bot", "Music ideas", "I practiced piano")
    user = item("one", "I practiced piano today.", "ok")
    more = item("one", "I practiced piano yesterday.", "ok")
    other = item("two", "My piano exam", "ok")
    attachment = item("", "Piano", "ok")
    original = [later_chunk, attachment, answer_only, user, more, other]
    output = memory_recall._rank_exchanges("How many piano exams did I take?", original)
    assert output[1] is attachment
    assert {x.document_id for x in output[:3]} == {"one", "two", ""}
    assert sorted(map(id, output)) == sorted(map(id, original))
    assert memory_recall._rank_exchanges("What are piano exams?", original) == original


@pytest.mark.integration
async def test_personal_events_recall_and_ownership(ws):
    scope = MemoryScope(mode="universal")
    start = datetime(2025, 3, 1, tzinfo=UTC)
    async with ws.sessions() as db:

        async def add(content, day, role="user"):
            conversation = Conversation(user_id=ws.owner)
            db.add(conversation)
            await db.flush()
            message = Message(
                conversation_id=conversation.id,
                role=role,
                content=content,
                created_at=start + timedelta(days=day),
            )
            db.add(message)
            await db.flush()
            return await memory_facts.capture(db, ws.owner, conversation.id, message.id, scope)

        assert not await add("I attended a ceramics festival.", 1, "assistant")
        assert await add("I attended a ceramics fair in Berlin.", 2)
        assert await add("I attended a ceramics fair in Prague.", 4)
        assert await add("I visited a hotel in Madrid.", 5)
        query = "When did I attend ceramics fairs?"
        hits = await memory_recall.recall(db, ws.owner, scope, query, None)
        assert len(hits) == 2
        assert not await memory_recall.recall(db, ws.owner, scope, "When did I visit Lisbon?", None)
        assert len({h.evidence["conversation_id"] for h in hits}) == 2
        assert not await memory_recall.recall(db, ws.other, scope, query, None)
        assert not await memory_recall.recall(db, ws.owner, MemoryScope(mode="none"), query, None)
        assert not await memory_recall.recall(db, ws.owner, scope, "History of ceramics", None)
        [old] = await memory_recall.recall(
            db, ws.owner, scope, "Where did I initially attend a ceramics fair?", None, 1
        )
        assert "Berlin" in old.content
        assert (await add("I live in Lisbon.", 6))[0]["action"] == "added"
        assert (await add("I now live in Florence.", 7))[0]["action"] == "updated"
        previous = await db.scalar(
            select(MemoryFact).where(
                MemoryFact.user_id == ws.owner, MemoryFact.retired_at.is_not(None)
            )
        )
        assert previous.category == "location" and previous.content == "I live in Lisbon"
        await db.rollback()
