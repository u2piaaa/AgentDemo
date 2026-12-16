"""Account-owned workspace mutations and paginated projections.

One transaction includes the text, index and memberships. An account-scoped
transaction lock serializes rule changes with imports without locking chat reads.
"""

from collections import defaultdict
from contextlib import asynccontextmanager
from hashlib import sha256
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Text, cast, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import KnowledgeDocument as Doc, LibraryItem, MemorySpace, Message
from app.models import KnowledgeChunk, MemoryFact, SpaceLink
from app.models.base import utc_now
from app.schemas import KnowledgeDocumentCreate
from app.services.excerpts import extract
from app.services.rag import RagService
from app.workspace_schemas import (
    BatchItems,
    BulkAction,
    ItemDetail,
    ItemInput,
    ItemView,
    LibraryPage,
    RevisionInput,
    SpaceView,
    VersionView,
)


async def lock_workspace(session: AsyncSession, user_id: UUID):
    # Also serialize chat captures, even when no current row exists to lock.
    await session.execute(select(func.pg_advisory_xact_lock(0x4147454E, user_id.int & 0x7FFFFFFF)))


@asynccontextmanager
async def workspace_write(session: AsyncSession, user_id: UUID):
    try:
        await lock_workspace(session, user_id)
        yield
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(409, "名称或来源已存在，或关联内容已变更，请刷新后重试。") from exc
    except Exception:
        await session.rollback()
        raise


async def owned(session: AsyncSession, model, user_id: UUID, object_id: UUID):
    row = await session.scalar(select(model).where(model.id == object_id, model.user_id == user_id))
    if row is None:
        raise HTTPException(404, "找不到这条记录")
    return row


async def require_spaces(
    session: AsyncSession, user_id: UUID, ids: list[UUID]
) -> list[MemorySpace]:
    if not ids:
        return []
    rows = list(
        await session.scalars(
            select(MemorySpace)
            .where(MemorySpace.user_id == user_id, MemorySpace.id.in_(ids))
            .order_by(MemorySpace.name)
        )
    )
    if len(rows) != len(set(ids)):
        raise HTTPException(404, "所选空间已不可用，请重新选择范围")
    return rows


async def selected_items(
    session: AsyncSession, user_id: UUID, ids: list[UUID], edition: str
) -> list[dict]:
    """Return a bounded manifest only after checking ownership of the entire selection."""
    rows = (
        await session.execute(
            select(Doc.item_id, Doc.title, Doc.version)
            .join(LibraryItem, LibraryItem.id == Doc.item_id)
            .where(
                Doc.user_id == user_id,
                LibraryItem.user_id == user_id,
                Doc.item_id.in_(ids),
                Doc.version == (1 if edition == "first" else LibraryItem.version),
                Doc.status.in_(("indexed", "superseded")),
            )
            .order_by(Doc.item_id)
        )
    ).all()
    if len(rows) != len(set(ids)):
        raise HTTPException(404, "所选资料已不可用，请从资料库重新选择")
    return [{"id": str(key), "title": title, "version": version} for key, title, version in rows]


async def list_spaces(session: AsyncSession, user_id: UUID) -> list[SpaceView]:
    facts = {
        sid: (count, stamp) for sid, count, stamp in await session.execute(
            select(MemoryFact.space_id, func.count(), func.max(MemoryFact.updated_at)).where(
                MemoryFact.user_id == user_id, MemoryFact.space_id.is_not(None),
                MemoryFact.retired_at.is_(None),
            ).group_by(MemoryFact.space_id)
        )
    }
    docs = func.count(LibraryItem.id).filter(LibraryItem.kind == "document")
    episodes = func.count(LibraryItem.id).filter(LibraryItem.kind == "episode")
    rows = await session.execute(
        select(MemorySpace, docs, episodes, func.max(LibraryItem.updated_at))
        .outerjoin(
            SpaceLink, (SpaceLink.space_id == MemorySpace.id) & (SpaceLink.decision != "excluded")
        )
        .outerjoin(
            LibraryItem, (SpaceLink.item_id == LibraryItem.id) & (LibraryItem.user_id == user_id)
        )
        .where(MemorySpace.user_id == user_id)
        .group_by(MemorySpace.id)
        .order_by(MemorySpace.created_at, MemorySpace.id)
    )
    return [
        SpaceView.model_validate(s).model_copy(
            update={
                "documents": d,
                "episodes": e,
                "facts": facts[s.id][0] if s.id in facts else 0,
                "updated_at": max(s.updated_at, latest or s.updated_at, facts.get(s.id, (0, s.updated_at))[1]),
            }
        )
        for s, d, e, latest in rows
    ]


