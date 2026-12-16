"""Scoped, time-aware selection of user evidence for the existing citation channel."""

from dataclasses import dataclass, replace
from datetime import UTC, datetime
import re
from uuid import UUID

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import MemoryFact as Fact, MemorySpace, Message
from app.services import memory_facts
from app.services.memory_extract import (
    LABELS,
    extract,
    normalize,
    preference_topic,
    project_name,
    sensitive,
)
from app.services.rag import Citation, IDENTIFIER, RagService
from app.workspace_schemas import MemoryScope

# Query expansions are concepts, not possible answers to insert into the prompt.
_INTENTS = {
    "owner": r"负责人|谁(?:来|负责|在|管|跟进|牵头|带队|接手)|谁.{0,3}负责|归谁|谁是|牵头人|负责人选|主理人|项目经理|owner|\blead\b|in charge",
    "contact": r"联系人|谁对接|找谁|联络人|联系谁|对接人|对接.{0,2}谁|contact",
    "budget": r"预算|花费|多少钱|多少[万亿块钱]|经费|费用|资金|成本|金额|开销|能花|开支|budget|cost",
    "launch": r"上线|上架|发版|发布|推出|开售|投产|面世|launch|release|go live|ship date",
    "delivery": r"交付|交货|收货|到货|验收|完工|交稿|delivery|deliver",
    "deadline": r"截止|哪天到期|最后期限|最晚|大限|deadline|due date",
    "database": r"数据库|数据存储|存储引擎|数据存在|数据层|保存数据|用的什么库|database|\bsql\b",
    "technology": r"技术栈|技术选型|技术方案|编程语言|开发语言|tech stack",
    "backend": r"后端|服务端|backend",
    "frontend": r"前端|frontend",
    "place": r"地点|集合|在哪儿|碰头|见面|venue",
    "meeting": r"开会|例会|周会|晨会|会议|组会|站会|meeting",
    "pet": r"宠物|我家.{0,4}[猫狗兔]|我的[猫狗]|猫咪|狗狗|\b(?:dog|cat|pet)\b",
    "name": r"我(?:叫|的名字|的称呼|是谁)|怎么称呼我|叫我什么|我的昵称|my name|call me",
    "occupation": r"我的工作|我的职业|我做什么|我从事|我的岗位|my job|my occupation",
    "location": r"住在|住哪|我在哪个城市|居住地|常住|where do i live",
    "decision": r"决定|决策|定了什么|确定.{0,3}方案|decision",
    "project": r"项目(?:背景|目标|定位|代号|名称|是什么)|目标用户|主要面向|是什么产品",
    "habit": r"习惯|日常|平时|每天|habit|usually",
    "preference": r"偏好|口味|喜欢|爱喝|我想喝|我的要求|我希望|习惯|prefer|favo[u]?rite",
}
_NOISE = {
    "项目",
    "相关",
    "之前",
    "以前",
    "一下",
    "当时",
    "内容",
    "记录",
    "最新",
    "那个",
    "现在",
    "我的",
    "记忆",
    "是什",
    "时间",
    "什么",
    "哪天",
    "是谁",
    "怎么",
    "帮我",
    "问过",
    "这个",
    "工作",
}


def intents(text: str) -> set[str]:
    keys = {key for key, pattern in _INTENTS.items() if re.search(pattern, text, re.I)}
    if "contact" in keys:
        keys.add("owner")
    if "technology" in keys:
        keys.update(["database", "frontend", "backend"])
    if not keys and re.search(r"哪天|几月|什么时候|日期|时间|几号|when", text, re.I):
        keys.update(["launch", "delivery", "deadline", "meeting"])
    if preference_topic(text):
        keys.add("preference")
    return keys


def timeline(text: str) -> str:
    if re.search(
        r"变更记录|历史版本|历次|演变|变化过程|前后|改了几次|如何变化|变迁|timeline", text, re.I
    ):
        return "timeline"
    if re.search(r"最初|一开始|起初|最早|originally|initially", text, re.I):
        return "first"
    if re.search(
        r"上一个|上次的|上一版|原先|原来|改[动期]?前|调整前|之前的|以前的|previous|before the change",
        text,
        re.I,
    ):
        return "previous"
    return "current"


def named_project(query: str) -> str:
    clean = re.sub(
        r"^(?:请问|请告诉我|帮我(?:看下|查下|查询|查查)|想知道|我想知道|关于|还记得|之前的?|现在的?|最初的?|原来|看看|查询|查一下|请回忆|回忆一下)+",
        "",
        query.strip(),
    )
    name = project_name(clean)
    return (
        normalize(name) if name not in {"哪个", "这个", "本", "那个", "我们", "所有", "各"} else ""
    )


