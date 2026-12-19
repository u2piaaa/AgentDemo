"""Aggregate the active owner's current documents first, then resolve exact evidence."""

from collections import defaultdict
from contextlib import asynccontextmanager
import re
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Numeric, case, func, select, text, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    BodyIndex,
    BodyLink as Edge,
    BodyTerm as Term,
    KnowledgeDocument as Doc,
    LibraryItem as Item,
    MemorySpace,
)
from app.services.body_index import eligibility, indexed, normalize, progress, scoped
from app.services.library import require_spaces
from app.services.memory_extract import sensitive

NODE_LIMIT = 90
EDGE_LIMIT = 150
EXAMPLES = 3
MARGIN = 64
# A repeated token in one long file cannot displace a named entity sourced in many.
WEIGHTS = {
    "house": 2.6,
    "region": 2.2,
    "person": 1.7,
    "event": 2.0,
    "object": 1.65,
    "culture": 1.9,
    "group": 1.5,
    "place": 1.8,
    "topic": 0.38,
}


async def tags(db, owner, space):
    rows = (
        select(func.jsonb_array_elements_text(Item.tags).label("tag"))
        .select_from(Doc)
        .join(Item, Item.id == Doc.item_id)
        .where(*eligibility(owner, space))
    ).subquery()
    labels = await db.scalars(
        select(rows.c.tag).group_by(rows.c.tag).order_by(func.count().desc(), rows.c.tag).limit(160)
    )
    return [label for label in labels if not sensitive(label)]


def term_ranks(corpus):
    weight = case(WEIGHTS, value=func.min(Term.kind), else_=1.0)
    # Saturate within-file mentions and give broad, repeated coverage priority.
    # Parallel float sums can differ in the low bits. Quantize before LIMIT so
    # identical evidence ties are broken by the same node ID across requests.
    raw = (func.count() * 2.0 + func.sum(func.ln(1 + func.least(Term.mentions, 24)))) * weight
    points = raw.cast(Numeric(26, 6))
    return (
        select(
            Term.node.label("id"),
            func.min(Term.label).label("label"),
            func.min(Term.kind).label("kind"),
            func.count().label("documents"),
            func.sum(Term.mentions).label("mentions"),
            points.label("score"),
        )
        .select_from(Term)
        .join(corpus, Term.document_id == corpus.c.doc)
        .group_by(Term.node)
        .order_by(points.desc(), Term.node)
    )


def edge_ranks(corpus):
    return (
        select(
            Edge.left_node.label("left"),
            Edge.right_node.label("right"),
            Edge.predicate,
            Edge.inferred,
            func.count().label("documents"),
        )
        .select_from(Edge)
        .join(corpus, Edge.document_id == corpus.c.doc)
        .group_by(Edge.left_node, Edge.right_node, Edge.predicate, Edge.inferred)
    )


def balance_scripts(rows):
    """Keep both naming systems visible without assuming two labels are aliases."""
    leaders = defaultdict(list)
    for row in rows:
        row["score"] = float(row["score"])
        han = bool(re.search(r"[\u3400-\u9fff]", row["label"]))
        if len(leaders[han]) < 5 and row["documents"] >= 3:
            leaders[han].append(row["score"])
    if len(leaders[True]) == len(leaders[False]) == 5:
        # The third score resists a single extremely common place or person.
        # Bound the boost so a small secondary collection cannot dominate.
        peak = max(values[2] for values in leaders.values())
        for row in rows:
            han = bool(re.search(r"[\u3400-\u9fff]", row["label"]))
            row["score"] *= min(4, peak / leaders[han][2])
        rows.sort(key=lambda row: (-row["score"], row["id"]))
    return rows


def _node_name(node):
    """Search the normalized name only, excluding the category before the first colon."""
    return func.substr(node, func.strpos(node, ":") + 1)


