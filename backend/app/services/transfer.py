"""Portable, text-only personal memory. Never deserialize runtime objects or dispatch tools."""

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import HTTPException
from pydantic import AwareDatetime, Field, ValidationError, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    KnowledgeDocument as Doc,
    LibraryItem,
    MemorySpace,
    SpaceLink,
    WorkspacePreference,
    WorkspacePreset,
)
from app.services import library
from app.services.file_import import TEXT_TYPES, validate_relative_path
from app.workspace_schemas import (
    Body,
    Name,
    PresetInput,
    SpaceInput,
    StrictInput,
    Tag,
    Title,
    Trait,
)

MAX_BYTES = 64 << 20
MAX_CHARS = 16_000_000
MAX_VERSIONS = 4_000
MAX_ITEMS = 2_000
CAPACITY = "单份迁移文件最多 2,000 份资料、4,000 个版本、1,600 万字、64 MiB。请按空间分别导出。"
UPLOAD_TYPES = {s[1:] for s in TEXT_TYPES} | {"pdf", "docx", "text", "markdown"}
CLIPS = {"dialogue", "conversation", "excerpt"}


def origin(key: UUID) -> str:
    return sha256(f"AgentDemo.memory/v1/{key}".encode()).hexdigest()


def public_location(uri: str | None, source_type: str) -> str | None:
    if not uri:
        return None
    if source_type in UPLOAD_TYPES and uri.startswith("upload:"):
        path = uri.removeprefix("upload:")
        if "/" in path:
            validate_relative_path(path)
        elif not path or "\\" in path or ":" in path:
            return None
        return uri
    if source_type == "web":
        try:
            link = urlsplit(uri)
            if link.scheme in {"http", "https"} and link.hostname and link.username is None:
                return link._replace(query="", fragment="").geturl()
        except ValueError:
            pass
    return None


class Edition(StrictInput):
    title: Title
    content: Body
    created_at: AwareDatetime

    @model_validator(mode="after")
    def valid_year(self):
        if not 1900 <= self.created_at.year <= 9998:
            raise ValueError("年份超出可用范围")
        return self


class Entry(StrictInput):
    key: str = Field(pattern="^[a-f0-9]{64}$")
    kind: Literal["document", "episode"]
    source_type: str
    location: str | None = Field(max_length=2048)
    tags: list[Tag] = Field(max_length=20)
    versions: list[Edition] = Field(min_length=1, max_length=MAX_VERSIONS)
    links: dict[Name, Literal["manual", "excluded", "automatic"]] = Field(max_length=500)

    @model_validator(mode="after")
    def check_origin(self):
        if self.source_type not in UPLOAD_TYPES | CLIPS | {"web", "note"}:
            raise ValueError("无效的来源类型")
        if self.source_type in CLIPS and self.kind != "episode":
            raise ValueError("对话只能作为独立片段迁入")
        if self.location != public_location(self.location, self.source_type):
            raise ValueError("不支持的来源地址")
        return self

    @property
    def directory_key(self) -> str | None:
        path = self.location or ""
        return path if path.startswith("upload:") and "/" in path else None


class Bundle(StrictInput):
    format: Literal["AgentDemo.memory"]
    version: Literal[1]
    spaces: list[SpaceInput] = Field(max_length=500)
    items: list[Entry] = Field(max_length=MAX_ITEMS)
    presets: list[PresetInput] = Field(max_length=500)
    traits: list[Trait] = Field(max_length=16)

    @model_validator(mode="after")
    def coherent(self):
        names = {s.name for s in self.spaces}
        keys = {(p.name, p.kind) for p in self.presets}
        if (
            len(names) != len(self.spaces)
            or len(keys) != len(self.presets)
            or len({i.key for i in self.items}) != len(self.items)
            or any(not names.issuperset(i.links) for i in self.items)
        ):
            raise ValueError("重复或未知的记录")
        for group in [self.traits, *(p.traits for p in self.presets)]:
            if any(t.source_message_id for t in group) or len(group) != len(
                {t.label.casefold() for t in group}
            ):
                raise ValueError("请移除特征来源或重复特征")
        if any(p.traits for p in self.presets if p.kind == "workflow"):
            raise ValueError("应用中不能包含特征")
        if (
            sum(len(i.versions) for i in self.items) > MAX_VERSIONS
            or sum(len(v.content) for i in self.items for v in i.versions) > MAX_CHARS
        ):
            raise HTTPException(413, CAPACITY)
        return self