async def match_space(session: AsyncSession, space: MemorySpace, item_id: UUID | None = None):
    """Rebuild only automatic links. A manual exclusion is a persistent veto."""
    remove = delete(SpaceLink).where(
        SpaceLink.space_id == space.id, SpaceLink.decision == "automatic"
    )
    if item_id:
        remove = remove.where(SpaceLink.item_id == item_id)
    await session.execute(remove.execution_options(synchronize_session=False))
    if not space.keywords:
        return
    haystack = func.lower(
        func.concat_ws("\n", LibraryItem.title, cast(LibraryItem.tags, Text), Doc.library_text)
    )
    matches = (
        select(LibraryItem.id)
        .join(Doc, Doc.item_id == LibraryItem.id)
        .where(
            LibraryItem.user_id == space.user_id,
            Doc.source_type != "dialogue",
            Doc.status == "indexed",
            or_(*(haystack.contains(k.lower(), autoescape=True) for k in space.keywords)),
        )
    )
    if item_id:
        matches = matches.where(LibraryItem.id == item_id)
    ids = list(await session.scalars(matches))
    if ids:
        await session.execute(
            insert(SpaceLink).on_conflict_do_nothing(),
            [{"space_id": space.id, "item_id": i, "decision": "automatic"} for i in ids],
        )


async def set_membership(session: AsyncSession, item: LibraryItem, ids: list[UUID], *, new=False):
    await require_spaces(session, item.user_id, ids)
    existing = (
        {}
        if new
        else {
            link.space_id: link
            for link in await session.scalars(select(SpaceLink).where(SpaceLink.item_id == item.id))
        }
    )
    selected = set(ids)
    for sid in selected | existing.keys():
        link = existing.get(sid)
        if link is None:
            session.add(SpaceLink(item_id=item.id, space_id=sid, decision="manual"))
        elif sid not in selected:
            link.decision = "excluded"
        elif link.decision == "excluded":
            link.decision = "manual"
    await session.flush()
    await rematch_item(session, item)


async def rematch_item(session: AsyncSession, item: LibraryItem):
    spaces = await session.scalars(
        select(MemorySpace).where(
            MemorySpace.user_id == item.user_id, func.jsonb_array_length(MemorySpace.keywords) > 0
        )
    )
    for space in spaces:
        await match_space(session, space, item.id)


async def batch_items(session: AsyncSession, user_id: UUID, payload: BatchItems):
    ids = set(payload.item_ids)
    rows = list(
        await session.scalars(
            select(LibraryItem).where(LibraryItem.user_id == user_id, LibraryItem.id.in_(ids))
        )
    )
    if len(rows) != len(ids):
        raise HTTPException(404, "所选资料已变化，请刷新后重新选择")
    if payload.action == "delete":
        await session.execute(
            delete(LibraryItem).where(LibraryItem.user_id == user_id, LibraryItem.id.in_(ids))
        )
        return
    for row in rows:
        if payload.action == "add_tags":
            tags = list(dict.fromkeys([*row.tags, *payload.tags]))
        else:
            tags = [tag for tag in row.tags if tag not in payload.tags]
        if len(tags) > 20:
            raise HTTPException(422, "每份资料最多 20 个标签，本次修改未保存")
        if tags != row.tags:
            row.tags = tags
            await session.flush()
            await rematch_item(session, row)


async def bulk_membership(session: AsyncSession, user_id: UUID, payload: BulkAction):
    space = await owned(session, MemorySpace, user_id, payload.space_id)
    ids = set(payload.item_ids)
    found = set(
        await session.scalars(
            select(LibraryItem.id).where(LibraryItem.user_id == user_id, LibraryItem.id.in_(ids))
        )
    )
    if ids != found:
        raise HTTPException(404, "所选资料已不可用")
    await session.execute(
        delete(SpaceLink).where(SpaceLink.space_id == space.id, SpaceLink.item_id.in_(ids))
    )
    if payload.action == "reset":
        await match_space(session, space)
    else:
        decision = "manual" if payload.action == "link" else "excluded"
        session.add_all(SpaceLink(item_id=i, space_id=space.id, decision=decision) for i in ids)
    space.updated_at = utc_now()