async def choose(db, corpus, query: str, focus: str, kind: str, target: str):
    ranking = term_ranks(corpus)
    statement = ranking
    if focus:
        statement = ranking.where(Term.node == focus)
    elif kind:
        statement = ranking.where(Term.kind == kind)
    if query and not focus:
        stem = _node_name(Term.node)
        # Apply exactness before truncation. Popular longer names must never hide a direct match.
        statement = (
            statement.where(stem.contains(query, autoescape=True))
            .order_by(None)
            .order_by(
                case((stem == query, 0), else_=1), ranking.selected_columns.score.desc(), Term.node
            )
        )
    top = NODE_LIMIT + 1 if focus or query else NODE_LIMIT * 6
    found = [dict(row) for row in (await db.execute(statement.limit(top))).mappings()]
    if not (focus or query):
        balance_scripts(found)
    if not found:
        return [], [], False
    # Reserve space for endpoints outside the cloud's most common terms.
    initial = found[: 1 if focus else (40 if query else 68)]
    chosen = {row["id"]: None for row in initial}
    edges = edge_ranks(corpus)
    coverage = [func.count().desc(), Edge.left_node, Edge.right_node, Edge.predicate]
    order = [Edge.inferred, *coverage]
    left, right = Edge.left_node.in_(list(chosen)), Edge.right_node.in_(list(chosen))
    if focus and kind:
        # Keep the focal node. Only the opposite endpoint must have the chosen type.
        left &= Edge.right_node.startswith(kind + ":")
        right &= Edge.left_node.startswith(kind + ":")
    if not (query or focus or kind):
        # For the overview, first try to connect the high-scoring head terms.
        order.insert(1, case((left & right, 0), else_=1))
    # Give substantive statements precedence over corresponding names, then
    # collect proximity hints. The reader also has a dedicated translation link.
    order.insert(1, Edge.predicate == "文中对译")
    if focus:
        # A common relation can fill the entire SQL window and leave no way to
        # discover a rarer one. Take the best of each predicate/neighbor kind
        # before second examples, within the same evidence tier. Rank before
        # truncating, with document coverage and stable keys breaking ties.
        neighbor = case((Edge.left_node == focus, Edge.right_node), else_=Edge.left_node)
        occurrence = func.row_number().over(
            partition_by=[Edge.inferred, Edge.predicate, func.split_part(neighbor, ":", 1)],
            order_by=coverage,
        )
        order.insert(2, occurrence)
        if target:
            # Match the *opposite* endpoint in either direction while the
            # owner, version and source restrictions still apply, before both
            # caps. An exact hit survives even if it is only a proximity hint.
            stem = _node_name(neighbor)
            edges = edges.where(stem.contains(target, autoescape=True))
            order.insert(0, case((stem == target, 0), else_=1))
    links = (
        (await db.execute(edges.where(left | right).order_by(*order).limit(EDGE_LIMIT * 2)))
        .mappings()
        .all()
    )
    limited = len(found) > NODE_LIMIT
    for e in links:
        if len(chosen) >= NODE_LIMIT:
            break
        if len(chosen | {e["left"]: None, e["right"]: None}) <= NODE_LIMIT:
            chosen[e["left"]] = chosen[e["right"]] = None
    for row in found:
        if len(chosen) >= NODE_LIMIT:
            break
        chosen[row["id"]] = None
    nodes = {r["id"]: dict(r) for r in found if r["id"] in chosen}
    more = set(chosen) - set(nodes)
    if more:
        rows = (await db.execute(ranking.where(Term.node.in_(list(more))))).mappings()
        nodes.update((r["id"], dict(r)) for r in rows)
    selected = []
    for row in links:
        if row["left"] not in nodes or row["right"] not in nodes or len(selected) == EDGE_LIMIT:
            limited = True
            continue
        selected.append(dict(row))
    roots = {r["id"] for r in found}
    needle = target if focus else query
    for row in nodes.values():
        row["matched"] = row["id"] in roots
        row["exact"] = bool(needle and row["id"] != focus and row["id"].partition(":")[2] == needle)
        row["score"] = round(float(row["score"]), 3)
    return [nodes[k] for k in chosen if k in nodes], selected, limited


