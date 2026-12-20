"""Aggregate the active owner's current documents first, then resolve exact evidence."""

from collections import defaultdict
from contextlib import asynccontextmanager
import re
import unicodedata
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import BigInteger, Numeric, and_, case, func, or_, select, text, tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import (
    BodyIndex,
    BodyLink as Edge,
    BodyTerm as Term,
    KnowledgeDocument as Doc,
    LibraryItem as Item,
    MemorySpace,
)
from app.services.body_article_passages import attach_passages
from app.services.body_index import eligibility, indexed, normalize, progress, scoped
from app.services.body_terms import classify_label
from app.services.library import require_spaces
from app.services.memory_extract import sensitive

NODE_LIMIT = 90
EDGE_LIMIT = 150
EXAMPLES = 3
MARGIN = 64
FACT_KINDS = {"家徽": ("object",), "族语": ("culture",), "驻地": ("place", "region")}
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
    return _citation(row, excerpt[a:b], a + initial, b + initial)


def _citation(row, quoted, start, end):
    if not quoted or sensitive(quoted) or sensitive(row.title):
        return None
    return {
        "item_id": str(row.item_id),
        "title": row.title,
        "version": row.version,
        "excerpt": quoted,
        "start": start,
        "end": end,
        "tags": [t for t in row.tags if not sensitive(t)],
    }


def _bounds(model, limit):
    # Reject broken offsets before substring(). Widen before subtracting so
    # even a pair of opposing int32 extremes cannot overflow the predicate.
    length = model.end_char.cast(BigInteger) - model.start_char
    return and_(model.start_char >= 0, length.between(1, limit))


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
        .where(match, _bounds(model, 480 if edge else 108))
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


_OPEN_QUOTE = {'"': '"', "'": "'", "”": "“", "’": "‘", "」": "「", "』": "『"}


def _literal(text: str, label: str, *, terminal: bool = False):
    """Match a term's spelling in one clause and retain original code-point offsets."""

    # Insignia and motto edges end at their literal or its closing quote.
    # A prior occurrence (even a case-exact one) can be part of a different field.
    def aligned(a: int, b: int) -> bool:
        return (
            not terminal or b == len(text) or (a > 0 and text[a - 1] == _OPEN_QUOTE.get(text[b:]))
        )

    find = str.rfind if terminal else str.find
    start = find(text, label)
    if start >= 0 and aligned(start, start + len(label)):
        return start, start + len(label)
    # The indexed label can come from another mention in this article. Align
    # different casing, compatibility glyphs and runs of space only on demand.
    needle = normalize(label)
    if not needle or needle not in normalize(text):
        return None
    folded = []
    positions = []
    for i, char in enumerate(text):
        for c in unicodedata.normalize("NFKC", char).casefold():
            if c.isspace():
                if folded and folded[-1] == " ":
                    continue
                c = " "
            folded.append(c)
            positions.append(i)
    index = find("".join(folded), needle)
    if index >= 0:
        a, b = positions[index], positions[index + len(needle) - 1] + 1
        if aligned(a, b) and normalize(text[a:b]) == needle:
            return a, b
    return None


def _fact(row):
    """Read the literal value and exact clause, never a neighbouring sentence."""
    quote = row.piece
    if (
        row.kind not in FACT_KINDS.get(row.predicate, ())
        or not 2 <= len(row.subject) <= 108
        or not 2 <= len(row.value) <= 108
        or not row.value.strip()
        or not row.subject.strip()
        or max(len(row.left_node), len(row.right_node)) > 144
        or row.left_node != "house:" + normalize(row.subject)
        or row.right_node != row.kind + ":" + normalize(row.value)
        or row.start_char < 0
        or not 0 < len(quote) == row.end_char - row.start_char <= 480
        or any(c in quote for c in "\0\r\n")
        or sensitive(row.subject)
        or sensitive(row.value)
    ):
        return None
    # The article's first mention can have a different case. A place
    # occurring only inside a qualified house name is not independent proof.
    subject = _literal(quote, row.subject)
    if not subject:
        return None
    text = quote[subject[1] :]
    span = _literal(text, row.value, terminal=row.predicate in ("家徽", "族语"))
    if not span and row.predicate == "驻地":
        text = quote[: subject[0]]
        span = _literal(text, row.value)
    if not span or not 2 <= span[1] - span[0] <= 108:
        return None
    proof = _citation(row, quote, row.start_char, row.end_char)
    if not proof:
        return None
    return {"predicate": row.predicate, "value": text[slice(*span)], "evidence": proof}