@dataclass
class Match:
    fact: Fact
    conversation_id: UUID
    space_name: str | None
    score: float
    similarity: float

    def citation(self):
        f = self.fact
        label = LABELS.get(f.category, "记忆")
        subject = self.space_name or f.subject
        state = "历史" if f.retired_at else "当前"
        title = " · ".join(t for t in (subject, label, state) if t)
        return Citation(
            document_id=str(f.id),
            title=title,
            source_type="memory",
            chunk_index=0,
            content=f.content,
            source_uri=None,
            score=round(self.score, 4),
            retrieval_method="memory",
            evidence={
                "memory_id": str(f.id),
                "category": f.category,
                "revision": f.revision,
                "conversation_id": str(self.conversation_id),
                "source_message_id": str(f.message_id),
                "space_id": str(f.space_id) if f.space_id else None,
                "recorded_at": f.recorded_at.isoformat(),
                "retired_at": f.retired_at.isoformat() if f.retired_at else None,
                "local_score": round(self.similarity, 4),
            },
        )


_PERSON_PROJECT = re.compile(
    r"^(?:(?:请问|帮我查一下|请告诉我|查一下|请查一下|我想知道|看看|关于|由)\s*)*"
    r"([\w·-]{2,24}?)(?:在|所)?(?:负责|牵头|管理|对接)(?:的|哪些|的是哪个|哪个|了哪些)(?:那个|这个|哪些|几个)?项目"
)


async def from_person(
    db: AsyncSession,
    user_id: UUID,
    scope: MemoryScope,
    person: str,
    keys: set[str],
    limit: int,
) -> list[Citation]:
    """Follow a supported person → project → attribute path with both citations.

    A guessed semantic neighbour is never used to infer project membership.
    An unlabelled fact in universal scope cannot connect two unrelated records.
    """
    base = memory_facts.visible(
        select(Fact, Message.conversation_id, MemorySpace.name)
        .join(Message, Message.id == Fact.message_id)
        .outerjoin(MemorySpace, MemorySpace.id == Fact.space_id)
        .where(Fact.retired_at.is_(None), Fact.assignment != "semantic"),
        user_id,
        scope,
    )
    edges = await db.execute(
        base.where(
            Fact.category.in_(("owner", "contact")),
            func.lower(Fact.content).contains(person.lower(), autoescape=True),
        )
        .order_by(Fact.recorded_at.desc())
        .limit(24)
    )
    targets = keys - {"owner", "contact"}
    path = []
    for fact, cid, name in edges:
        if not (fact.space_id or fact.subject):
            continue
        if not any(
            item.category == fact.category and normalize(item.value) == normalize(person)
            for item in extract(fact.content)
        ):
            continue
        path.append(Match(fact, cid, name, 2, 0).citation())
        if targets and len(path) < limit:
            subjects = {fact.subject}
            if name and (
                not fact.subject or normalize(name).removesuffix("项目") == normalize(fact.subject)
            ):
                subjects.update(["", name, name.removesuffix("项目")])
            found = await db.execute(
                base.where(
                    Fact.category.in_(targets),
                    Fact.space_id == fact.space_id,
                    Fact.subject.in_(subjects),
                )
                .order_by(Fact.recorded_at.desc())
                .limit(limit - len(path))
            )
            for linked, origin, project in found:
                hit = Match(linked, origin, project, 1.5, 0).citation()
                path.append(replace(hit, evidence={**hit.evidence, "via_memory_id": str(fact.id)}))
        if len(path) >= limit:
            break
    return path