def window(row):
    """Return exact Python/Unicode offsets; trim adjacent lines to avoid leaking hidden text."""
    initial = max(0, row.start_char - MARGIN)
    start = row.start_char - initial
    stop = row.end_char - initial
    excerpt = row.piece
    if not 0 <= start < stop <= len(excerpt):
        return None
    a = max(excerpt.rfind("\n", 0, start), excerpt.rfind("\r", 0, start)) + 1
    b = min(
        [j for j in (excerpt.find("\n", stop), excerpt.find("\r", stop), len(excerpt)) if j >= 0]
    )
    if sensitive(excerpt[a:b]):
        a, b = start, stop
    quoted = excerpt[a:b]
    if not quoted or sensitive(quoted) or sensitive(row.title):
        return None
    return {
        "item_id": str(row.item_id),
        "title": row.title,
        "version": row.version,
        "excerpt": quoted,
        "start": a + initial,
        "end": b + initial,
        "tags": [t for t in row.tags if not sensitive(t)],
    }


async def evidence(db, corpus, targets, *, edge=False):
    result = defaultdict(list)
    if not targets:
        return result
    model = Edge if edge else Term
    keys = [Edge.left_node, Edge.right_node, Edge.predicate] if edge else [Term.node]
    match = tuple_(*keys).in_(targets) if edge else Term.node.in_(targets)
    # Limit source snippets in SQL. The server never sends the other documents or raw offsets
    # for a different space, hidden revision or unselected tag.
    order = [model.end_char - model.start_char] if edge else [Term.mentions.desc()]
    ranked = (
        select(
            *keys,
            model.document_id,
            model.start_char,
            model.end_char,
            func.row_number()
            .over(partition_by=keys, order_by=[*order, model.document_id])
            .label("rn"),
        )
        .select_from(model)
        .join(corpus, model.document_id == corpus.c.doc)
        .where(match)
    ).subquery()
    start = func.greatest(ranked.c.start_char - MARGIN, 0)
    stmt = (
        select(
            *[ranked.c[k.key] for k in keys],
            ranked.c.start_char,
            ranked.c.end_char,
            Item.id.label("item_id"),
            Doc.title,
            Doc.version,
            Item.tags,
            ranked.c.rn,
            func.substr(Doc.library_text, start + 1, ranked.c.end_char - start + MARGIN).label(
                "piece"
            ),
        )
        .select_from(ranked)
        .join(Doc, Doc.id == ranked.c.document_id)
        .join(Item, Item.id == Doc.item_id)
        .where(ranked.c.rn <= EXAMPLES)
        .order_by(ranked.c.rn, ranked.c.document_id)
    )
    for row in await db.execute(stmt):
        value = window(row)
        if value:
            key = (row.left_node, row.right_node, row.predicate) if edge else row.node
            result[key].append(value)
    return result


@asynccontextmanager
async def projection_plan(db: AsyncSession):
    """Keep account-, tag- and name-specific row estimates on repeated map reads."""
    # A generic plan cannot see which endpoints dominate a large collection.
    # Respect an explicit DBA choice. On failure the savepoint also rolls back
    # the local setting before control returns to the caller.
    if await db.scalar(text("SHOW plan_cache_mode")) != "auto":
        yield
        return
    async with db.begin_nested():
        await db.execute(text("SET LOCAL plan_cache_mode = force_custom_plan"))
        yield
        await db.execute(text("SET LOCAL plan_cache_mode = auto"))


async def _source(db, owner, space, tag, item_id, item_version):
    """Resolve an accessible current revision before disclosing even its indexing status."""
    statement = (
        select(
            Doc.id,
            Doc.item_id,
            Doc.version,
            Doc.title,
            Doc.updated_at,
            Item.tags,
            BodyIndex.redacted,
        )
        .select_from(Doc)
        .join(Item, Item.id == Doc.item_id)
        .outerjoin(BodyIndex, indexed())
        .where(*eligibility(owner, space, tag), Item.id == item_id, Doc.version == item_version)
    )
    if space:
        statement = statement.where(
            select(MemorySpace.id)
            .where(MemorySpace.id == space, MemorySpace.user_id == owner)
            .exists()
        )
    row = (await db.execute(statement)).one_or_none()
    if row is None or sensitive(row.title):
        raise HTTPException(404, "当前范围内找不到这份资料或版本")
    if row.redacted is None:
        raise HTTPException(409, "这份资料的正文索引尚未就绪，请返回后更新索引。")
    return row