def parse(raw: bytes) -> Bundle:
    try:
        return Bundle.model_validate_json(raw)
    except (ValidationError, ValueError) as exc:
        # Never echo untrusted input, which can include personal text.
        raise HTTPException(
            422, "不是有效的 AgentDemo 资料库 v1 文件，请检查格式、内容和版本。"
        ) from exc


def portable_traits(values: list[dict]) -> list[Trait]:
    return [Trait(label=t["label"], enabled=t.get("enabled", True)) for t in values]


def portable_preset(row: WorkspacePreset) -> PresetInput:
    return PresetInput.model_validate(row).model_copy(
        update={"traits": portable_traits(row.traits)}
    )


async def catalog(db: AsyncSession, uid: UUID, model):
    return list(await db.scalars(select(model).where(model.user_id == uid).order_by(model.id)))


async def export_bundle(
    db: AsyncSession, uid: UUID, space_id: UUID | None, profiles: bool
) -> bytes:
    spaces = (
        await library.require_spaces(db, uid, [space_id])
        if space_id
        else await catalog(db, uid, MemorySpace)
    )
    source = select(LibraryItem).where(LibraryItem.user_id == uid)
    if space_id:
        source = source.join(SpaceLink).where(
            SpaceLink.space_id == space_id, SpaceLink.decision != "excluded"
        )
    records = list(await db.scalars(source.order_by(LibraryItem.id).limit(MAX_ITEMS + 1)))
    if len(records) > MAX_ITEMS or len(spaces) > 500:
        raise HTTPException(413, CAPACITY)
    ids = [i.id for i in records]
    conditions = (Doc.user_id == uid, Doc.item_id.in_(ids))
    count, size = (
        await db.execute(
            select(func.count(Doc.id), func.sum(func.length(Doc.library_text))).where(*conditions)
        )
    ).one()
    if count > MAX_VERSIONS or (size or 0) > MAX_CHARS:
        raise HTTPException(413, CAPACITY)
    docs, links = defaultdict(list), defaultdict(dict)
    for row in await db.execute(
        select(
            Doc.item_id,
            Doc.title,
            Doc.library_text,
            Doc.created_at,
            Doc.source_uri,
            Doc.source_type,
            Doc.metadata_["transfer_key"].astext.label("key"),
        )
        .where(*conditions)
        .order_by(Doc.item_id, Doc.version)
    ):
        docs[row.item_id].append(row)
    for link in await db.scalars(
        select(SpaceLink).where(
            SpaceLink.item_id.in_(ids), SpaceLink.space_id.in_([s.id for s in spaces])
        )
    ):
        links[link.item_id][link.space_id] = link.decision
    entries = []
    names = {s.id: s.name for s in spaces}
    for record in records:
        versions = docs[record.id]
        if len(versions) != record.version:
            raise HTTPException(409, "资料版本已发生变化，请刷新后重新导出。")
        last = versions[-1]
        entries.append(
            Entry(
                key=versions[0].key or origin(record.id),
                tags=record.tags,
                kind=record.kind,
                source_type=last.source_type,
                location=public_location(last.source_uri, last.source_type),
                versions=[
                    Edition(title=v.title, content=v.library_text, created_at=v.created_at)
                    for v in versions
                ],
                links={names[s]: d for s, d in links[record.id].items()},
            )
        )
    pref = await db.get(WorkspacePreference, uid) if profiles else None
    presets = await catalog(db, uid, WorkspacePreset) if profiles else []
    if len(presets) > 500:
        raise HTTPException(413, "单份迁移文件最多包含 500 个画像或应用。")
    raw = (
        Bundle(
            format="AgentDemo.memory",
            version=1,
            spaces=[SpaceInput.model_validate(s) for s in spaces],
            items=entries,
            presets=[portable_preset(p) for p in presets],
            traits=portable_traits(pref.traits) if pref else [],
        )
        .model_dump_json(exclude_none=False)
        .encode()
    )
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, CAPACITY)
    return raw


