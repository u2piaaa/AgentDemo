"""Local, resumable extraction. Keep only text positions, never copies of passages."""

import asyncio
from collections import deque
import re
import unicodedata
from uuid import UUID

from sqlalchemy import and_, delete, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BodyIndex, BodyLink, BodyTerm
from app.models import KnowledgeDocument as Doc, LibraryItem as Item, SpaceLink
from app.services.body_relations import extract_relations
from app.services.body_terms import extract_terms
from app.services.library import require_spaces
from app.services.memory_extract import sensitive

# Bump this whenever extraction rules change. Old rows are invisible until their
# documents have been atomically reprocessed, independently of the DB revision.
ALGORITHM = 10
KINDS = {"house", "person", "place", "region", "event", "culture", "object", "group", "topic"}
BATCH_DOCS = 160
BATCH_CHARS = 640_000
CO_MENTION = "同段出现"
MAX_CONTEXT_PAIRS = 28


def normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def safe_text(body: str) -> tuple[str, bool]:
    # Recognize a whole fenced block before the sensitive-line check can
    # remove its delimiters. A shorter or different fence cannot close it.
    blocked = False
    fence = ""
    depth = 0
    marker = re.compile(r"([> \t]*)((?:[-+*]|\d{1,9}[.)])[ \t]+)?(`{3,}|~{3,})")

    def inspect(m):
        nonlocal blocked, fence, depth
        line = m[0]
        found = marker.match(line) if "```" in line or "~~~" in line else None
        if fence:
            if (
                found
                and found[1].count(">") == depth
                and not found[2]
                and found[3].startswith(fence)
                and not line[found.end() :].strip()
            ):
                fence = ""
        elif found:
            depth = found[1].count(">")
            fence = found[3]
        elif not sensitive(line):
            return line
        blocked = True
        # Retain the actual CR/LF boundaries and Python character offsets.
        # A long redacted line should not become a million empty lines.
        return "\0" * len(line)

    result = re.sub(r"[^\r\n]+", inspect, body)
    return result, blocked


def analyze(title: str, body: str):
    if sensitive(title):
        return [], [], True
    text, filtered = safe_text(body)
    terms = extract_terms(title, text)
    claims = extract_relations(title, text, terms)
    # A typed claim can supply a complete place-qualified name that the
    # tokenizer alone could not disambiguate. Recount that literal spelling
    # in this article only. Do not infer any additional claims from it.
    branches = frozenset(
        row[side]
        for row in claims
        for side in ("left", "right")
        if row[side + "_kind"] == "house" and row[side].endswith("家族") and "的" in row[side]
    )
    if branches:
        terms = extract_terms(title, text, branches=branches)
    nodes: dict[str, dict] = {}
    links: dict[tuple, dict] = {}

    def mention(label, kind, start, end, count=1):
        if not (kind in KINDS and 1 < len(label) <= 108 and 0 <= start < end <= len(text)):
            return None
        if text[start:end] != label or sensitive(label) or "\n" in label:
            return None
        value = normalize(label)
        key = f"{kind}:{value}"
        if len(key) > 144 or not value:
            return None
        node = nodes.setdefault(
            key,
            {
                "node": key,
                "label": label,
                "kind": kind,
                "mentions": 1,
                "start_char": start,
                "end_char": end,
            },
        )
        node["mentions"] = max(count, node["mentions"])
        return key

    for term in terms[:36]:
        mention(term["label"], term["kind"], term["start"], term["end"], term["count"])

    explicit = set()
    descriptions = set()
    for r in claims[:40]:
        start, end = r["start"], r["end"]
        predicate = r["predicate"]
        if not (0 <= start < end <= len(text) and end - start <= 480 and 0 < len(predicate) <= 40):
            continue
        clause = text[start:end]
        if sensitive(clause) or body[start:end] != clause or predicate == CO_MENTION:
            continue
        # A label can occur inside the subject ("Silver House ... silver").
        # For a literal description the extractor pins the actual value span.
        literal = predicate in ("家徽", "族语")
        at = r.get("right_start")
        if literal:
            value = r["right"]
            if (
                type(at) is not int
                or not start <= at < at + len(value) <= end
                or text[at : at + len(value)] != value
                or r["left_kind"] != "house"
                or r["right_kind"] != ("object" if predicate == "家徽" else "culture")
                or r["left"] not in text[start:at]
            ):
                continue
        pair = []
        for side in ("left", "right"):
            word = r[side]
            pos = at if literal and side == "right" else text.find(word, start, end)
            key = mention(word, r[side + "_kind"], pos, pos + len(word))
            if key:
                pair.append(key)
        if len(pair) != 2 or pair[0] == pair[1]:
            continue
        left, right = pair
        links.setdefault(
            (left, right, predicate),
            {
                "left_node": left,
                "right_node": right,
                "predicate": predicate,
                "start_char": start,
                "end_char": end,
                "inferred": False,
            },
        )
        explicit.add(tuple(sorted(pair)))
        if literal and nodes[right]["start_char"] == at:
            # The words on an emblem or in a motto do not connect it to
            # every nearby person. Keep the explicit link to its subject.
            descriptions.add(right)

    # Prefer an identified entity to the same unclassified word. Preserve the
    # occurrence count and do not collapse names shared by two specific kinds.
    for key in list(nodes):
        if key.startswith("topic:"):
            continue
        generic = nodes.pop("topic:" + key.partition(":")[2], None)
        if generic:
            nodes[key]["mentions"] = max(nodes[key]["mentions"], generic["mentions"])

    # A nearby mention never becomes an assertion, even in a two-node graph.
    # A literal paragraph break, sensitive line or overlap disqualifies the pair.
    window: deque[dict] = deque()
    contexts = {}
    for current in sorted(nodes.values(), key=lambda t: t["start_char"]):
        if current["kind"] == "topic" or current["node"] in descriptions:
            continue
        end = current["end_char"]
        while window and end - window[0]["start_char"] > 160:
            window.popleft()
        for old in reversed(window):
            start = old["start_char"]
            if old["end_char"] > current["start_char"]:
                continue
            if "\n" in text[start:end] or "\r" in text[start:end]:
                break
            a, b = sorted((current["node"], old["node"]))
            if (a, b) in explicit or a.split(":", 1)[1] == b.split(":", 1)[1]:
                continue
            contexts[(a, b)] = (end - start, start, end)
        window.append(current)
    for (a, b), (_, start, end) in sorted(contexts.items(), key=lambda p: p[1])[:MAX_CONTEXT_PAIRS]:
        links[(a, b, CO_MENTION)] = {
            "left_node": a,
            "right_node": b,
            "predicate": CO_MENTION,
            "start_char": start,
            "end_char": end,
            "inferred": True,
        }
    return list(nodes.values()), list(links.values()), filtered