async def body_map(
    db: AsyncSession,
    owner: UUID,
    space: UUID | None,
    tag: str = "",
    query: str = "",
    focus: str = "",
    kind: str = "",
    *,
    neighbor: str = "",
    item_id: UUID | None = None,
    item_version: int | None = None,
):
    if (item_id is not None or item_version is not None) and (
        not isinstance(item_id, UUID)
        or type(item_version) is not int
        or not 1 <= item_version <= 2_147_483_647
    ):
        raise HTTPException(422, "请同时指定资料和有效的版本号")
    if item_id is None:
        await require_spaces(db, owner, [space] if space else [])
    async with projection_plan(db):
        corpus = scoped(owner, space, tag)
        if item_id is None:
            status = await progress(db, owner, space, tag)
            status["tags"] = await tags(db, owner, space)
        else:
            source = await _source(db, owner, space, tag, item_id, item_version)
            corpus = corpus.where(
                Item.id == item_id,
                Doc.id == source.id,
                Doc.version == item_version,
                Doc.updated_at == source.updated_at,
            )
            status = {
                "total": 1,
                "ready": 1,
                "redacted": int(source.redacted),
                "tags": [tag] if tag and not sensitive(tag) else [],
                "source": {
                    "item_id": str(source.item_id),
                    "version": source.version,
                    "title": source.title,
                },
            }
        result = await _project(
            db, corpus.subquery(), status, query, focus, kind, normalize(neighbor)
        )
        # Separate ranking and excerpt queries must not outlive a revision, scope or index change.
        if item_id is not None and source != await _source(
            db, owner, space, tag, item_id, item_version
        ):
            raise HTTPException(404, "当前范围内找不到这份资料或版本")
        return result


async def _project(db: AsyncSession, corpus, status, query, focus, kind, target):
    result = {**status, "nodes": [], "edges": [], "limited": False}
    if not status["ready"]:
        return result
    nodes, edges, limited = await choose(db, corpus, normalize(query), focus, kind, target)
    sources = await evidence(db, corpus, [n["id"] for n in nodes])
    typed = {normalize(n["label"]) for n in nodes if n["kind"] != "topic" and sources[n["id"]]}
    visible = {
        row["id"]
        for row in nodes
        if sources[row["id"]]
        and (row["id"] == focus or row["kind"] != "topic" or normalize(row["label"]) not in typed)
    }
    hits = [(row["left"], row["right"], row["predicate"]) for row in edges]
    refs = await evidence(db, corpus, hits, edge=True)
    result["nodes"] = [
        dict(row, evidence=sources[row["id"]]) for row in nodes if row["id"] in visible
    ]
    # A pair can have several distinct relationships but only needs a proximity
    # hint when the selected sources have no visible statement for that pair.
    available = [
        dict(row, evidence=refs[key])
        for row, key in zip(edges, hits, strict=True)
        if refs[key] and row["left"] in visible and row["right"] in visible
    ]
    explicit = {frozenset((e["left"], e["right"])) for e in available if not e["inferred"]}
    result["edges"] = [
        e
        for e in available
        if not e["inferred"] or frozenset((e["left"], e["right"])) not in explicit
    ]
    if focus and target:
        # If redaction hides the only edge, a matching label by itself is
        # not evidence of a direct connection.
        connected = {node for e in result["edges"] for node in (e["left"], e["right"])}
        result["nodes"] = [n for n in result["nodes"] if n["id"] == focus or n["id"] in connected]
    result["limited"] = limited
    return result