def allocate_names(incoming, existing):
    """Reuse identical definitions. Reserve real names before allocating new ones."""
    reserved = {obj.name for obj in incoming}
    results = {}
    for obj in incoming:
        name = obj.name
        if name in existing and existing[name] != obj:
            digest = sha256(obj.model_dump_json().encode()).hexdigest()[:6]
            for attempt in range(len(reserved) + len(existing) + 1):
                suffix = f" · 迁入{digest}" + (f"-{attempt}" if attempt else "")
                name = obj.name[: 60 - len(suffix)] + suffix
                if name not in reserved and (
                    name not in existing or existing[name] == obj.model_copy(update={"name": name})
                ):
                    break
        reserved.add(name)
        results[obj.name] = name
    return results


@dataclass(frozen=True)
class MissingLink:
    item_id: UUID
    source_space: str
    decision: str
    label: str


async def missing_links(
    db: AsyncSession,
    uid: UUID,
    matches: dict[UUID, Entry],
    destinations: dict[str, MemorySpace],
) -> list[MissingLink]:
    """A second per-space export can carry the same item. Never replace a local decision."""
    if not matches:
        return []
    editions = defaultdict(list)
    rows = await db.execute(
        select(
            Doc.item_id,
            Doc.version,
            Doc.title,
            Doc.metadata_["content_sha256"].astext,
            Doc.source_type,
            Doc.source_uri,
            LibraryItem.kind,
            LibraryItem.tags,
            LibraryItem.version,
        )
        .join(LibraryItem, Doc.item_id == LibraryItem.id)
        .where(Doc.user_id == uid, LibraryItem.user_id == uid, Doc.item_id.in_(matches))
        .order_by(Doc.item_id, Doc.version)
    )
    for item_id, number, title, digest, source, uri, kind, tags, total in rows:
        entry = matches[item_id]
        if (
            total == len(entry.versions)
            and (source, uri) == (entry.source_type, entry.location)
            and (kind, tags) == (entry.kind, entry.tags)
        ):
            editions[item_id].append((number, title, digest))
    existing = set(
        await db.execute(
            select(SpaceLink.item_id, SpaceLink.space_id).where(
                SpaceLink.item_id.in_(matches),
                SpaceLink.space_id.in_([s.id for s in destinations.values() if s.id]),
            )
        )
    )
    missing = []
    for item_id, entry in matches.items():
        expected = [
            (number, v.title, sha256(library.normalized(v.content).encode()).hexdigest())
            for number, v in enumerate(entry.versions, 1)
        ]
        if editions[item_id] != expected:
            continue
        for name, decision in entry.links.items():
            target = destinations[name]
            if decision == "excluded" or (item_id, target.id) in existing:
                continue
            mode = "手动" if decision == "manual" else "自动"
            label = f"{entry.versions[-1].title} → {target.name}（{mode}）"
            missing.append(MissingLink(item_id, name, decision, label))
    return missing


@dataclass
class Plan:
    report: dict
    destinations: dict[str, MemorySpace]
    presets: list[PresetInput]
    traits: list[str]
    items: list[Entry]
    links: list[MissingLink]


