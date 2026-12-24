from dataclasses import dataclass, replace
import asyncio
import hashlib
import math
import re
from typing import Any
from uuid import UUID

from sqlalchemy import case, func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.knowledge import KnowledgeChunk, KnowledgeDocument
from app.models.workspace import SpaceLink
from app.schemas import KnowledgeDocumentCreate
from app.workspace_schemas import MemoryScope
from app.services import local_encoder, local_precision, memory_query, multilingual, retrieval_plan
from app.services.identifier_matching import (
    IDENTIFIER,
    MAX_KEYWORD_TERMS,
    evidence_identifiers,
    identifier_bounds,
    identifier_match,
    identifiers,
)
from app.services.model_gateway import ModelGateway
from app.services.retrieval_reranker import RetrievalReranker, diverse_indices


MIN_VECTOR_SCORE = 0.45


def local_threshold(query: str) -> float:
    # This encoder is strongest for Chinese sentences. Very short or foreign
    # queries have higher accidental similarity, especially against short titles.
    chinese = len(re.findall(r"[\u3400-\u9fff]", query))
    if chinese < 2:
        return 0.58
    return 0.55 if chinese <= 4 else 0.47


MAX_RESULTS = 20
MAX_CANDIDATES = 120
RRF_K = 60
LATIN_KEYWORD_STOP_TERMS = {
    "the",
    "and",
    "about",
    "could",
    "from",
    "have",
    "please",
    "tell",
    "that",
    "this",
    "what",
    "when",
    "where",
    "which",
    "with",
    "would",
}
QUESTION_OPENERS = {
    "who", "whom", "whose", "what", "where", "which", "why", "how", "when",
    "are", "can", "could", "did", "does", "has", "have", "should", "was", "were", "would",
}
QUESTION_STOP_TERMS = LATIN_KEYWORD_STOP_TERMS | QUESTION_OPENERS | {
    "been", "being", "for", "had", "her", "him", "his", "into", "its", "our",
    "she", "their", "them", "they", "there", "these", "those", "you", "your",
}
# Context words remain searchable on their own and inside precise phrases.
# As a single isolated bigram they can otherwise give an unrelated document
# a second vote in fusion simply for mentioning a company or project.
CONTEXT_NOUNS = {"公司", "项目", "当前", "之前", "现在", "资料", "文档", "内容", "本次", "记录", "有关"}
CJK_KEYWORD_STOP_TERMS = {
    "一下",
    "什么",
    "告诉",
    "如何",
    "帮我",
    "怎么",
    "是否",
    "我们",
    "这个",
    "那个",
    "请问",
}
QUERY_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_.-]*|[\u3400-\u4dbf\u4e00-\u9fff]+", re.IGNORECASE)
CJK_TOKEN_RE = re.compile(r"^[\u3400-\u4dbf\u4e00-\u9fff]+$")
CONVERSATION_CONTEXT_TERMS = (
    "attachment",
    "context",
    "document",
    "file",
    "knowledge",
    "notes",
    "provided",
    "uploaded",
    "上传",
    "上下文",
    "文档",
    "文件",
    "材料",
    "知识",
    "笔记",
    "资料",
    "附件",
)


def _english_question(query: str) -> list[str]:
    # Only natural-language questions. Preserve identifiers, technical tokens,
    # short literal searches and mixed-script queries on their original path.
    text = query.strip()
    if len(text) > 2048 or not re.fullmatch(r"[A-Za-z][A-Za-z\s,'’]*[?.!]?", text):
        return []
    words = re.findall(r"[A-Za-z]+", text)
    if len(words) < 4 or (not text.endswith("?") and words[0].lower() not in QUESTION_OPENERS):
        return []
    if any(not (w.islower() or w.isupper() or w.istitle()) for w in words):
        return []
    return words


def _keyword_groups(words: list[str], keywords: list[str]) -> list[tuple[int, list[str]]]:
    # A full name in a biography should not get two independent votes against a
    # passage that uses a short name alongside the other entity in the question.
    names: list[list[str]] = []
    unused = set(keywords)
    adjacent = False
    for word in words:
        term = word.lower()
        if word[0].isupper() and term in unused:
            if not adjacent:
                names.append([])
            names[-1].append(term)
            unused.remove(term)
            adjacent = True
        else:
            adjacent = False
    if len(names) < 2:
        return [(1, [term]) for term in keywords]
    return [(3, name) for name in names] + [(1, [term]) for term in keywords if term in unused]


@dataclass(frozen=True)
class Citation:
    document_id: str
    title: str
    chunk_index: int
    content: str
    source_type: str
    source_uri: str | None
    score: float
    retrieval_method: str
    evidence: dict[str, Any] | None = None

    def model_dump(self) -> dict[str, Any]:
        metadata: dict[str, Any] = {
            "document_title": self.title,
            "chunk_index": self.chunk_index,
            "source_type": self.source_type,
            "source_uri": self.source_uri,
            "score": self.score,
            "retrieval_method": self.retrieval_method,
            **(self.evidence or {}),
        }
        return {
            "document_id": self.document_id,
            "title": self.title,
            "chunk_index": self.chunk_index,
            "content": self.content,
            "source_type": self.source_type,
            "source_uri": self.source_uri,
            "score": self.score,
            "retrieval_method": self.retrieval_method,
            "metadata": metadata,
        }


# paragraph-v1 overlaps by 120 characters, longer than a whole identifier.
# An identifier touching an internal cut is ambiguous in that chunk, but
# appears with real neighbours in the adjacent one. These boundary markers
# are only for matching. Neither can form a new identifier (a bare trailing
# digit could), and the leading digit also rejects a cut version suffix.
_LEFT_EDGE = "0"
_RIGHT_EDGE = "0x"


