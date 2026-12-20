"""Bounded reading links from namesake articles, separate from graph assertions."""

import asyncio
from collections import defaultdict
import re

from sqlalchemy import func, select

from app.models import BodyTerm as Term, KnowledgeDocument as Doc, LibraryItem as Item
from app.services.body_article_text import find_topics
from app.services.body_index import normalize, safe_text
from app.services.memory_extract import sensitive

_TOPICS = ("家徽", "族语", "领地", "人物", "史事", "文化", "器物")
_LIMIT = 96 * 1024
_SOURCE = r"〔[^〔〕\r\n]+〕"


def _candidates(corpus, focus):
    # Apply the title filter *before* limiting: other articles mentioning this
    # family may vastly outnumber its own entries. Keep ordinary parentheses.
    stem = func.regexp_replace(Doc.title, _SOURCE + "[[:space:]]*$", "")
    folded = func.pg_catalog.normalize(stem, "NFKC")
    canonical = func.lower(func.btrim(func.regexp_replace(folded, "[[:space:]]+", " ", "g")))
    edition = func.row_number().over(
        partition_by=(Item.tags[0].astext, func.substr(Doc.title, func.length(stem) + 1)),
        order_by=(Term.mentions.desc(), Doc.item_id),
    )
    picked = (
        select(
            Term.document_id,
            Term.label,
            Term.start_char,
            Term.end_char,
            edition.label("edition"),
            Term.mentions,
        )
        .join(corpus, corpus.c.doc == Term.document_id)
        .join(Doc, Doc.id == Term.document_id)
        .join(Item, Item.id == Doc.item_id)
        .where(Term.node == focus, Term.kind == "house", Term.mentions > 0, canonical == focus[6:])
        .order_by(edition, Term.mentions.desc(), Doc.item_id)
        .limit(6)
        .subquery()
    )
    # Fetch at most one extra code point to detect an unfinished final line.
    return (
        select(
            picked.c.label,
            picked.c.start_char,
            picked.c.end_char,
            Doc.item_id,
            Doc.title,
            Doc.version,
            Item.title.label("item_title"),
            Item.tags,
            func.substr(Doc.library_text, 1, _LIMIT + 1).label("body"),
        )
        .join(Doc, Doc.id == picked.c.document_id)
        .join(Item, Item.id == Doc.item_id)
        .order_by(picked.c.edition, picked.c.mentions.desc(), Doc.item_id)
    )


def _prepare(row, focus):
    for title in (row.title, row.item_title, row.label):
        if sensitive(title):
            return None
    for title in (row.title, row.item_title):
        if "house:" + normalize(re.sub(_SOURCE + r"\s*\Z", "", title)) != focus:
            return None
    if "house:" + normalize(row.label) != focus:
        return None
    body = row.body
    if len(body) > _LIMIT:
        if body[_LIMIT] in "\r\n":
            body = body[:_LIMIT]
        else:
            last = max(body.rfind("\n", 0, _LIMIT), body.rfind("\r", 0, _LIMIT))
            body = body[: last + 1]
    # The independent indexed mention must itself be readable in this prefix.
    a, b = row.start_char, row.end_char
    if not (0 <= a < b <= len(body) and 2 <= b - a <= 108 and body[a:b] == row.label):
        return None
    masked, _ = safe_text(body)
    if masked[a:b] != row.label:
        return None
    return body, masked


def _extract(rows, focus, citation):
    by_topic = defaultdict(dict)
    for row in rows:
        prepared = _prepare(row, focus)
        if not prepared:
            continue
        body, masked = prepared
        for topic, start, end in find_topics(masked):
            if not (
                topic in _TOPICS
                and type(start) is int
                and type(end) is int
                and 0 <= start < end <= len(body)
                and end - start <= 480
            ):
                continue
            excerpt = body[start:end]
            if excerpt != masked[start:end] or not excerpt.strip():
                continue
            evidence = citation(row, excerpt, start, end)
            if evidence:
                by_topic[topic].setdefault(row.item_id, evidence)

    passages = []
    for topic in _TOPICS:
        choices = list(by_topic[topic].values())
        if not choices:
            continue
        first = choices[0]
        passages.append({"topic": topic, "evidence": first})
        if len(choices) > 1:
            # Preserve the database's source rotation for ties. Prefer an
            # independent reading to a reprint with an identical passage.
            other = max(
                choices[1:],
                key=lambda e: (
                    normalize(e["excerpt"]) != normalize(first["excerpt"]),
                    e["tags"][:1] != first["tags"][:1],
                ),
            )
            passages.append({"topic": topic, "evidence": other})
    return passages


async def attach_passages(db, corpus, nodes, focus, citation):
    if not focus.startswith("house:"):
        return
    node = next((n for n in nodes if n["id"] == focus and n["kind"] == "house"), None)
    if not node or "house:" + normalize(node["label"]) != focus or sensitive(node["label"]):
        return
    rows = (await db.execute(_candidates(corpus, focus))).all()
    if rows and (readings := await asyncio.to_thread(_extract, rows, focus, citation)):
        node["article_passages"] = readings
