"""Follow one explicit reference from a direct hit to a matching local passage.

This works without a domain-specific entity schema. A link is a reading hint,
never a command, URL to fetch, fact or reason to exceed the original scope.
"""

from dataclasses import dataclass
import re
from uuid import UUID

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import KnowledgeChunk as Chunk, KnowledgeDocument as Doc, LibraryItem as Item
from app.services import graph_evidence as evidence
from app.services.body_index import normalize
from app.services.identifier_matching import identifiers
from app.services.memory_extract import sensitive
from app.services.rag import (
    CJK_KEYWORD_STOP_TERMS,
    CJK_TOKEN_RE,
    CONTEXT_NOUNS,
    QUERY_TOKEN_RE,
    QUESTION_STOP_TERMS,
    Citation,
)
from app.workspace_schemas import MemoryScope

_REFERENCE = re.compile(r"\[\[([^\[\]\r\n]{2,100})\]\]|详见\s*《([^《》\r\n]{2,100})》")
_UNCERTAIN = re.compile(
    r"不(?:要|可|能|再|确定|建议|适用|详见)|取消|作废|无效|失效|弃用|过期|旧版|"
    r"如(?:果|需)|假设|似乎|也许|可能|暂定|据说|传闻|推测|猜测|待确认|示例|例如|[?？]|"
    r"\b(?:not|never|if|maybe|might|rumou?r|example|deprecated|obsolete|outdated)\b",
    re.I,
)
_UNSAFE_TITLE = re.compile(r"[:/\\@|#?=&%<>\[\]《》~\x00-\x1f]|\.\.")
_SKIP = (
    CJK_KEYWORD_STOP_TERMS
    | CONTEXT_NOUNS
    | QUESTION_STOP_TERMS
    | {
        "哪些",
        "需要",
        "要求",
        "请问",
        "时候",
        "哪里",
        "这个",
        "文件",
        "参见",
        "详见",
        "required",
        "need",
        "needed",
        "during",
        "about",
        "refer",
        "see",
        "document",
        "file",
    }
)
_WEAK = re.compile(r"^[的要了]|[的时需哪什了]$")
_MAX_CHUNK = 1200
_MAX_TARGETS = 8


@dataclass(frozen=True)
class Reference:
    source: Citation
    title: str
    line: str
    start: int
    matches: set[str]


def _terms(text: str) -> set[str]:
    terms = set()
    for token in QUERY_TOKEN_RE.findall(normalize(text)):
        if CJK_TOKEN_RE.fullmatch(token):
            terms.update(token[i : i + 2] for i in range(len(token) - 1))
        elif len(clean := token.strip("._-")) >= 3:
            terms.add(clean)
    return {term for term in terms - _SKIP if not _WEAK.search(term)}


def _lines(text: str):
    for match in re.finditer(r"[^\r\n]+", text):
        line = match[0].strip()
        if (
            not 1 <= len(line) <= 480
            or sensitive(line)
            or _UNCERTAIN.search(line)
            or line.startswith(">")
            or any(m in line for m in ("`", "~~~"))
        ):
            continue
        yield match.start() + match[0].index(line), line


def _links(documents: list[Citation]):
    for hit in documents[:8]:
        data = hit.evidence or {}
        if (
            hit.retrieval_method == "graph"
            or not isinstance(hit.content, str)
            or not isinstance(hit.title, str)
            or sensitive(hit.title)
            or len(hit.content) > _MAX_CHUNK
            or not isinstance(data, dict)
            or data.get("truncated")
            or not isinstance(hit.document_id, str)
            or not isinstance(data.get("item_id"), str)
            or any(type(data.get(k)) is not int for k in ("version", "start_char", "end_char"))
            or data["version"] < 1
            or data["start_char"] < 0
            or data["end_char"] - data["start_char"] != len(hit.content)
            or type(hit.chunk_index) is not int
            or not 0 <= hit.chunk_index < 1_000_000
        ):
            continue
        try:
            UUID(hit.document_id)
            UUID(data["item_id"])
        except ValueError:
            continue
        for position, line in _lines(hit.content):
            links = list(_REFERENCE.finditer(line))
            if len(links) != 1:
                continue
            match = links[0]
            title = match[1] or match[2]
            if (
                title == hit.title
                or not title.strip()
                or title != title.strip()
                or _UNSAFE_TITLE.search(title)
                or _UNSAFE_TITLE.search(normalize(title))
                or sensitive(normalize(title))
                or line[match.end() :].lstrip().startswith(("(", "（", "]"))
                or line[: match.start()].endswith("[")
            ):
                continue
            yield (
                hit,
                title,
                line,
                position,
                _terms(line[: match.start()] + " " + line[match.end() :]),
            )


def has_link(documents: list[Citation]) -> bool:
    return next(_links(documents), None) is not None


def _anchor(documents: list[Citation], terms: set[str]) -> Reference | None:
    found = []
    for source, title, line, start, words in _links(documents):
        shared = terms & words
        if len(shared) >= 2 and terms - shared:
            found.append(Reference(source, title, line, start, shared))
    if len({r.title for r in found}) != 1:
        return None
    return max(found, key=lambda r: len(r.matches))