def _fact_rows(corpus, ids):
    """Sample different values before duplicate documents, then read only bounded snippets."""
    subject, obj = aliased(Term), aliased(Term)
    primary = func.lower(func.btrim(func.split_part(Doc.title, "〔", 1))) == func.lower(
        subject.label
    )
    length = Edge.end_char - Edge.start_char
    candidates = (
        select(
            Edge.left_node,
            Edge.predicate,
            Edge.right_node,
            Edge.document_id,
            Edge.start_char,
            Edge.end_char,
            subject.label.label("subject"),
            obj.label.label("value"),
            obj.kind,
            primary.label("main"),
            length.label("length"),
            func.row_number()
            .over(
                partition_by=[Edge.left_node, Edge.predicate, _node_name(Edge.right_node)],
                order_by=[
                    primary.desc(),
                    length,
                    Edge.document_id,
                    Edge.start_char,
                    Edge.right_node,
                ],
            )
            .label("sample"),
        )
        .select_from(Edge)
        .join(corpus, Edge.document_id == corpus.c.doc)
        .join(Doc, Doc.id == Edge.document_id)
        .join(
            subject, and_(subject.document_id == Edge.document_id, subject.node == Edge.left_node)
        )
        .join(obj, and_(obj.document_id == Edge.document_id, obj.node == Edge.right_node))
        .where(
            Edge.left_node.in_(ids),
            Edge.inferred.is_(False),
            subject.kind == "house",
            _bounds(Edge, 480),
            _bounds(subject, 108),
            _bounds(obj, 108),
            or_(
                *(
                    and_(Edge.predicate == label, obj.kind.in_(kinds))
                    for label, kinds in FACT_KINDS.items()
                )
            ),
        )
    ).subquery()
    c = candidates.c
    ranked = select(
        *c,
        func.row_number()
        .over(
            partition_by=[c.left_node, c.predicate],
            order_by=[c.sample, c.main.desc(), c.length, c.document_id, c.start_char, c.right_node],
        )
        .label("rn"),
    ).subquery()
    r = ranked.c
    return (
        select(
            *r,
            Item.id.label("item_id"),
            Doc.title,
            Doc.version,
            Item.tags,
            func.substr(Doc.library_text, r.start_char + 1, r.end_char - r.start_char).label(
                "piece"
            ),
        )
        .select_from(ranked)
        .join(Doc, Doc.id == r.document_id)
        .join(Item, Item.id == Doc.item_id)
        .where(r.rn <= 2 * EXAMPLES)
        .order_by(r.rn, r.document_id)
    )


async def _house_facts(db, corpus, nodes):
    houses = {
        n["id"]: n
        for n in nodes
        if n["kind"] == "house" and n["id"] == "house:" + normalize(n["label"])
    }
    if not houses:
        return
    grouped = defaultdict(dict)
    for row in await db.execute(_fact_rows(corpus, list(houses))):
        values = grouped[row.left_node, row.predicate]
        if len(values) < 2 and (fact := _fact(row)):
            values.setdefault(normalize(fact["value"]), fact)
    for key, node in houses.items():
        facts = []
        for predicate in FACT_KINDS:
            values = grouped[key, predicate]
            facts.extend(dict(f, alternatives=len(values) > 1) for f in values.values())
        if facts:
            node["house_facts"] = facts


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


