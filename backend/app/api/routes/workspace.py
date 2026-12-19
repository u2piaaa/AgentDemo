"""Authenticated, owner-scoped personal workspace API."""

from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.routes.auth import CurrentUser
from app.core.config import get_settings
from app.services.workspace_changes import view_id
from app.services.workspace_turn import model_catalog, resolve_turn
from app.db.database import get_session
from app.models import LibraryItem, MemorySpace, WorkspacePreference, WorkspacePreset
from app.models.base import utc_now
from app.services import attachments, comparison, excerpts, library, preferences
from app.services.file_import import extract_document, read_file, validate_relative_path
from app.services.knowledge_map import knowledge_map, preview_map
from app.services.body_index import KINDS, build_batch
from app.services.body_map import body_map
from app.services.library import owned, workspace_write
from app.services.rag import RagService
from app.workspace_schemas import (
    BatchItems,
    BookmarkInput,
    BulkAction,
    ComparisonQuery,
    ComparisonResult,
    ComparisonSelection,
    ComparisonSource,
    ContextPassage,
    ItemDetail,
    ItemInput,
    ItemView,
    LibraryPage,
    MapPreview,
    MemoryScope,
    PassageSelection,
    PreferenceUpdate,
    PreferenceView,
    PresetInput,
    PresetUpdate,
    PresetView,
    RevisionInput,
    SpaceInput,
    SpaceView,
    TextInput,
)

router = APIRouter(prefix="/workspace", tags=["workspace"])
DB = Annotated[AsyncSession, Depends(get_session)]


@router.get("/changes")
async def changes(
    user: CurrentUser, request: Request, response: Response,
    after: Annotated[str | None, Query(pattern="^[a-f0-9]{32}$")] = None,
):
    response.headers["Cache-Control"] = "no-store"
    return request.app.state.changes.check(user.id, view_id(request.headers), after)


@router.get("/models")
async def available_models(request: Request, user: CurrentUser):
    settings = get_settings()
    catalog = model_catalog(settings)
    client = getattr(request.app.state, "mcp_client", None)
    servers = client.list_servers() if client and settings.mcp_client_active else []
    catalog["mcp_servers"] = [
        {key: server[key] for key in ("name", "transport", "status")}
        for server in servers
    ]
    active = client.active_desktop_servers() if client else set()
    if settings.mcp_client_active and any(
        profile.name not in active for profile in settings.desktop_mcp_services
    ):
        catalog["incomplete_services"].append("mcp")
    return catalog


AtlasTag = Annotated[str, Query(max_length=40, pattern=r"^[^\x00]*$")]


@router.post("/body-index")
async def index_body(
    user: CurrentUser, db: DB, response: Response,
    space_id: UUID | None = None, tag: AtlasTag = "",
):
    response.headers["Cache-Control"] = "no-store"
    return await build_batch(db, user.id, space_id, tag)


@router.get("/body-map")
async def body_projection(
    user: CurrentUser,
    db: DB,
    request: Request,
    response: Response,
    space_id: UUID | None = None,
    tag: AtlasTag = "",
    q: str = Query("", max_length=108, pattern=r"^[^\x00]*$"),
    focus: str = Query("", max_length=144, pattern=r"^[^\x00]*$"),
    kind: str = Query("", max_length=12),
    neighbor: str = Query("", max_length=108, pattern=r"^[^\x00]*$"),
    item_id: UUID | None = None,
    item_version: int | None = Query(None, ge=1, le=2_147_483_647),
):
    if any(len(request.query_params.getlist(k)) > 1 for k in ("item_id", "item_version")):
        raise HTTPException(422, "只能指定一篇资料及其版本")
    if item_version is not None and not request.query_params["item_version"].isdecimal():
        raise HTTPException(422, "资料版本必须是正整数")
    if neighbor.strip() and not focus.strip():
        raise HTTPException(422, "请先选择要查找邻居的实体")
    if kind and kind not in KINDS:
        raise HTTPException(422, "未知的正文实体类别")
    response.headers["Cache-Control"] = "no-store"
    return await body_map(
        db,
        user.id,
        space_id,
        tag,
        q,
        focus,
        kind,
        neighbor=neighbor,
        item_id=item_id,
        item_version=item_version,
    )