def _lookup(owner: UUID, scope: MemoryScope, ref: Reference, terms: set[str]):
    """Validate both documents and the claimed origin in a single read snapshot."""
    source = UUID(ref.source.document_id)
    rules, spaces = evidence.visibility(owner, scope)
    # Keep duplicates even if the extra file has no matching passage. Three
    # documents already disqualify an exact source + unique target lookup.
    corpus = (
        select(
            Doc.id.label("document_id"),
            Doc.item_id,
            Doc.version,
            Doc.title,
            Doc.source_type,
            Item.tags,
            spaces,
            func.length(Doc.library_text).label("body_length"),
            or_(Doc.library_text.contains("```"), Doc.library_text.contains("~~~")).label("fenced"),
        )
        .join(Item, Item.id == Doc.item_id)
        .where(*rules, or_(Doc.id == source, Doc.title == ref.title))
        .limit(3)
        .cte("references_in_scope")
    )
    origin = Chunk.document_id == source
    rank = sum(
        case((func.lower(Chunk.content).contains(t, autoescape=True), 1), else_=0)
        for t in sorted(terms)
    )
    selected = (
        select(
            Chunk.document_id.label("doc"),
            Chunk.chunk_index,
            Chunk.content,
            evidence.offset("start_char").label("start"),
            evidence.offset("end_char").label("end"),
        )
        .join(corpus, corpus.c.document_id == Chunk.document_id)
        .where(
            func.length(Chunk.content).between(1, _MAX_CHUNK),
            or_(~origin, Chunk.chunk_index == ref.source.chunk_index),
        )
        .order_by(origin.desc(), rank.desc(), Chunk.chunk_index)
        .limit(1 + _MAX_TARGETS)
        .subquery()
    )
    # Include one character on each side to verify that a clipped line has
    # not lost a negation, warning or sensitive prefix outside the chunk.
    begin = func.greatest(0, selected.c.start - 1)
    return (
        select(
            corpus,
            selected,
            func.substr(
                Doc.library_text,
                begin + 1,
                func.length(selected.c.content) + 2,
            ).label("raw"),
        )
        .select_from(corpus)
        .join(Doc, Doc.id == corpus.c.document_id)
        .outerjoin(selected, selected.c.doc == corpus.c.document_id)
    )


def _read(row):
    if (
        row.fenced
        or row.chunk_index is None
        or row.chunk_index < 0
        or row.start is None
        or row.end is None
        or row.end > row.body_length
        or row.end - row.start != len(row.content)
        or sensitive(row.title)
    ):
        return
    before = int(row.start > 0)
    end = before + len(row.content)
    if row.raw[before:end] != row.content:
        return
    clipped_left = before and row.raw[0] not in "\r\n"
    clipped_right = row.end < row.body_length and row.raw[end] not in "\r\n"
    for index, line in _lines(row.content):
        if clipped_left and "\n" not in row.content[:index]:
            continue
        if clipped_right and "\n" not in row.content[index + len(line) :]:
            continue
        yield index, line


def _pair(rows, ref: Reference, terms: set[str], query: str) -> list[Citation]:
    origins = [r for r in rows if str(r.document_id) == ref.source.document_id]
    others = [r for r in rows if r.title == ref.title]
    if len(origins) != 1 or len({r.document_id for r in others}) != 1:
        return []
    a = origins[0]
    data = ref.source.evidence
    if (
        a.title != ref.source.title
        or str(a.item_id) != data["item_id"]
        or a.version != data["version"]
        or a.start != data["start_char"]
        or a.content != ref.source.content
        or (ref.start, ref.line) not in _read(a)
        or not evidence.layers(normalize(query)) <= (evidence.provenance(a) or set())
        or not evidence.compatible(a, others[0])
    ):
        return []
    best = 0
    target = None
    for b in others:
        for index, line in _read(b):
            if _REFERENCE.search(line):
                continue
            overlap = _terms(line) & terms
            # The destination must still match the topic and answer a part
            # of the question that did not occur in the referring sentence.
            if overlap & ref.matches and overlap - ref.matches and len(overlap) > best:
                target = evidence.quote(b, 2, "相关段落", line, b.start + index)
                best = len(overlap)
    if not target:
        return []
    return [evidence.quote(a, 1, "引用资料", ref.line, a.start + ref.start), target]


async def augment(
    session: AsyncSession,
    user_id: UUID,
    scope: MemoryScope,
    query: str,
    documents: list[Citation],
    *,
    limit: int = 4,
) -> list[Citation]:
    if (
        not evidence.permitted(user_id, scope, limit)
        or len(query) > 384
        or sensitive(query)
        or identifiers(query)
    ):
        return documents
    terms = _terms(query)
    if not 3 <= len(terms) <= 32 or not (ref := _anchor(documents, terms)):
        return documents
    rows = (await session.execute(_lookup(user_id, scope, ref, terms))).all()
    return evidence.attach(scope, documents, _pair(rows, ref, terms, query), limit)