# In a full-name lookup, a longer string can be prose glued to the name.
# Do not change its identity, counts, or graph. The cloud offers its original
# passage separately when there is little independent support for that name.
_GRAMMAR = re.compile(
    r"^(?:[如同因比向受使且但若当當给給致经經由被据據自与與非指称稱说說对對除命让讓即归歸欠此群]"
    r"|[一二三四五六七八九十百千两兩数數几幾多共]{1,6}[名位个個部支次年]?"
    r"|一半|一方|一如|[唯仅僅]一?|世仇|前朝|宗主|新?盟友|直系|[后後]代)$"
)
_ENDING = re.compile(
    r"(?:自|同|[为為]|[给給]|[说說]|[获獲]|除|比|让|讓|借|受|指|命|借助|[内內]|[后後]|"
    r"[曾正]在|以[后後]|年[来來]|[时時]代|[纪紀]元|[当當]|[来來]|希望|"
    r"[着著]|似乎|[试試][图圖]|[没沒]有|以[为為]|[应應][该該]|[可才]以|乃至|直到|"
    r"[讲講]解|[请請]求|[陈陳]述|介[绍紹]|回[忆憶]|[谈談][论論]|提及|描[写寫])$"
)
_NAME_PARTS = re.compile(r"[\u3400-\u9fff·•・]+家族")


def _group_fragments(nodes, edges, query: str) -> None:
    # Only compare names in this already authorized and visible projection.
    # Never derive a person's membership or merge primary name counts here.
    if query and not _NAME_PARTS.fullmatch(query):
        return
    independent = {side for e in edges if not e["inferred"] for side in (e["left"], e["right"])}
    houses = [
        n
        for n in nodes
        if n["kind"] == "house"
        and n["matched"]
        and _NAME_PARTS.fullmatch(n["label"])
        and any(n["label"] in ref["excerpt"] for ref in n["evidence"])
    ]
    # An independently titled qualifier may also be written without 的.
    # Only protect that literal spelling in this view. Never merge the names.
    titled = {
        n["label"]
        for n in houses
        if any(
            n["label"] in ref["excerpt"]
            and re.split(r"[\s〔【(\[（]", ref["title"].strip(), maxsplit=1)[0] == n["label"]
            for ref in n["evidence"]
        )
    }
    roots = {}
    for n in sorted(houses, key=lambda row: len(row["label"])):
        label = n["label"]
        # An unfiltered family cloud needs independent backing for a shorter
        # name. The presence of another one-off fragment is not enough.
        supported = n["id"] in independent or bool(n.get("house_facts")) or label in titled
        if query:
            if n["exact"] and normalize(label) == query:
                roots[label] = n["id"]
                continue
        elif supported or n["documents"] >= 2 or n["mentions"] >= 3:
            roots[label] = n["id"]
            continue
        if supported or n["exact"]:
            continue
        # Try the longest attested suffix first. Ignore the rest of the
        # collection: another space, edition or excluded item cannot help.
        suffix = next((label[i:] for i in range(1, len(label) - 2) if label[i:] in roots), "")
        if not suffix:
            continue
        lead = label[: -len(suffix)]
        if (
            lead.endswith(("的", "·", "•", "・"))
            or classify_label(lead) in {"region", "place"}
            or (len(lead) >= 2 and lead + "的" + suffix in titled)
        ):
            continue
        if (
            _GRAMMAR.fullmatch(lead)
            or (len(lead) > 1 and _ENDING.search(lead))
            or (
                len(lead) >= 2
                and n["mentions"] == 1
                and n["documents"] == 1
                and not any(ch in lead for ch in "·•・")
            )
        ):
            n["context_only"] = True
            n["context_for"] = roots[suffix]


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
    if kind == "house" or focus.startswith("house:"):
        await _house_facts(db, corpus, result["nodes"])
    if not focus and (query or kind == "house"):
        _group_fragments(result["nodes"], result["edges"], normalize(query))
    await attach_passages(db, corpus, result["nodes"], focus, _citation)
    result["limited"] = limited
    return result