def _searchable_chunk():
    chunk = KnowledgeChunk
    meta = KnowledgeDocument.metadata_
    overlap = meta["chunker_version"].astext == "paragraph-v1"
    return func.concat(
        case((overlap & (chunk.chunk_index > 0), _LEFT_EDGE), else_=""),
        chunk.content,
        case((overlap & (chunk.chunk_index + 1 < meta["chunk_count"].as_integer()), _RIGHT_EDGE), else_=""),
    )


def _citation_passage(
    chunk: KnowledgeChunk, document: KnowledgeDocument, exact_codes: bool,
) -> tuple[str, dict]:
    """Mirror the SQL boundary rule when another hit brought this passage in."""
    metadata = {key: value for key, value in (chunk.metadata_ or {}).items()
                if key in {"start_char", "end_char", "retrieval_context"}}
    raw = chunk.content
    info = document.metadata_ or {}
    if not exact_codes or info.get("chunker_version") != "paragraph-v1":
        return raw, metadata
    left = _LEFT_EDGE if chunk.chunk_index else ""
    right = _RIGHT_EDGE if chunk.chunk_index + 1 < info.get("chunk_count", 0) else ""
    if not (left or right) or ("-" not in raw and "_" not in raw):
        return raw, metadata
    start, end = identifier_bounds(left + raw + right, len(left), len(left) + len(raw))
    start -= len(left)
    end -= len(left)
    if start or end != len(raw):
        metadata["truncated"] = True
        if metadata.get("start_char") is not None:
            metadata["end_char"] = metadata["start_char"] + end
            metadata["start_char"] += start
    return raw[start:end], metadata