@router.get("/knowledge-map")
async def map_sources(
    user: CurrentUser, db: DB, space_id: UUID | None = None,
    q: Annotated[str, Query(max_length=160)] = "",
    kind: Literal["all", "document", "episode", "memory"] = "all",
):
    return await knowledge_map(db, user.id, space_id=space_id, q=q, kind=kind)


@router.post("/knowledge-map/preview")
async def preview_relationships(payload: MapPreview, user: CurrentUser, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return preview_map(payload.text)


@router.get("/spaces", response_model=list[SpaceView])
async def spaces(user: CurrentUser, db: DB):
    return await library.list_spaces(db, user.id)


@router.post("/spaces", response_model=SpaceView, status_code=201)
async def create_space(payload: SpaceInput, user: CurrentUser, db: DB):
    async with workspace_write(db, user.id):
        space = MemorySpace(**payload.model_dump(), user_id=user.id)
        db.add(space)
        await db.flush()
        await library.match_space(db, space)
    return next(s for s in await library.list_spaces(db, user.id) if s.id == space.id)


@router.put("/spaces/{space_id}", response_model=SpaceView)
async def update_space(space_id: UUID, payload: SpaceInput, user: CurrentUser, db: DB):
    async with workspace_write(db, user.id):
        space = await owned(db, MemorySpace, user.id, space_id)
        for key, value in payload.model_dump().items():
            setattr(space, key, value)
        space.revision += 1
        await library.match_space(db, space)
    return next(s for s in await library.list_spaces(db, user.id) if s.id == space_id)


@router.delete("/spaces/{space_id}", status_code=204)
async def delete_space(space_id: UUID, user: CurrentUser, db: DB):
    async with workspace_write(db, user.id):
        await db.delete(await owned(db, MemorySpace, user.id, space_id))


@router.get("/preferences", response_model=PreferenceView)
async def get_preferences(user: CurrentUser, db: DB):
    return await db.get(WorkspacePreference, user.id) or PreferenceView()


@router.put("/preferences", response_model=PreferenceView)
async def change_preferences(payload: PreferenceUpdate, user: CurrentUser, db: DB):
    async with workspace_write(db, user.id):
        row = await db.get(WorkspacePreference, user.id)
        if not row:
            row = WorkspacePreference(user_id=user.id, revision=0, traits=[])
            db.add(row)
        if payload.revision != row.revision:
            raise HTTPException(409, "偏好已在其他页面更改，请刷新后重试")
        row.revision += 1
        if payload.memory_enabled is not None:
            row.memory_enabled = payload.memory_enabled
        if payload.traits is not None:
            row.traits = await preferences.validated_traits(db, user.id, payload.traits, row.traits)
        if "defaults" in payload.model_fields_set:
            row.defaults = None
            if payload.defaults:
                turn = await resolve_turn(db, user.id, get_settings(), payload.defaults)
                row.defaults = turn.options.model_dump(mode="json")
    return row


@router.get("/preferences/sources/{message_id}")
async def trait_evidence(message_id: UUID, user: CurrentUser, db: DB):
    return await preferences.source_preview(db, user.id, message_id)


@router.get("/presets", response_model=list[PresetView])
async def presets(user: CurrentUser, db: DB):
    return list(
        await db.scalars(
            select(WorkspacePreset)
            .where(WorkspacePreset.user_id == user.id)
            .order_by(WorkspacePreset.created_at)
        )
    )


@router.post("/presets", response_model=PresetView, status_code=201)
async def create_preset(payload: PresetInput, user: CurrentUser, db: DB):
    async with workspace_write(db, user.id):
        if payload.kind == "workflow" and payload.traits:
            raise HTTPException(422, "应用不能包含画像特征")
        traits = await preferences.validated_traits(db, user.id, payload.traits)
        preset = WorkspacePreset(
            **payload.model_dump(exclude={"traits"}), traits=traits, user_id=user.id
        )
        db.add(preset)
    return preset


@router.put("/presets/{preset_id}", response_model=PresetView)
async def update_preset(preset_id: UUID, payload: PresetUpdate, user: CurrentUser, db: DB):
    async with workspace_write(db, user.id):
        preset = await owned(db, WorkspacePreset, user.id, preset_id)
        if preset.kind != payload.kind:
            raise HTTPException(422, "不能更改类型")
        if payload.expected_updated_at and payload.expected_updated_at != preset.updated_at:
            raise HTTPException(409, "画像或应用已有更新，请刷新后重试")
        if payload.kind == "workflow" and payload.traits:
            raise HTTPException(422, "应用不能包含画像特征")
        preset.traits = await preferences.validated_traits(
            db, user.id, payload.traits, preset.traits
        )
        for key, value in payload.model_dump(exclude={"traits", "expected_updated_at"}).items():
            setattr(preset, key, value)
    return preset


@router.delete("/presets/{preset_id}", status_code=204)
async def delete_preset(preset_id: UUID, user: CurrentUser, db: DB):
    async with workspace_write(db, user.id):
        await db.delete(await owned(db, WorkspacePreset, user.id, preset_id))


@router.get("/attachments/{attachment_id}", response_model=attachments.AttachmentPreview)
async def read_attachment(attachment_id: UUID, conversation_id: UUID, user: CurrentUser, db: DB):
    return await attachments.preview(db, user.id, conversation_id, attachment_id)


@router.delete("/attachments/{attachment_id}", status_code=204)
async def delete_attachment(attachment_id: UUID, conversation_id: UUID, user: CurrentUser, db: DB):
    await attachments.remove(db, user.id, conversation_id, attachment_id)


@router.get("/items", response_model=LibraryPage)
async def list_items(
    user: CurrentUser,
    db: DB,
    q: str = Query("", max_length=160),
    kind: Literal["document", "episode"] | None = None,
    space_id: UUID | None = None,
    unfiled: bool = False,
    folder: str = Query("", max_length=1024),
    tag: str = Query("", max_length=40),
    facets: bool = False,
    offset: int = Query(0, ge=0),
    limit: int = Query(30, ge=1, le=100),
):
    return await library.library_page(
        db,
        user.id,
        q=q,
        kind=kind,
        space_id=space_id,
        unfiled=unfiled,
        folder=validate_relative_path(folder) if folder else "",
        tag=tag,
        facets=facets,
        offset=offset,
        limit=limit,
    )


@router.get("/items/selection")
async def preview_selection(
    user: CurrentUser,
    db: DB,
    ids: Annotated[list[UUID], Query(min_length=1, max_length=8)],
    edition: Literal["current", "first"] = "current",
):
    return await library.selected_items(db, user.id, ids, edition)


class _ComparisonRoute(APIRoute):
    """Keep invalid source ids, unexpected paths and private queries out of 422 responses."""

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def validated(request: Request):
            try:
                return await handle(request)
            except RequestValidationError:
                raise HTTPException(422, "请核对选择的资料、版本和查询内容。") from None

        return validated


comparison_router = APIRouter(prefix="/comparison", route_class=_ComparisonRoute)


@comparison_router.post("/preview", response_model=list[ComparisonSource])
async def comparison_preview(
    selection: ComparisonSelection, user: CurrentUser, db: DB, response: Response
):
    response.headers["Cache-Control"] = "no-store"
    return await comparison.preview(db, user.id, selection)


@comparison_router.post(
    "/passages", response_model=list[ComparisonResult], response_model_exclude_none=True
)
async def comparison_passages(
    selection: ComparisonQuery, user: CurrentUser, db: DB, response: Response
):
    response.headers["Cache-Control"] = "no-store"
    return await comparison.passages(db, user.id, selection)


router.include_router(comparison_router)


@router.post("/passages", response_model=list[ContextPassage], response_model_exclude_none=True)
async def passages(selection: PassageSelection, user: CurrentUser, db: DB):
    """Return only user-visible text. No URIs, hidden context, model calls or automatic sharing."""
    ids = list(dict.fromkeys(selection.item_ids))
    scope = MemoryScope(mode="items", item_ids=ids, edition=selection.edition)
    manifest = await library.selected_items(db, user.id, ids, selection.edition)
    hits = await RagService(db, user.id, scope=scope, offline=True).selected_passages(selection.query)
    by_id = {(hit.evidence or {})["item_id"]: hit for hit in hits}
    if any(
        m["id"] not in by_id or (by_id[m["id"]].evidence or {}).get("version") != m["version"]
        for m in manifest
    ):
        raise HTTPException(409, "所选资料已变化，请重新提取")
    return [
        ContextPassage(
            title=hit.title,
            version=hit.evidence["version"],
            passage=hit.chunk_index + 1,
            content=hit.content,
            opening=hit.retrieval_method == "selected_excerpt",
            matching={
                "local_multilingual": "multilingual",
                "local_vector": "semantic",
                "hybrid_rrf": "hybrid",
            }.get(hit.retrieval_method),
        )
        for hit in (by_id[str(item_id)] for item_id in ids)
    ]


@router.get("/items/{item_id}", response_model=ItemDetail)
async def get_item(
    item_id: UUID, user: CurrentUser, db: DB, version: int | None = Query(None, ge=1)
):
    return await library.item_detail(db, user.id, item_id, version)


async def item_view(db: AsyncSession, item: LibraryItem) -> ItemView:
    await db.flush()
    return (await library.library_page(db, item.user_id, item_id=item.id)).items[0]


@router.post("/items", response_model=ItemView, status_code=201)
async def add_text(payload: TextInput, user: CurrentUser, db: DB):
    # A source link is provenance only. Remote access always uses chat and ToolExecutor.
    if payload.source_url:
        try:
            link = urlsplit(payload.source_url)
            if (
                link.scheme not in {"http", "https"}
                or not link.hostname
                or link.username is not None
                or link.password is not None
            ):
                raise ValueError
        except ValueError:
            raise HTTPException(422, "请输入有效的 HTTP(S) 来源链接") from None
    async with workspace_write(db, user.id):
        item = await library.add_item(
            db,
            user.id,
            payload,
            payload.content,
            "web" if payload.source_url else "note",
            kind=payload.kind,
            uri=payload.source_url,
            embed=payload.embed,
        )
        return await item_view(db, item)


@router.post("/upload", response_model=ItemView, status_code=201)
async def upload(
    user: CurrentUser,
    db: DB,
    file: UploadFile = File(...),
    space_ids: list[UUID] = Form(default_factory=list, max_length=100),
    embed: bool = Form(False),
    relative_path: str | None = Form(None, max_length=1024),
    expected_item: UUID | None = Form(None),
    expected_version: int | None = Form(None, ge=1),
):
    name, raw = await read_file(file)
    if relative_path:
        validate_relative_path(relative_path, name)
    content, source_type = await run_in_threadpool(extract_document, name, raw)
    payload = ItemInput(title=name, space_ids=space_ids)
    async with workspace_write(db, user.id):
        item = await library.upload_item(
            db,
            user.id,
            payload,
            content,
            source_type,
            relative_path,
            expected_item,
            expected_version,
            embed,
        )
        return await item_view(db, item)


@router.post("/batch", status_code=204)
async def batch_items(payload: BatchItems, user: CurrentUser, db: DB):
    async with workspace_write(db, user.id):
        await library.batch_items(db, user.id, payload)


@router.get("/bookmarks/{message_id}/context")
async def bookmark_context(message_id: UUID, user: CurrentUser, db: DB):
    return await excerpts.bookmark_context(db, user.id, message_id)


@router.post("/bookmarks", response_model=ItemView, status_code=201)
async def save_message(payload: BookmarkInput, user: CurrentUser, db: DB):
    async with workspace_write(db, user.id):
        return await item_view(db, await library.bookmark(db, user.id, payload))


@router.put("/items/{item_id}", response_model=ItemView)
async def update_item(item_id: UUID, payload: ItemInput, user: CurrentUser, db: DB):
    async with workspace_write(db, user.id):
        item = await owned(db, LibraryItem, user.id, item_id)
        if item.title != payload.title:
            await library.rename_current(db, item, payload.title)
        item.title, item.tags = payload.title, payload.tags
        item.updated_at = utc_now()
        await library.set_membership(db, item, payload.space_ids)
        return await item_view(db, item)


@router.post("/items/{item_id}/versions", response_model=ItemView)
async def create_version(item_id: UUID, payload: RevisionInput, user: CurrentUser, db: DB):
    async with workspace_write(db, user.id):
        item = await owned(db, LibraryItem, user.id, item_id)
        await library.revise(db, item, payload)
        return await item_view(db, item)


@router.post("/membership", status_code=204)
async def bulk_membership(payload: BulkAction, user: CurrentUser, db: DB):
    async with workspace_write(db, user.id):
        await library.bulk_membership(db, user.id, payload)


@router.delete("/items/{item_id}", status_code=204)
async def delete_item(item_id: UUID, user: CurrentUser, db: DB):
    async with workspace_write(db, user.id):
        await db.delete(await owned(db, LibraryItem, user.id, item_id))
