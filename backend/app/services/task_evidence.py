"""Resume the read-only retrieval stage of a leased task without caching source text.

A retry must pass normal workspace validation first. Re-read authorized chunks
by location and re-evaluate links from the current graph. No tool, approval,
model response, conversation text or embedding is restored from this record.
"""

from dataclasses import dataclass
from hashlib import sha256
import json
from uuid import UUID

from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import load_only

from app.models import KnowledgeChunk as Chunk, KnowledgeDocument as Doc, LibraryItem as Item
from app.models.task import EVIDENCE_CHECKPOINT, Task
from app.services.body_index import ALGORITHM
from app.services.identifier_matching import identifiers
from app.services.rag import Citation, RagService
from app.services.task_lease import current_task_lease, lock_task_lease


def _digest(value) -> str:
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _identity(hit: Citation) -> str:
    evidence = hit.evidence or {}
    return _digest([
        hit.document_id, hit.chunk_index, hit.title, hit.source_uri, hit.content,
        evidence.get("version"), evidence.get("start_char"), evidence.get("end_char"),
        evidence.get("retrieval_context"), evidence.get("graph_predicate"),
    ])


@dataclass
class RetrievalCheckpoint:
    rag: RagService
    conversation_id: UUID
    query: str
    signature: str
    previous: dict
    resumed: bool = False

    @classmethod
    async def start(cls, task_id, rag: RagService, conversation_id, query: str):
        lease = current_task_lease.get()
        if not (lease and task_id == lease.task_id and conversation_id and rag.scope and rag.user_id):
            return None
        # No row lock during retrieval. Reacquire the lease fence just before
        # committing the pointers, so a lost worker cannot overwrite a retry.
        metadata = await rag.session.scalar(
            select(Task.metadata_).where(
                Task.id == task_id, Task.user_id == rag.user_id, Task.conversation_id == conversation_id,
                Task.run_token == lease.token, Task.status == "running", Task.replay_blocked_at.is_(None),
            )
        )
        if metadata is None:
            return None
        # New or revised material can change the ranking even if every previous
        # hit is still readable. This cheap stamp is not an authorization check.
        stmt = (
            select(func.count(Doc.id), func.max(Doc.updated_at), func.max(Item.updated_at))
            .select_from(Doc).outerjoin(Item, Item.id == Doc.item_id)
        )
        stamp = (await rag.session.execute(rag._scope_statement(stmt, conversation_id, True))).one()
        signature = _digest([
            ALGORITHM, str(task_id), str(conversation_id), str(rag.user_id), query,
            rag.scope.model_dump(mode="json"), rag.offline, *map(str, stamp),
        ])
        prior = metadata.get(EVIDENCE_CHECKPOINT)
        return cls(rag, conversation_id, query, signature, prior if isinstance(prior, dict) else {})

    async def restore(self) -> list[Citation] | None:
        previous = self.previous
        pointers = previous.get("chunks")
        if (previous.get("signature") != self.signature or not isinstance(pointers, list)
                or not 1 <= len(pointers) <= 8):
            return None
        try:
            keys = [(UUID(p["doc"]), int(p["chunk"])) for p in pointers]
            if len(set(keys)) != len(keys):
                return None
        except (KeyError, ValueError, TypeError, AttributeError):
            return None
        # The same ACL, edition, conversation and identifier predicates as RAG.
        # Fetch content from current rows, not an old summary or task payload.
        stmt = (
            select(Chunk, Doc)
            .join(Doc, Doc.id == Chunk.document_id)
            .where(tuple_(Chunk.document_id, Chunk.chunk_index).in_(keys))
            .options(load_only(Chunk.document_id, Chunk.chunk_index, Chunk.content, Chunk.metadata_))
            .limit(len(keys) + 1)
        )
        hits = await self.rag.session.execute(
            self.rag._scope_statement(stmt, self.conversation_id, True, query=self.query)
        )
        rows = hits.all()
        by_key = {(d.id, c.chunk_index): (c, d) for c, d in rows}
        if len(rows) != len(keys) or set(by_key) != set(keys):
            return None
        restored = []
        for key, ref in zip(keys, pointers, strict=True):
            if not isinstance(ref.get("method"), str) or not isinstance(ref.get("score"), (float, int)):
                return None
            hit = self.rag._citation(
                *by_key[key], score=ref["score"], retrieval_method=ref["method"],
                exact_codes=bool(identifiers(self.query)),
            )
            if _identity(hit) != ref.get("digest"):
                return None
            restored.append(hit)
        self.resumed = True
        return restored

    async def save(self, direct: list[Citation], final: list[Citation]) -> None:
        if not direct and not self.previous and not final:
            return
        task = await lock_task_lease(self.rag.session)
        if (not task or task.user_id != self.rag.user_id or task.conversation_id != self.conversation_id
                or task.replay_blocked_at is not None):
            return
        current = {
            "signature": self.signature,
            "chunks": [
                {"doc": h.document_id, "chunk": h.chunk_index, "method": h.retrieval_method,
                 "score": h.score, "digest": _identity(h)}
                for h in direct
            ],
            "links": [_identity(h) for h in final if h.retrieval_method == "graph"],
        }
        unchanged = self.resumed and self.previous.get("links") == current["links"]
        progress = {
            "state": "resumed" if unchanged else "refreshed" if self.previous else "located",
            "count": len(final), "linked": bool(current["links"]),
        }
        task.metadata_ = {**(task.metadata_ or {}), EVIDENCE_CHECKPOINT: current, "evidence_progress": progress}
        await self.rag.session.commit()