class RagService:
    def __init__(
        self, session: AsyncSession, user_id: UUID | None = None, *,
        scope: MemoryScope | None = None, offline: bool = False,
    ) -> None:
        self.scope = scope
        self.offline = offline
        self.session = session
        self.user_id = user_id
        self.model_gateway = ModelGateway()
        self._local_query: tuple[str, list[float] | None] | None = None

    async def local_query(self, query: str) -> list[float] | None:
        if not self.scope or self.scope.mode == "none" or not self.user_id:
            return None
        if self._local_query is None or self._local_query[0] != query:
            self._local_query = (query, await local_encoder.one(query))
        return self._local_query[1]

    async def index_text(
        self, payload: KnowledgeDocumentCreate, *, item_id: UUID | None = None,
        version: int | None = None, commit: bool = True,
    ) -> KnowledgeDocument:
        spans = self._split_spans(payload.content)
        if not spans:
            raise ValueError("Document must contain non-whitespace text")
        chunks = [content for content, _, _ in spans]
        contexts = self._chunk_contexts(payload.title, payload.content, spans)
        texts = [f"{context}\n\n{chunk}" for context, chunk in zip(contexts, chunks, strict=True)]
        embeddings = await self._embed_or_empty(texts)
        # A short note's title may be an arbitrary filename. Keep it searchable
        # lexically without letting it dominate the single sentence vector.
        local_texts = chunks if len(chunks) == 1 else texts
        local = await local_encoder.encode(local_texts) if self.user_id or payload.user_id else []
        document = KnowledgeDocument(
            item_id=item_id, version=version,
            library_text=payload.content if item_id else None,
            conversation_id=payload.conversation_id,
            user_id=self.user_id if self.user_id is not None else payload.user_id,
            title=payload.title,
            source_type=payload.source_type,
            source_uri=payload.source_uri,
            status="indexed",
            metadata_={
                "chunker_version": "paragraph-v1",
                "content_sha256": hashlib.sha256(payload.content.encode("utf-8")).hexdigest(),
                "chunk_count": len(chunks),
                "embedded_chunks": len(embeddings),
                "local_chunks": len(local),
                "local_model": local_encoder.MODEL_ID if local else None,
                "retrieval_mode": "hybrid" if embeddings else "keyword",
                "embedding_model": self.model_gateway.settings.embedding.model if embeddings else None,
                "embedding_service": self.model_gateway.settings.embedding.signature if embeddings else None,
                "contextualization": "extractive-headings-v1",
            },
        )
        self.session.add(document)
        await self.session.flush()
        for index, (chunk, start, end) in enumerate(spans):
            self.session.add(
                KnowledgeChunk(
                    document_id=document.id,
                    chunk_index=index,
                    content=chunk,
                    embedding=embeddings[index] if index < len(embeddings) else None,
                    local_embedding=local[index] if local else None,
                    metadata_={
                        "start_char": start,
                        "end_char": end,
                        "retrieval_context": contexts[index],
                    },
                )
            )
        if commit:
            await self.session.commit()
            await self.session.refresh(document)
        else:
            await self.session.flush()
        return document

    async def reindex_document(self, document_id: UUID) -> KnowledgeDocument | None:
        result = await self.session.execute(
            select(KnowledgeDocument)
            .where(KnowledgeDocument.id == document_id, KnowledgeDocument.user_id == self.user_id)
            .with_for_update()
        )
        document = result.scalar_one_or_none()
        if document is None:
            return None
        chunks = list(
            (
                await self.session.scalars(
                    select(KnowledgeChunk)
                    .where(KnowledgeChunk.document_id == document_id)
                    .order_by(KnowledgeChunk.chunk_index)
                )
            ).all()
        )
        if not chunks:
            raise ValueError("Document has no indexed text")
        # Preserve original chunk IDs, bodies and citation offsets. Reconstruct
        # section lineage from stored chunks; source files need not be retained.
        combined, spans, offset = [], [], 0
        for chunk in chunks:
            combined.append(chunk.content)
            spans.append((chunk.content, offset, offset + len(chunk.content)))
            offset += len(chunk.content) + 2
        contexts = self._chunk_contexts(document.title, "\n\n".join(combined), spans)
        texts = [
            f"{context}\n\n{chunk.content}" for context, chunk in zip(contexts, chunks, strict=True)
        ]
        embeddings = await self._embed_or_empty(texts)
        local_texts = [chunks[0].content] if len(chunks) == 1 else texts
        local = await local_encoder.encode(local_texts) if self.user_id else []
        if not self.offline and not embeddings and any(chunk.embedding is not None for chunk in chunks):
            # Do not destroy a usable vector index during a provider outage.
            raise ValueError("Embedding service unavailable; existing index preserved")
        for index, chunk in enumerate(chunks):
            chunk.metadata_ = {**(chunk.metadata_ or {}), "retrieval_context": contexts[index]}
            if local:
                chunk.local_embedding = local[index]
            if not self.offline:
                chunk.embedding = embeddings[index] if embeddings else None
        embedded = sum(chunk.embedding is not None for chunk in chunks)
        document.metadata_ = {
            **(document.metadata_ or {}),
            "chunk_count": len(chunks),
            "embedded_chunks": embedded,
            **({"local_chunks": len(local), "local_model": local_encoder.MODEL_ID} if local else {}),
            "retrieval_mode": "hybrid" if embedded else "keyword",
            **({
                "embedding_model": self.model_gateway.settings.embedding.model if embeddings else None,
                "embedding_service": self.model_gateway.settings.embedding.signature if embeddings else None,
            } if not self.offline else {}),
            "contextualization": "extractive-headings-v1",
        }
        await self.session.commit()
        await self.session.refresh(document)
        return document

    async def search(
        self, query: str, conversation_id: UUID | None = None, limit: int = 4
    ) -> list[Citation]:
        return await self._search(query, conversation_id, limit)

    async def _search(
        self, query: str, conversation_id: UUID | None, limit: int,
        alternatives: dict[str, list[Citation]] | None = None,
    ) -> list[Citation]:
        if not query.strip() or limit <= 0 or (self.scope and self.scope.mode == "none"):
            return []
        limit = min(limit, MAX_RESULTS)
        candidates = min(MAX_CANDIDATES, max(24, limit * 6))
        # One AsyncSession cannot execute concurrent SQL operations. No query
        # or citation is forwarded for remote reranking in offline mode.
        general = self.scope and self.scope.mode in {"spaces", "universal"}
        if general and self.offline:
            query = retrieval_plan.focus(query)
        keyword = await self._search_by_keywords(query, conversation_id, candidates)
        local = await self._search_by_local_vector(query, conversation_id, candidates)
        vector = await self._search_by_vector(query, conversation_id, candidates)
        codes = identifiers(query) if self.scope else ()
        fused = self._fuse(vector, keyword, candidates, local, query=query if general and not codes else "")
        ranked = await self._rerank(query, fused, limit) if fused else []
        if self.offline and general and not codes and limit >= 3 and retrieval_plan.relational(query):
            ranked = await self._follow_links(query, conversation_id, ranked, limit)
        if self.offline and len(codes) > 1 and limit > 1:
            ranked = self._cover_identifiers(ranked, [*fused, *keyword, *local], codes, limit)
        if self.scope and self.scope.mode == "items":
            if not codes:
                ranked = await self._rank_selection(query, ranked, limit, alternatives)
            return await self._balance_selection(
                ranked, [*fused, *keyword, *local, *vector], limit, openings=not codes
            )
        # Space members are not conversation attachments. Never fill a missing code
        # or an empty space search with unrelated opening passages.
        if ranked or codes or (self.scope and self.scope.mode == "spaces"):
            return ranked
        if conversation_id is not None and self._requests_conversation_context(query):
            conversation_context = await self._conversation_document_context(conversation_id, limit)
            if conversation_context:
                return conversation_context
        return []

    @staticmethod
    def _cover_identifiers(
        ranked: list[Citation], pool: list[Citation], codes: tuple[str, ...], limit: int,
    ) -> list[Citation]:
        """Rescue a missing code from existing hits before applying per-file quotas."""
        missing = set(codes)
        first = []
        for hit in [*ranked, *pool]:
            found = evidence_identifiers(hit.title, hit.content) & missing
            if found:
                first.append(hit)
                missing -= found
            if not missing or len(first) == limit:
                break
        if all(hit in ranked for hit in first):
            return ranked
        return [*first, *(hit for hit in ranked if hit not in first)][:limit]

    async def _rank_selection(
        self, query: str, ranked: list[Citation], limit: int,
        alternatives: dict[str, list[Citation]] | None = None,
    ) -> list[Citation]:
        """Refine only a bounded set of documents selected for local use."""
        if not (
            self.offline and self.user_id and self.scope and self.scope.mode == "items"
            and len(self.scope.item_ids) <= multilingual.MAX_FILES
            and multilingual.supported(query)
        ):
            return ranked
        doc, part = KnowledgeDocument, KnowledgeChunk
        statement = (
            select(part, doc)
            .join(doc, doc.id == part.document_id)
            .order_by(doc.item_id, part.chunk_index)
            .limit(multilingual.MAX_CHUNKS + 1)
        )
        rows = (await self.session.execute(self._scope_statement(statement, None, True))).all()
        if len(rows) > multilingual.MAX_CHUNKS:
            return ranked
        grouped = {}
        for chunk, source in rows:
            grouped.setdefault(source.item_id, []).append((chunk, source))
        choices = await multilingual.shortlist(
            query, {key: [c.content for c, _ in entries] for key, entries in grouped.items()},
            limit=3 if alternatives is not None else 1,
        )
        if not choices:
            return ranked
        primary = []
        for key in self.scope.item_ids:
            if key not in choices:
                continue
            index, score = choices[key][0]
            chunk, source = grouped[key][index]
            primary.append(self._citation(chunk, source, score, "local_multilingual"))
            if alternatives is not None:
                alternatives[str(key)] = [
                    self._citation(*grouped[key][i], value, "local_multilingual")
                    for i, value in choices[key][1:]
                ]
        slots = {(c.document_id, c.chunk_index) for c in primary}
        return [
            *primary,
            *(c for c in ranked if (c.document_id, c.chunk_index) not in slots),
        ][:limit]

    async def selected_passages(self, query: str) -> list[Citation]:
        """One local excerpt per selected item for an explicit, user-reviewed handoff."""
        return await self._selection(query)

    async def _selection(
        self, query: str, alternatives: dict[str, list[Citation]] | None = None,
    ) -> list[Citation]:
        if not self.offline or not self.scope or self.scope.mode != "items":
            raise ValueError("Only available for a local selection")
        limit = len(self.scope.item_ids)
        ranked = await self._search(query, None, limit, alternatives)
        # Manual handoff displays a labelled opening for every missing selection.
        return await self._balance_selection(ranked, [], limit)

    async def comparison_passages(self, query: str) -> dict[str, list[tuple[str, Citation]]]:
        """Keep the ordinary primary per item, plus up to two same-version passages."""
        if not self.user_id or len(query) > 512:
            raise ValueError("Only available for a bounded, owned selection")
        # This collector belongs to this request. It cannot affect later search
        # calls, and candidates never trigger a second multilingual inference.
        alternatives: dict[str, list[Citation]] = {}
        primary = await self._selection(query, alternatives)
        groups = {c.evidence["item_id"]: [("primary", c)] for c in primary}

        def include(kind: str, hit: Citation) -> None:
            group = groups.get(hit.evidence["item_id"])
            if not group or len(group) >= 3:
                return
            anchor = group[0][1]
            if (
                hit.document_id != anchor.document_id
                or hit.evidence["version"] != anchor.evidence["version"]
            ):
                return
            if kind == "context":
                delta = hit.chunk_index - anchor.chunk_index
                if abs(delta) != 1 or not multilingual.adds_context(
                    hit.content, previous=anchor.content if delta > 0 else "",
                ):
                    return
            if hit.content.strip() and all(
                c.chunk_index != hit.chunk_index and c.content.strip() != hit.content.strip()
                for _, c in group
            ):
                group.append((kind, hit))

        neighbors = []
        for key, group in groups.items():
            for hit in alternatives.get(key, ()):
                include("match", hit)
            if len(group) < 3:
                anchor = group[0][1]
                neighbors.extend(
                    (UUID(anchor.document_id), n)
                    for n in (anchor.chunk_index - 1, anchor.chunk_index + 1) if n >= 0
                )
        if neighbors:
            doc, part = KnowledgeDocument, KnowledgeChunk
            statement = (
                select(part, doc)
                .join(doc, doc.id == part.document_id)
                .where(tuple_(part.document_id, part.chunk_index).in_(neighbors))
                .limit(len(neighbors))
            )
            rows = (await self.session.execute(self._scope_statement(statement, None, True))).all()
            exact = bool(identifiers(query))
            for chunk, source in sorted(rows, key=lambda row: row[0].chunk_index):
                include("context", self._citation(
                    chunk, source, 0, "selected_context", exact_codes=exact,
                ))
        return groups

    async def _balance_selection(
        self, ranked: list[Citation], fused: list[Citation], limit: int,
        *, openings: bool = True,
    ) -> list[Citation]:
        """Reserve one slot per explicitly selected source even for a generic comparison.

        Reranking can drop an entire document or suppress similar passages. Use
        original hits for missing sources, then labelled opening passages. Do not
        introduce this fallback for open-ended library or space-wide searches.
        """
        assert self.scope is not None
        ids = self.scope.item_ids
        primary: dict[str, Citation] = {}
        extras = []
        for item in ranked:
            key = (item.evidence or {})["item_id"]
            if key in primary:
                extras.append(item)
            else:
                primary[key] = item
        for item in fused:
            primary.setdefault((item.evidence or {})["item_id"], item)
        missing = [item for item in ids if str(item) not in primary]
        if openings and missing:
            statement = (
                select(KnowledgeChunk, KnowledgeDocument)
                .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
                .where(
                    KnowledgeDocument.item_id.in_(missing),
                    KnowledgeChunk.chunk_index < max(1, limit // len(ids)),
                )
                .order_by(KnowledgeChunk.chunk_index, KnowledgeDocument.item_id)
            )
            rows = await self.session.execute(self._scope_statement(statement, None, True))
            for chunk, doc in rows.all():
                item = self._citation(chunk, doc, score=0, retrieval_method="selected_excerpt")
                if str(doc.item_id) in primary:
                    extras.append(item)
                else:
                    primary[str(doc.item_id)] = item
        return [*primary.values(), *extras][:limit]

    async def _search_by_local_vector(
        self, query: str, conversation_id: UUID | None, limit: int,
    ) -> list[Citation]:
        embedding = await self.local_query(query)
        if embedding is None:
            return []
        threshold = local_threshold(query)
        distance = KnowledgeChunk.local_embedding.cosine_distance(embedding).label("distance")
        statement = (
            select(KnowledgeChunk, KnowledgeDocument, distance)
            .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
            .where(KnowledgeChunk.local_embedding.is_not(None))
            .order_by(distance, *self._retrieval_order(conversation_id))
            .limit(limit)
        )
        statement = self._scope_statement(statement, conversation_id, True, query=query)
        rows = (await self.session.execute(statement)).all()
        # Only admit a borderline sentence if it clearly separates from other
        # candidates in the same scope. Do not lower the bar for isolated notes.
        if threshold == 0.47 and len(rows) >= 4:
            margin = self._vector_score(rows[0][2]) - self._vector_score(rows[1][2])
            if margin >= 0.035:
                threshold = 0.42
        hits, ids = [], []
        exact_codes = bool(self.scope and identifiers(query))
        # Borderline paraphrases require a second signal from the actual
        # passage. Only the single best scoped passage can qualify this way.
        if threshold <= 0.47 and len(rows) >= 4:
            best = rows[0]
            score = self._vector_score(best[2])
            if 0.38 <= score < threshold and memory_query.grounded_concept(
                memory_query.intents(query), best[0].content,
            ):
                return [self._citation(best[0], best[1], score, "local_vector", exact_codes=exact_codes)]
        for chunk, document, raw in rows:
            score = self._vector_score(raw)
            # Avoid padding narrow matches with unrelated passages.
            if score >= threshold and (not hits or score >= hits[0].score - 0.12):
                hits.append(self._citation(chunk, document, score, "local_vector", exact_codes=exact_codes))
                ids.append(chunk.id)
        if (len(hits) >= 2 and hits[0].score - hits[1].score <= 0.035
                and len(query) <= 160 and re.search(r"[\u3400-\u9fff]{2}", query)
                and not IDENTIFIER.search(query)):
            # BGE's asymmetric query prefix gives a complementary ranking for
            # nearly tied passages. This can only reorder accepted candidates.
            prompted = await local_encoder.one("为这个句子生成表示以用于检索相关文章：" + query)
            if prompted:
                return await self._local_tiebreak(hits, ids, prompted, conversation_id)
        return hits

    async def _local_tiebreak(
        self, hits: list[Citation], ids: list[UUID], vector: list[float],
        conversation_id: UUID | None,
    ) -> list[Citation]:
        # Keep embeddings deferred and score the small shortlist in PostgreSQL.
        statement = (
            select(KnowledgeChunk.id, KnowledgeChunk.local_embedding.cosine_distance(vector))
            .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
            .where(KnowledgeChunk.id.in_(ids), KnowledgeChunk.local_embedding.is_not(None))
        )
        rows = await self.session.execute(self._scope_statement(statement, conversation_id, True))
        scores = {key: self._vector_score(raw) for key, raw in rows}
        reranked = []
        for hit, key in zip(hits, ids, strict=True):
            if key not in scores:
                continue
            alternate = scores[key]
            reranked.append(replace(
                hit, score=(hit.score + alternate) / 2,
                evidence={**(hit.evidence or {}), "local_raw_score": hit.score,
                          "local_prompted_score": alternate},
            ))
        return sorted(reranked, key=lambda hit: -hit.score)

    async def _search_by_vector(
        self,
        query: str,
        conversation_id: UUID | None,
        limit: int,
        include_global: bool = True,
    ) -> list[Citation]:
        # Reserve time for lexical fallback inside the runtime retrieval budget.
        try:
            async with asyncio.timeout(
                min(4, self.model_gateway.settings.agent_retrieval_timeout_seconds / 2)
            ):
                embeddings = await self._embed_or_empty([query])
        except TimeoutError:
            embeddings = []
        if not embeddings:
            return []
        distance = KnowledgeChunk.embedding.cosine_distance(embeddings[0]).label("distance")
        statement = (
            select(KnowledgeChunk, KnowledgeDocument, distance)
            .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
            .where(KnowledgeChunk.embedding.is_not(None))
            .where(distance <= 1 - MIN_VECTOR_SCORE)
            .order_by(distance, *self._retrieval_order(conversation_id))
            .limit(limit)
        )
        # Equal dimensions do not imply compatible vector spaces. Earlier versions
        # kept only the model name. New indexes also bind the exact service.
        service = self.model_gateway.settings.embedding
        if service.enabled:
            meta = KnowledgeDocument.metadata_
            signature = meta["embedding_service"].astext
            statement = statement.where(or_(
                signature == service.signature,
                (signature.is_(None) & (meta["embedding_model"].astext == service.model))
                if service.dimensions == 1536 and not service.variant else False,
            ))
        statement = self._scope_statement(statement, conversation_id, include_global, query=query)
        result = await self.session.execute(statement)
        citations = []
        exact_codes = bool(self.scope and identifiers(query))
        for chunk, document, raw_distance in result.all():
            score = self._vector_score(raw_distance)
            if score < MIN_VECTOR_SCORE:
                continue
            citations.append(
                self._citation(
                    chunk,
                    document,
                    score=score,
                    retrieval_method="vector",
                    exact_codes=exact_codes,
                )
            )
        return citations

    async def _search_by_keywords(
        self,
        query: str,
        conversation_id: UUID | None,
        limit: int,
        include_global: bool = True,
    ) -> list[Citation]:
        keywords = self._keyword_terms(query)
        if self.scope and self.scope.mode in {"spaces", "universal"} and len(keywords) >= 4:
            keywords = [term for term in keywords if term not in CONTEXT_NOUNS] or keywords
        if not keywords:
            return []
        groups = _keyword_groups(_english_question(query), keywords)
        matches = {
            term: func.lower(KnowledgeChunk.content).contains(term, autoescape=True)
            for term in keywords
        }
        context = func.lower(
            func.coalesce(
                KnowledgeChunk.metadata_["retrieval_context"].astext, KnowledgeDocument.title
            )
        )
        context_matches = [context.contains(term, autoescape=True) for term in keywords]
        rank = sum(
            case((or_(*(matches[t] for t in terms)), weight), else_=0)
            for weight, terms in groups
        ) + 0.25 * sum(
            case((match, 1), else_=0) for match in context_matches
        )
        # With an explicit selection take the best match per file first, so
        # one long document cannot consume the entire candidate window.
        balance = []
        if self.scope and self.scope.mode == "items":
            balance = [func.row_number().over(
                partition_by=KnowledgeDocument.item_id,
                order_by=(rank.desc(), KnowledgeChunk.chunk_index),
            )]
        statement = (
            select(KnowledgeChunk, KnowledgeDocument)
            .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
            .where(or_(*matches.values(), *context_matches))
            .order_by(*balance, rank.desc(), *self._retrieval_order(conversation_id))
            .limit(limit)
        )
        statement = self._scope_statement(statement, conversation_id, include_global, query=query)
        result = await self.session.execute(statement)
        scored: list[tuple[int, float, KnowledgeChunk, KnowledgeDocument]] = []
        for chunk, document in result.all():
            content = chunk.content.lower()
            context_text = (chunk.metadata_ or {}).get("retrieval_context", document.title).lower()
            # Resolve word boundaries only on the bounded shortlist, not with
            # a regex per term per database row. Prefer complete names on ties.
            named = groups[0][0] > 1
            if named:
                content = set(re.findall(r"[a-z0-9_]+", content))
                context_text = set(re.findall(r"[a-z0-9_]+", context_text))
            score = sum(
                weight for weight, terms in groups if any(term in content for term in terms)
            ) + 0.25 * sum(
                1 for keyword in keywords if keyword in context_text
            )
            if named and score:
                score += 0.125 * sum(term in content for term in keywords) / len(keywords)
            if score:
                scoped_priority = self._document_scope_priority(document, conversation_id)
                scored.append((scoped_priority, score, chunk, document))
        # Preserve the database's reproducible order inside each score/scope tie.
        scored.sort(key=lambda item: (-item[1], item[0]))
        exact_codes = bool(self.scope and identifiers(query))
        return [
            self._citation(
                chunk,
                document,
                score=float(score),
                retrieval_method="keyword",
                exact_codes=exact_codes,
            )
            for _, score, chunk, document in scored[:limit]
        ]

    @staticmethod
    def _keyword_terms(query: str) -> list[str]:
        """Extract bounded Latin tokens and CJK n-grams for offline retrieval.

        Whitespace tokenization works for English but turns a Chinese question into one
        long token, so even a clearly related document often fails the substring match.
        Character n-grams provide a deterministic fallback when embeddings are unavailable.
        """

        terms: list[str] = []
        seen: set[str] = set()

        def add(term: str) -> None:
            normalized = term.casefold()
            if normalized and normalized not in seen and len(terms) < MAX_KEYWORD_TERMS:
                seen.add(normalized)
                terms.append(normalized)

        words = _english_question(query)
        if words:
            if len(words) > MAX_KEYWORD_TERMS:
                words.sort(key=lambda word: not word[0].isupper())
            for word in words:
                if len(word) >= 3 and word.lower() not in QUESTION_STOP_TERMS:
                    add(word)
            return terms

        for code in identifiers(query):
            add(code)
        for token in QUERY_TOKEN_RE.findall(retrieval_plan.keyword_order(query).casefold()):
            if CJK_TOKEN_RE.fullmatch(token):
                for size in (3, 2):
                    if len(token) < size:
                        continue
                    for start in range(len(token) - size + 1):
                        term = token[start : start + size]
                        if not any(stop_term in term for stop_term in CJK_KEYWORD_STOP_TERMS):
                            add(term)
                continue
            normalized_token = token.strip("._-")
            if len(normalized_token) >= 3 and normalized_token not in LATIN_KEYWORD_STOP_TERMS:
                add(normalized_token)
        return terms

    async def _conversation_document_context(
        self,
        conversation_id: UUID,
        limit: int,
    ) -> list[Citation]:
        statement = (
            select(KnowledgeChunk, KnowledgeDocument)
            .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
            .order_by(
                KnowledgeDocument.created_at.desc(),
                KnowledgeChunk.chunk_index.asc(),
                KnowledgeChunk.id,
            )
            .limit(limit)
        )
        result = await self.session.execute(
            self._scope_statement(statement, conversation_id, False)
        )
        return [
            self._citation(
                chunk,
                document,
                score=0.0,
                retrieval_method="conversation_context",
            )
            for chunk, document in result.all()
        ]

    def _scope_statement(
        self, statement, conversation_id: UUID | None, include_global: bool, *, query: str = "",
    ):
        # Anonymous/internal callers may only see legacy unowned documents.
        # A missing identity must never turn into a cross-account search.
        doc = KnowledgeDocument
        statement = statement.where(doc.user_id == self.user_id)
        if self.scope is None:
            # Legacy clients should never start reading newly added private library items.
            statement = statement.where(doc.item_id.is_(None))
        elif self.scope.mode == "none":
            return statement.where(False)
        if self.scope and (codes := identifiers(query)):
            statement = statement.where(identifier_match(codes, _searchable_chunk(), doc.title))
        if self.scope and self.scope.mode == "conversation":
            if conversation_id is None:
                return statement.where(False)
            return statement.where(
                doc.conversation_id == conversation_id, doc.item_id.is_(None), doc.status == "indexed"
            )
        if self.scope and self.scope.edition == "first":
            statement = statement.where(or_(
                (doc.item_id.is_(None) & (doc.status == "indexed")),
                (doc.version == 1) & doc.status.in_(("indexed", "superseded")),
            ))
        else:
            statement = statement.where(doc.status == "indexed")
        if self.scope and self.scope.mode == "items":
            return statement.where(doc.item_id.in_(self.scope.item_ids))
        if self.scope and self.scope.mode == "spaces":
            # Restrict all SQL channels before ranking. Unmapped global files and
            # legacy conversation attachments must not enter the fallback route.
            return statement.where(doc.item_id.in_(
                select(SpaceLink.item_id).where(
                    SpaceLink.space_id.in_(self.scope.space_ids), SpaceLink.decision != "excluded"
                )
            ))
        if conversation_id is None:
            return statement.where(KnowledgeDocument.conversation_id.is_(None))
        if not include_global:
            return statement.where(KnowledgeDocument.conversation_id == conversation_id)
        return statement.where(
            or_(
                KnowledgeDocument.conversation_id == conversation_id,
                KnowledgeDocument.conversation_id.is_(None),
            )
        )

    def _retrieval_order(self, conversation_id: UUID | None):
        # Break ties *before* the candidate LIMIT. Random chunk UUIDs otherwise
        # give an identical library a different shortlist after reindexing.
        scope = () if conversation_id is None else (
            case((KnowledgeDocument.conversation_id == conversation_id, 0), else_=1),
        )
        return (
            *scope,
            func.coalesce(
                KnowledgeDocument.metadata_["content_sha256"].astext,
                func.md5(KnowledgeChunk.content),
            ),
            KnowledgeChunk.chunk_index, KnowledgeDocument.title,
            KnowledgeDocument.source_uri, KnowledgeChunk.id,
        )

    def _document_scope_priority(
        self,
        document: KnowledgeDocument,
        conversation_id: UUID | None,
    ) -> int:
        if conversation_id is not None and document.conversation_id == conversation_id:
            return 0
        return 1

    def _citation(
        self,
        chunk: KnowledgeChunk,
        document: KnowledgeDocument,
        score: float,
        retrieval_method: str,
        *, exact_codes: bool = False,
    ) -> Citation:
        content, metadata = _citation_passage(chunk, document, exact_codes)
        return Citation(
            document_id=str(document.id),
            title=document.title,
            chunk_index=chunk.chunk_index,
            content=content,
            source_type=document.source_type,
            source_uri=document.source_uri,
            score=score,
            retrieval_method=retrieval_method,
            evidence={
                **metadata,
                **({"attachment": True} if document.conversation_id else {}),
                **({"item_id": str(document.item_id), "version": document.version}
                   if document.item_id else {}),
            },
        )

    def _vector_score(self, distance: float | None) -> float:
        if distance is None or not math.isfinite(float(distance)):
            return 0.0
        return max(0.0, 1.0 - float(distance))

    def _requests_conversation_context(self, query: str) -> bool:
        lowered = query.casefold()
        return any(term in lowered for term in CONVERSATION_CONTEXT_TERMS)

    async def _embed_or_empty(self, texts: list[str]) -> list[list[float]]:
        if self.offline:
            return []
        try:
            vectors = await self.model_gateway.embed_texts(texts)
            # Pad both queries and indexed vectors with zeros. This preserves their
            # dot product and norms without modifying old 1536-dimensional indexes.
            size = self.model_gateway.settings.embedding_dimensions
            if (not 1 <= size <= 1536 or len(vectors) != len(texts)
                    or any(len(vector) != size for vector in vectors)):
                return []
            return [vector + [0.0] * (1536 - size) for vector in vectors]
        except Exception:
            return []

    def _split_text(self, text: str, chunk_size: int = 900, overlap: int = 120) -> list[str]:
        return [content for content, _, _ in self._split_spans(text, chunk_size, overlap)]

    def _split_spans(
        self, text: str, chunk_size: int = 900, overlap: int = 120
    ) -> list[tuple[str, int, int]]:
        if chunk_size <= 0 or not 0 <= overlap < chunk_size:
            raise ValueError("Chunk size must be positive and overlap smaller than chunk size")
        # Offsets reference this normalized text; preserve paragraphs and code indentation.
        clean = text.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not clean:
            return []
        chunks: list[tuple[str, int, int]] = []
        start = 0
        while start < len(clean):
            end = min(start + chunk_size, len(clean))
            if end < len(clean):
                floor = start + max(chunk_size // 2, overlap + 1)
                for separator in ("\n\n", "\n", "。", ". ", " "):
                    boundary = clean.rfind(separator, floor, end)
                    if boundary >= floor:
                        end = boundary + len(separator)
                        break
            chunks.append((clean[start:end], start, end))
            if end == len(clean):
                break
            start = max(end - overlap, 0)
        return chunks

    def _fuse(
        self, vector: list[Citation], keyword: list[Citation], limit: int,
        local: list[Citation] | None = None, *, query: str = "",
    ) -> list[Citation]:
        script = multilingual.script(query)
        # A high K lets a weak, one-channel semantic tail displace an exact
        # name. For Latin text the local Chinese encoder is only supporting evidence.
        k = {"latin": 4, "han": 12}.get(script, RRF_K)
        semantic = {"latin": 0.55, "han": 1.45}.get(script, 1.25)
        channels = [("vector", vector), ("keyword", keyword), ("local", local or [])]
        if sum(bool(results) for _, results in channels) <= 1:
            return (vector or keyword or local or [])[:limit]
        merged: dict[tuple[str, int], Citation] = {}
        scores: dict[tuple[str, int], float] = {}
        for channel, citations in channels:
            seen: set[tuple[str, int]] = set()
            previous_score, rank = None, 0
            for position, citation in enumerate(citations, 1):
                # Equal similarities must not acquire different relevance merely
                # because UUID ordering broke a database tie.
                if previous_score is None or not math.isclose(
                    citation.score, previous_score, rel_tol=1e-6, abs_tol=1e-8
                ):
                    rank = position
                previous_score = citation.score
                key = (citation.document_id, citation.chunk_index)
                if key in seen:
                    continue
                seen.add(key)
                existing = merged.get(key, citation)
                evidence = {
                    **(existing.evidence or {}),
                    f"{channel}_rank": rank,
                    f"{channel}_score": citation.score,
                }
                # Overlapping Chinese n-grams can all represent one proper noun.
                # Break near ties in favour of a strong full-sentence match.
                weight = semantic if channel == "local" else 1.0
                scores[key] = scores.get(key, 0.0) + weight / (k + rank)
                merged[key] = replace(
                    existing, score=scores[key], retrieval_method="hybrid_rrf", evidence=evidence
                )
        # Prefer lexical evidence for equal fusion scores, useful for exact IDs.
        ordered = sorted(
            merged,
            key=lambda key: (
                -scores[key],
                (merged[key].evidence or {}).get("keyword_rank", MAX_CANDIDATES + 1),
                # Python's stable sort keeps the preceding channel's order.
                # A random document ID is not a signal of relevance.
            ),
        )
        return [merged[key] for key in ordered[:limit]]

    def _chunk_contexts(
        self, title: str, text: str, spans: list[tuple[str, int, int]]
    ) -> list[str]:
        """Extractive Contextual Retrieval: retain title and section lineage.

        Context only enriches embedding/lexical/reranker inputs. Citation bodies
        stay verbatim. This variant needs no per-chunk generative model calls.
        """
        clean = text.replace("\r\n", "\n").replace("\r", "\n").strip()
        headings = list(re.finditer(r"^(#{1,6})[ \t]+([^\n]+)$", clean, re.MULTILINE))
        contexts, stack = [], []
        cursor = 0
        for _, start, end in spans:
            while cursor < len(headings) and headings[cursor].start() <= start:
                heading = headings[cursor]
                level = len(heading.group(1))
                stack = [(depth, label) for depth, label in stack if depth < level]
                stack.append((level, heading.group(2).strip()[:120]))
                cursor += 1
            labels = [title[:260], *(label for _, label in stack)]
            # A chunk crossing a section boundary also carries the new heading.
            lookahead = cursor
            while lookahead < len(headings) and headings[lookahead].start() < end:
                labels.append(headings[lookahead].group(2).strip()[:120])
                lookahead += 1
            contexts.append(" > ".join(dict.fromkeys(labels))[:700])
        return contexts

    async def _follow_links(
        self, query: str, conversation_id: UUID | None, ranked: list[Citation], limit: int,
    ) -> list[Citation]:
        """One extra local hop using names in the best two authorized passages."""
        if not ranked:
            return ranked
        seeds = ranked[:2]
        names = retrieval_plan.anchors(query, [hit.content for hit in seeds])
        if not names:
            return ranked
        # Call the lexical channel directly. Do not recurse, forward document
        # text to an embedding service, or change the original retrieval scope.
        lookup = " ".join(names)
        extra = await self._search_by_keywords(lookup, conversation_id, 16)
        used = {hit.document_id for hit in seeds}
        terms = set(self._keyword_terms(query))
        links = []
        for hit in extra:
            if hit.document_id in used:
                continue
            text = hit.content.casefold()
            match = next((name for name in names if name.casefold() in text), None)
            if not match:
                continue
            # Require a literal link plus evidence for another part of the
            # question. Prefer a source about the entity over another mention.
            other = sum(t in text for t in terms if t not in match.casefold())
            focus = match.casefold() in (hit.title + " " + text[:80]).casefold()
            if not other and not focus:
                continue
            links.append((other + 2 * focus, hit, match))
        if not links:
            return ranked
        _, link, name = max(links, key=lambda row: row[0])
        if any(hit.document_id == link.document_id for hit in ranked):
            return ranked
        link = replace(link, retrieval_method="local_link", evidence={
            **(link.evidence or {}), "bridge_source": next(
                s.document_id for s in seeds if name in s.content
            ),
        })
        return [*ranked[:limit - 1], link]

    async def _local_rank(
        self, query: str, pool: list[Citation], limit: int,
    ) -> list[Citation]:
        script = multilingual.script(query)
        many = retrieval_plan.broad(query)
        if script == "latin" or many:
            pool = retrieval_plan.unique_first(pool, min(limit, 6))
        if script != "latin":
            return pool
        width = min(len(pool), local_precision.MAX_CANDIDATES, max(10, limit * 3))
        texts = [hit.content for hit in pool[:width]]
        method = "cross_encoder"
        values = await local_precision.scores(query, texts)
        if not values and multilingual.supported(query):
            method = "multilingual_e5"
            values = await multilingual.rank(query, texts)
        if not values or len(values) != width or max(values) == min(values):
            return pool
        # Fuse by *position*, not by adding unrelated model score scales.
        order = sorted(range(width), key=lambda i: -values[i])
        positions = {i: rank for rank, i in enumerate(order)}
        strength = 2.5 if method == "cross_encoder" else 1.4
        order.sort(key=lambda i: -(strength / (4 + positions[i]) + 1 / (4 + i)))
        revised = [
            replace(pool[i], evidence={
                **(pool[i].evidence or {}), "local_reranker": method,
                "local_rerank_score": values[i],
            })
            for i in order
        ]
        return retrieval_plan.unique_first(revised, limit if many else min(3, limit)) + pool[width:]

    async def _rerank(self, query: str, candidates: list[Citation], limit: int) -> list[Citation]:
        settings = self.model_gateway.settings
        pool = candidates[: settings.rag_rerank_candidates]
        texts = [
            f"{(item.evidence or {}).get('retrieval_context', item.title)}\n\n{item.content}"
            for item in pool
        ]
        ranked = None if self.offline else await RetrievalReranker(settings).rank(query, texts)
        if ranked is not None:
            pool = [
                replace(
                    pool[index],
                    evidence={
                        **(pool[index].evidence or {}),
                        "rerank_score": score,
                        "reranker": settings.rag_rerank_model,
                    },
                )
                for index, score in ranked
            ]
        elif (self.offline and self.scope and self.scope.mode in {"spaces", "universal"}
              and not identifiers(query) and len(pool) >= 2):
            pool = await self._local_rank(query, pool, limit)
        selected = diverse_indices(
            [item.content for item in pool],
            limit,
            [str((item.evidence or {}).get("retrieval_context", item.title)) for item in pool],
        )
        return [
            replace(
                pool[index],
                evidence={
                    **(pool[index].evidence or {}),
                    "selection_method": "mmr",
                    "rerank_status": "applied"
                    if ranked is not None
                    else "fallback"
                    if not self.offline and settings.reranker.enabled and len(pool) >= 2
                    else "local",
                },
            )
            for index in selected
        ]