def normalized(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


async def index_revision(
    session: AsyncSession,
    item: LibraryItem,
    text: str,
    source_type: str,
    uri: str | None,
    embed: bool,
):
    data = KnowledgeDocumentCreate(
        title=item.title, source_type=source_type, source_uri=uri, content=normalized(text)
    )
    return await RagService(session, item.user_id, offline=not embed).index_text(
        data, item_id=item.id, version=item.version, commit=False
    )


async def add_links(session: AsyncSession, item: LibraryItem, ids: list[UUID]):
    """Explicitly chosen destinations are additions. Keep all other decisions."""
    if not ids:
        return
    await session.execute(
        delete(SpaceLink).where(SpaceLink.item_id == item.id, SpaceLink.space_id.in_(ids))
    )
    session.add_all(SpaceLink(item_id=item.id, space_id=s, decision="manual") for s in set(ids))


async def upload_item(
    session: AsyncSession,
    user_id: UUID,
    data: ItemInput,
    content: str,
    source_type: str,
    relative_path: str | None,
    expected_item: UUID | None,
    expected_version: int | None,
    embed: bool,
) -> LibraryItem:
    """One relative path per directory import. A change needs an explicit retry."""
    uri = "upload:" + (relative_path or data.title)
    if (expected_item is None) != (expected_version is None) or (
        expected_item and not relative_path
    ):
        raise HTTPException(422, "更新文件夹资料需要完整的路径和版本信息")
    if relative_path:
        result = await session.execute(
            select(LibraryItem, Doc.metadata_["content_sha256"].astext)
            .join(Doc, Doc.item_id == LibraryItem.id)
            .where(
                Doc.user_id == user_id,
                Doc.status == "indexed",
                Doc.source_uri == uri,
                LibraryItem.user_id == user_id,
                LibraryItem.kind == "document",
            )
        )
        row = result.one_or_none()
        if expected_item and (not row or row[0].id != expected_item):
            raise HTTPException(409, "原资料已变化，请重新导入")
        if row:
            item, digest = row
            await require_spaces(session, user_id, data.space_ids)
            if sha256(normalized(content).encode()).hexdigest() != digest:
                if expected_version != item.version:
                    raise HTTPException(
                        409,
                        {
                            "code": "revision_required",
                            "item_id": str(item.id),
                            "version": item.version,
                            "title": item.title,
                        },
                    )
                await revise(
                    session,
                    item,
                    RevisionInput(expected_version=expected_version, content=content, embed=embed),
                )
            await add_links(session, item, data.space_ids)
            return item
    return await add_item(session, user_id, data, content, source_type, uri=uri, embed=embed)


async def add_item(
    session: AsyncSession,
    user_id: UUID,
    data: ItemInput,
    content: str,
    source_type: str,
    *,
    kind: str = "document",
    uri: str | None = None,
    message_id: UUID | None = None,
    first_message_id: UUID | None = None,
    answer_index: int | None = None,
    embed: bool = False,
) -> LibraryItem:
    await require_spaces(session, user_id, data.space_ids)
    if not content.strip() or len(content) > 1_000_000 or "\x00" in content:
        raise HTTPException(422, "需要 1 至 100 万字的有效文本")
    digest = sha256(normalized(content).encode()).hexdigest()
    if kind == "document":
        duplicate = await session.scalar(
            select(LibraryItem)
            .join(Doc, Doc.item_id == LibraryItem.id)
            .where(
                LibraryItem.user_id == user_id,
                LibraryItem.kind == kind,
                LibraryItem.title == data.title,
                Doc.source_uri == uri,
                Doc.status == "indexed",
                Doc.metadata_["content_sha256"].astext == digest,
            )
        )
        if duplicate:
            # Reimport can add a project, never remove an existing mapping.
            await add_links(session, duplicate, data.space_ids)
            return duplicate
    item = LibraryItem(
        user_id=user_id,
        kind=kind,
        title=data.title,
        tags=list(dict.fromkeys(data.tags)),
        message_id=message_id,
        first_message_id=first_message_id,
        answer_index=answer_index,
    )
    session.add(item)
    await session.flush()
    await index_revision(session, item, content, source_type, uri, embed)
    await set_membership(session, item, data.space_ids, new=True)
    return item


async def bookmark(session: AsyncSession, user_id: UUID, data):
    message, first, index, content = await extract(session, user_id, data)
    return await add_item(
        session,
        user_id,
        data,
        content,
        "excerpt" if first or index is not None else "conversation",
        kind="episode",
        uri=f"conversation:{message.conversation_id}#{message.id}",
        message_id=message.id,
        first_message_id=first,
        answer_index=index,
    )


async def rename_current(session: AsyncSession, item: LibraryItem, title: str):
    # Keep lexical search and the model's section labels in sync. Do not send
    # text out for another embedding just because a local title was edited.
    doc = await session.scalar(
        select(Doc).where(Doc.item_id == item.id, Doc.version == item.version)
    )
    chunks = await session.scalars(
        select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc.id)
    )
    for chunk in chunks:
        old = chunk.metadata_.get("retrieval_context", "")
        chunk.metadata_ = {
            **chunk.metadata_,
            "retrieval_context": (title + old.removeprefix(doc.title))[:700],
        }
    doc.title = title