def eligibility(owner: UUID, space: UUID | None, tag: str = ""):
    rules = [
        Doc.user_id == owner,
        Item.user_id == owner,
        Item.kind == "document",
        Doc.status == "indexed",
        Doc.version == Item.version,
        Doc.library_text.is_not(None),
    ]
    if space:
        rules.append(
            Item.id.in_(
                select(SpaceLink.item_id).where(
                    SpaceLink.space_id == space,
                    SpaceLink.decision != "excluded",
                )
            )
        )
    if tag:
        rules.append(Item.tags.contains([tag]))
    return rules


def indexed():
    return and_(
        BodyIndex.document_id == Doc.id,
        BodyIndex.source_time == Doc.updated_at,
        BodyIndex.algorithm == ALGORITHM,
    )


def scoped(owner, space, tag=""):
    return (
        select(Doc.id.label("doc"))
        .join(Item, Item.id == Doc.item_id)
        .join(BodyIndex, indexed())
        .where(*eligibility(owner, space, tag))
    )


async def progress(db: AsyncSession, owner: UUID, space: UUID | None, tag: str = ""):
    total, ready, redacted = (
        await db.execute(
            select(
                func.count(),
                func.count(BodyIndex.document_id),
                func.count().filter(BodyIndex.redacted),
            )
            .select_from(Doc)
            .join(Item, Item.id == Doc.item_id)
            .outerjoin(BodyIndex, indexed())
            .where(*eligibility(owner, space, tag))
        )
    ).one()
    return {"total": total, "ready": ready, "redacted": redacted}


def _process(rows):
    stamps, mentions, edges = [], [], []
    for doc, title, body, updated in rows:
        terms, claims, filtered = analyze(title, body)
        stamps.append(
            {
                "document_id": doc,
                "source_time": updated,
                "algorithm": ALGORITHM,
                "redacted": filtered,
            }
        )
        mentions.extend(dict(row, document_id=doc) for row in terms)
        edges.extend(dict(row, document_id=doc) for row in claims)
    return stamps, mentions, edges


async def build_batch(db: AsyncSession, owner: UUID, space: UUID | None, tag: str = ""):
    """Build at most one bounded batch on demand. Pausing never loses committed progress."""
    await require_spaces(db, owner, [space] if space else [])
    candidates = (
        await db.execute(
            select(Doc.id, func.octet_length(Doc.library_text))
            .join(Item, Item.id == Doc.item_id)
            .outerjoin(BodyIndex, indexed())
            .where(*eligibility(owner, space, tag), BodyIndex.document_id.is_(None))
            .order_by(Item.updated_at.desc(), Doc.id)
            .limit(BATCH_DOCS)
        )
    ).all()
    selected = []
    used = 0
    for doc, size in candidates:
        if selected and used + size > BATCH_CHARS:
            break
        used += size
        selected.append(doc)
    changed = await index_documents(db, eligibility(owner, space, tag), selected)
    if changed:
        await db.commit()
    return {**await progress(db, owner, space, tag), "processed": changed}


async def index_documents(db: AsyncSession, rules: list, selected: list[UUID]) -> int:
    """Lock and recheck sources. The calling operation owns the transaction."""
    if not selected:
        return 0
    rows = (
        await db.execute(
            select(Doc.id, Doc.title, Doc.library_text, Doc.updated_at)
            .join(Item, Item.id == Doc.item_id)
            .outerjoin(BodyIndex, indexed())
            .where(*rules, Doc.id.in_(selected), BodyIndex.document_id.is_(None))
            .order_by(Doc.id)
            .with_for_update(of=Doc, skip_locked=True)
        )
    ).all()
    if not rows:
        return 0
    stamps, terms, links = await asyncio.to_thread(_process, rows)
    # Race-safe across tabs: discard stale generations, insert atomically.
    await db.execute(delete(BodyIndex).where(BodyIndex.document_id.in_([r[0] for r in rows])))
    await db.execute(insert(BodyIndex), stamps)
    if terms:
        await db.execute(insert(BodyTerm), terms)
    if links:
        await db.execute(insert(BodyLink), links)
    return len(rows)