async def recall(
    db: AsyncSession,
    owner: UUID,
    scope: MemoryScope,
    query: str,
    vector: list[float] | None,
    limit: int = 4,
) -> list[Citation]:
    if (
        not memory_facts.permitted(scope)
        or sensitive(query)
        or not await memory_facts.enabled(db, owner)
    ):
        return []
    history = timeline(query)
    keys = intents(query)
    if person := _PERSON_PROJECT.match(query.strip()):
        if person[1] not in {"哪个人", "什么人", "由谁", "谁在", "目前", "现在"}:
            # A historical join requires overlapping validity intervals. Prefer
            # abstention to combining a former owner with a later decision.
            if history != "current":
                return []
            return await from_person(db, owner, scope, person[1], keys, limit)
    project = named_project(query)
    normalized = normalize(query)
    topic = preference_topic(query)
    terms = [t for t in RagService._keyword_terms(query) if t not in _NOISE]
    codes = set(IDENTIFIER.findall(query.casefold()))
    broad = bool(
        re.search(
            r"记住了什么|关于我.{0,3}知道|有哪些记忆|你记得什么|记得哪些|what do you remember",
            query,
            re.I,
        )
    )
    field = func.lower(Fact.content)
    lexical = [field.contains(t, autoescape=True) for t in terms]
    focus = (Fact.subject != "") & (func.strpos(normalized, func.lower(Fact.subject)) > 0)
    space_named = func.strpos(normalized, func.lower(MemorySpace.name)) > 0
    filters = [*lexical, focus, space_named]
    ordering = [case((focus | space_named, 1), else_=0).desc()]
    if keys:
        filters.append(Fact.category.in_(keys))
        ordering.append(case((Fact.category.in_(keys), 1), else_=0).desc())
    columns = [Fact, Message.conversation_id, MemorySpace.name]
    if vector:
        distance = Fact.embedding.cosine_distance(vector).label("distance")
        columns.append(distance)
        filters.append(distance <= 0.49)
        ordering.append(distance.asc().nulls_last())
    elif lexical:
        ordering.append(sum(case((e, 1), else_=0) for e in lexical).desc())
    stmt = (
        select(*columns)
        .join(Message, Message.id == Fact.message_id)
        .outerjoin(MemorySpace, MemorySpace.id == Fact.space_id)
    )
    stmt = memory_facts.visible(stmt, owner, scope)
    if history == "current":
        stmt = stmt.where(Fact.retired_at.is_(None))
    elif history == "previous":
        stmt = stmt.where(Fact.retired_at.is_not(None))
    if not broad:
        stmt = stmt.where(or_(*filters))
    if history == "first":
        ordering.insert(0, Fact.recorded_at.asc())
    rows = await db.execute(stmt.order_by(*ordering, Fact.recorded_at.desc(), Fact.id).limit(96))
    hits = []
    now = datetime.now(UTC)
    for row in rows:
        f, cid, space_name = row[:3]
        dense = max(0, 1 - row[3]) if vector and row[3] is not None else 0
        name = normalize(f.subject)
        space = normalize(space_name or "")
        text = normalize(f.content)
        if codes and not codes.intersection(IDENTIFIER.findall(f.content.casefold())):
            continue
        if project and project not in (name, space.removesuffix("项目")) and project not in text:
            continue
        explicit = (bool(name) and name in normalized) or (bool(space) and space in normalized)
        relevant = f.category in keys
        matched = {term for term in terms if term in f.content.casefold()}
        topical = topic and topic == preference_topic(f.content)
        if f.category == "preference" and topic and not topical:
            continue
        if (
            keys
            and not relevant
            and not codes
            and f.category not in {"note", "decision", "project"}
        ):
            continue
        # A shared project name alone is not evidence of an unrelated attribute.
        anchor = bool(explicit and not keys or codes or topical)
        strong = any(len(t) >= 3 for t in matched) or len(matched) > 1
        named_attribute = relevant and (
            explicit
            or scope.mode == "spaces"
            or not (name or space)
            or f.category in {"location", "name", "pet", "occupation"}
            or bool(matched)
        )
        if not (
            broad
            or anchor
            or named_attribute
            or strong
            or dense >= 0.53
            or (matched and dense >= 0.44)
        ):
            continue
        age = max(0, (now - f.recorded_at).days)
        strength = (
            1.5 * explicit
            + relevant
            + 0.8 * bool(topical)
            + 0.22 * min(3, len(matched))
            + dense
            + 0.12 / (1 + age / 60)
        )
        hits.append(Match(f, cid, space_name, strength, dense))
    if history in {"previous", "first"}:
        # Relevant slots first, then select their actual temporal boundaries.
        grouped: dict[tuple, Match] = {}
        for hit in sorted(hits, key=lambda h: h.fact.recorded_at, reverse=history == "previous"):
            grouped.setdefault((hit.fact.space_id, hit.fact.slot), hit)
        hits = list(grouped.values())
    hits.sort(key=lambda h: (h.score, h.fact.recorded_at), reverse=True)
    hits = hits[:limit]
    if history == "timeline":
        hits.sort(key=lambda h: h.fact.recorded_at)
    return [hit.citation() for hit in hits]