async def revise(session: AsyncSession, item: LibraryItem, data: RevisionInput):
    if data.expected_version != item.version:
        raise HTTPException(409, "已有更新版本，请重新打开资料后再编辑")
    previous = await session.scalar(
        select(Doc).where(Doc.item_id == item.id, Doc.version == item.version)
    )
    if (
        sha256(normalized(data.content).encode()).hexdigest()
        == previous.metadata_["content_sha256"]
    ):
        raise HTTPException(409, "内容和当前版本相同")
    previous.status = "superseded"
    item.version += 1
    await index_revision(
        session, item, data.content, previous.source_type, previous.source_uri, data.embed
    )
    await rematch_item(session, item)


async def library_page(
    session: AsyncSession,
    user_id: UUID,
    *,
    q: str = "",
    kind: str | None = None,
    space_id: UUID | None = None,
    item_id: UUID | None = None,
    offset: int = 0,
    limit: int = 30,
    unfiled: bool = False,
    folder: str = "",
    tag: str = "",
    facets: bool = False,
) -> LibraryPage:
    filters = [LibraryItem.user_id == user_id, Doc.user_id == user_id, Doc.status == "indexed"]
    prefix = "upload:" + (folder + "/" if folder else "")
    if folder:
        filters.append(Doc.source_uri.startswith(prefix, autoescape=True))
    if item_id:
        filters.append(LibraryItem.id == item_id)
    if kind:
        filters.append(LibraryItem.kind == kind)
    if q.strip():
        filters.append(
            or_(
                *(
                    func.lower(field).contains(q.strip().lower(), autoescape=True)
                    for field in (LibraryItem.title, Doc.library_text, cast(LibraryItem.tags, Text))
                )
            )
        )
    links = select(SpaceLink.item_id).where(SpaceLink.decision != "excluded")
    if space_id:
        await require_spaces(session, user_id, [space_id])
        filters.append(LibraryItem.id.in_(links.where(SpaceLink.space_id == space_id)))
    if unfiled:
        filters.append(LibraryItem.id.not_in(links))
    folders, tags = {}, {}
    if facets:
        terms = (
            select(func.jsonb_array_elements_text(LibraryItem.tags).label("tag"))
            .join_from(LibraryItem, Doc, LibraryItem.id == Doc.item_id)
            .where(*filters)
            .subquery()
        )
        tag_counts = await session.execute(
            select(terms.c.tag, func.count())
            .group_by(terms.c.tag)
            .order_by(func.count().desc(), terms.c.tag)
        )
        tags = dict(tag_counts.all())
    if tag:
        filters.append(LibraryItem.tags.contains([tag]))
    if facets:
        tail = func.substr(Doc.source_uri, len(prefix) + 1)
        child = func.split_part(tail, "/", 1)
        folder_counts = await session.execute(
            select(child, func.count())
            .join_from(LibraryItem, Doc, LibraryItem.id == Doc.item_id)
            .where(*filters, Doc.source_uri.startswith(prefix, autoescape=True), tail.contains("/"))
            .group_by(child)
            .order_by(child)
        )
        folders = dict(folder_counts.all())
    preview = func.left(Doc.library_text, 280)
    if q.strip():
        # PostgreSQL counts code points and uses one-based positions. Keep the
        # original head for title/tag-only hits, and bound reads for long files.
        position = func.strpos(func.lower(Doc.library_text), q.strip().lower())
        preview = func.substr(Doc.library_text, func.greatest(1, position - 28), 280)
    query = (
        select(LibraryItem, Doc, preview, Message.conversation_id)
        .join(Doc, LibraryItem.id == Doc.item_id)
        .outerjoin(Message, Message.id == LibraryItem.message_id)
        .where(*filters)
    )
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    rows = (
        await session.execute(
            query.order_by(LibraryItem.updated_at.desc(), LibraryItem.id)
            .offset(offset)
            .limit(limit)
        )
    ).all()
    mappings = defaultdict(list)
    if rows:
        for link in await session.scalars(
            select(SpaceLink)
            .where(SpaceLink.item_id.in_([row[0].id for row in rows]))
            .order_by(SpaceLink.space_id)
        ):
            mappings[link.item_id].append(link)
    items = []
    for item, doc, preview, conversation_id in rows:
        mapped = mappings[item.id]
        items.append(
            ItemView(
                id=item.id,
                title=item.title,
                kind=item.kind,
                tags=item.tags,
                version=item.version,
                updated_at=item.updated_at,
                preview=preview,
                document_id=doc.id,
                source_type=doc.source_type,
                source_uri=doc.source_uri,
                retrieval_mode=doc.retrieval_mode,
                local_index=doc.metadata_.get("local_chunks", 0) == doc.metadata_["chunk_count"],
                chunk_count=doc.metadata_["chunk_count"],
                message_id=item.message_id,
                first_message_id=item.first_message_id,
                answer_index=item.answer_index,
                conversation_id=conversation_id,
                space_ids=[m.space_id for m in mapped if m.decision != "excluded"],
                automatic_ids=[m.space_id for m in mapped if m.decision == "automatic"],
                excluded_ids=[m.space_id for m in mapped if m.decision == "excluded"],
            )
        )
    return LibraryPage(items=items, total=total, folders=folders, tags=tags)