async def preview(db: AsyncSession, uid: UUID, bundle: Bundle, raw: bytes) -> Plan:
    spaces = {s.name: s for s in await catalog(db, uid, MemorySpace)}
    definitions = {name: SpaceInput.model_validate(s) for name, s in spaces.items()}
    names = allocate_names(bundle.spaces, definitions)
    destinations, renamed = {}, []
    for space in bundle.spaces:
        name = names[space.name]
        if name != space.name:
            renamed.append(f"{space.name} → {name}")
        destinations[space.name] = spaces.get(name) or MemorySpace(
            **{**space.model_dump(), "name": name}, user_id=uid
        )

    saved = await catalog(db, uid, WorkspacePreset) if bundle.presets else []
    presets = []
    for kind in ("persona", "workflow"):
        incoming = [p for p in bundle.presets if p.kind == kind]
        current = {p.name: portable_preset(p) for p in saved if p.kind == kind}
        allocated = allocate_names(incoming, current)
        for preset in incoming:
            name = allocated[preset.name]
            if name != preset.name:
                renamed.append(f"{preset.name} → {name}")
            if name not in current:
                presets.append(preset.model_copy(update={"name": name}))

    pref = await db.get(WorkspacePreference, uid)
    labels = {t["label"].casefold() for t in pref.traits} if pref else set()
    traits = [t.label for t in bundle.traits if t.label.casefold() not in labels]
    traits = traits[: max(0, 16 - len(labels))]

    keys, folders, items = set(), set(), []
    imported: dict[str, UUID] = {}
    matches: dict[UUID, Entry] = {}
    if bundle.items:
        for item_id, key, uri in await db.execute(
            select(Doc.item_id, Doc.metadata_["transfer_key"].astext, Doc.source_uri).where(
                Doc.user_id == uid, Doc.item_id.is_not(None), Doc.version == 1
            )
        ):
            keys.add(key or origin(item_id))
            if key:
                imported[key] = item_id
            if uri and uri.startswith("upload:") and "/" in uri:
                folders.add(uri)

    skipped = []
    for entry in bundle.items:
        if entry.key in keys or entry.directory_key in folders:
            if entry.key in imported and entry.links:
                matches[imported[entry.key]] = entry
            reason = "已有记录" if entry.key in keys else "路径相同"
            skipped.append(f"{entry.versions[-1].title}（{reason}）")
            continue
        if entry.directory_key:
            folders.add(entry.directory_key)
        items.append(entry)

    links = await missing_links(db, uid, matches, destinations)
    report = {
        "available_links": [link.label for link in links],
        "spaces": [s.name for s in destinations.values() if not s.id],
        "reused": [s.name for s in destinations.values() if s.id],
        "renamed": renamed,
        "skipped": skipped,
        "documents": sum(i.kind == "document" for i in items),
        "episodes": sum(i.kind == "episode" for i in items),
        "detached": sum(i.source_type in CLIPS for i in items),
        "versions": sum(len(i.versions) for i in items),
        "titles": [i.versions[-1].title for i in items],
        "presets": [p.name for p in presets],
        "traits": traits,
        "skipped_traits": len(bundle.traits) - len(traits),
        "skipped_presets": len(bundle.presets) - len(presets),
    }
    # Bind the preview to its exact file, owner, selected entries and target decisions.
    h = sha256(uid.bytes)
    h.update(raw)
    h.update(str([(k, s.id, s.name) for k, s in destinations.items()]).encode())
    h.update(str([i.key for i in items]).encode())
    h.update(str([(link.item_id, link.source_space, link.decision) for link in links]).encode())
    h.update(str(report).encode())
    report["stamp"] = h.hexdigest()
    return Plan(report, destinations, presets, traits, items, links)


async def restore(db: AsyncSession, uid: UUID, plan: Plan, *, restore_links: bool = False):
    db.add_all([s for s in plan.destinations.values() if not s.id])
    for preset in plan.presets:
        data = preset.model_dump(mode="json", exclude_none=True)
        db.add(WorkspacePreset(**data, user_id=uid))
    if plan.traits:
        pref = await db.get(WorkspacePreference, uid)
        if not pref:
            pref = WorkspacePreference(user_id=uid, traits=[], revision=0)
            db.add(pref)
        pref.traits = [*pref.traits, *({"label": label, "enabled": False} for label in plan.traits)]
        pref.revision += 1
    await db.flush()
    if restore_links:
        db.add_all(
            [
                SpaceLink(
                    item_id=link.item_id,
                    space_id=plan.destinations[link.source_space].id,
                    decision=link.decision,
                )
                for link in plan.links
            ]
        )
    for entry in plan.items:
        item = LibraryItem(
            user_id=uid,
            title=entry.versions[-1].title,
            kind=entry.kind,
            tags=entry.tags,
            version=len(entry.versions),
        )
        db.add(item)
        await db.flush()
        for number, edition in enumerate(entry.versions, 1):
            item.title, item.version = edition.title, number
            doc = await library.index_revision(
                db, item, edition.content, entry.source_type, entry.location, False
            )
            doc.created_at = edition.created_at
            if number == 1:
                doc.metadata_ = {**doc.metadata_, "transfer_key": entry.key}
            if number != len(entry.versions):
                doc.status = "superseded"
        for name, decision in entry.links.items():
            db.add(
                SpaceLink(item_id=item.id, space_id=plan.destinations[name].id, decision=decision)
            )
    await db.flush()
