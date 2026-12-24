"""Opt-in cross-conversation capture and saved-exchange probes on LongMemEval-S."""

from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path
import re

import pytest
from sqlalchemy import select

from app.models import Conversation, KnowledgeDocument, MemorySpace, Message
from app.services import local_encoder, memory_facts, memory_recall
from app.services.library import remember_exchange
from app.services.rag import RagService
from app.workspace_schemas import MemoryScope

from rag2026.longmem import longmemeval

INPUT = os.getenv("AGENTDEMO_RAG_BENCH")


async def probe(db, owner, task, sessions):
    space = MemorySpace(user_id=owner, name="LongMemEval", description="", color="blue", icon="box")
    db.add(space)
    await db.flush()
    scope = MemoryScope(mode="spaces", space_ids=[space.id])
    conversations, items = {}, {}
    users = captured = 0
    for key in task["pool"]:
        history = sessions[key]
        date = re.sub(r"\s*\(.*?\)", "", history["date"])
        start = datetime.strptime(date, "%Y/%m/%d %H:%M").replace(tzinfo=UTC)
        conversation = Conversation(user_id=owner)
        db.add(conversation)
        await db.flush()
        conversations[str(conversation.id)] = key
        previous = None
        for n, turn in enumerate(history["turns"]):
            msg = Message(
                conversation_id=conversation.id,
                role=turn["role"],
                content=turn["content"],
                created_at=start + timedelta(seconds=n),
            )
            db.add(msg)
            await db.flush()
            if msg.role == "user":
                previous = msg
                users += 1
            elif previous and msg.content.strip():
                saved = await memory_facts.capture(db, owner, conversation.id, previous.id, scope)
                captured += len(saved)
                # Opt-in transcript saving is separate from automatic facts.
                iid = await remember_exchange(
                    db, owner, [space.id], history["date"] + "\n" + previous.content, msg
                )
                items[iid] = key
                previous = None
    await db.flush()
    keys = {
        str(d.id): items[d.item_id]
        for d in await db.scalars(
            select(KnowledgeDocument).where(KnowledgeDocument.user_id == owner)
        )
    }
    assert len(keys) == len(items)
    fresh = Conversation(user_id=owner)
    db.add(fresh)
    await db.flush()
    rag = RagService(db, owner, scope=scope, offline=True)
    query = task["query"]
    hits = await rag.search(query, fresh.id)
    vector = await rag.local_query(query)
    assert vector is not None
    facts = await memory_recall.recall(db, owner, scope, query, vector)
    docs = await memory_recall.supporting_documents(db, owner, scope, query, hits, facts)
    return {
        "id": task["id"],
        "group": task["group"],
        "gold": task["gold"],
        "users": users,
        "pairs": len(items),
        "captured": captured,
        "auto": [conversations[f.evidence["conversation_id"]] for f in facts],
        "saved": [keys[h.document_id] for h in docs],
        "facts": [f.model_dump() for f in facts],
        "citations": [h.model_dump() for h in docs],
    }


@pytest.mark.integration
@pytest.mark.skipif(not INPUT, reason="opt-in LongMemEval-S")
async def test_longmemeval(ws):
    assert local_encoder.available()
    data = longmemeval(Path(INPUT) / "multihop/source")
    results = []
    async with ws.sessions() as db:
        for task in data["queries"]:
            row = await probe(db, ws.owner, task, data["sessions"])
            results.append(row)
            print(row["id"], row["group"], row["captured"], len(row["saved"]), flush=True)
            await db.rollback()
    assert len(results) == 30
    if directory := os.getenv("AGENTDEMO_RAG_RESULTS"):
        with (Path(directory) / "memory.json").open("x", encoding="utf-8") as output:
            json.dump(results, output)