async def item_detail(
    session: AsyncSession, user_id: UUID, item_id: UUID, version: int | None = None
) -> ItemDetail:
    page = await library_page(session, user_id, item_id=item_id)
    if not page.items:
        raise HTTPException(404, "找不到资料")
    item = page.items[0]
    version = version or item.version
    versions = await session.scalars(
        select(Doc)
        .where(Doc.item_id == item_id, Doc.user_id == user_id)
        .order_by(Doc.version.desc())
    )
    content = await session.scalar(
        select(Doc.library_text).where(
            Doc.item_id == item_id, Doc.user_id == user_id, Doc.version == version
        )
    )
    if content is None:
        raise HTTPException(404, "找不到这个版本")
    return ItemDetail(
        item=item,
        content=content,
        version=version,
        versions=[
            VersionView(
                id=d.id,
                title=d.title,
                version=d.version,
                created_at=d.created_at,
                digest=d.metadata_["content_sha256"],
            )
            for d in versions
        ],
    )


async def remember_exchange(
    session: AsyncSession, user_id: UUID, ids: list[UUID], prompt: str, message: Message
) -> UUID:
    """Explicit opt-in captures only the primary answer and the current request."""
    await require_spaces(session, user_id, ids)
    item = LibraryItem(
        user_id=user_id,
        title=" ".join(prompt.split())[:100] or "问答",
        tags=["自动保存"],
        kind="episode",
        message_id=message.id,
    )
    session.add(item)
    await session.flush()
    await index_revision(
        session,
        item,
        f"问题\n{prompt}\n\n回答\n{message.content}",
        "dialogue",
        f"conversation:{message.conversation_id}#{message.id}",
        False,
    )
    session.add(SpaceLink(item_id=item.id, space_id=ids[0], decision="manual"))
    return item.id
