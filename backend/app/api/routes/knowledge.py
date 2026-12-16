import asyncio
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.auth import CurrentUser
from app.db.database import get_session
from app.services.conversation_access import get_owned_conversation
from app.models.knowledge import KnowledgeDocument
from app.schemas import KnowledgeDocumentCreate, KnowledgeDocumentRead, McpResourceImportRequest
from app.services.file_import import extract_document, read_file
from app.services.rag import RagService
from app.core.mcp_security import McpIdentity
from app.mcp.references import reference_tool
from app.mcp.resources import extract_mcp_resource_text
from app.services.tool_executor import ToolExecutor

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


@router.get("/documents", response_model=list[KnowledgeDocumentRead])
async def list_documents(
    current_user: CurrentUser,
    conversation_id: UUID | None = None,
    session: AsyncSession = Depends(get_session),
) -> list[KnowledgeDocument]:
    statement = (
        select(KnowledgeDocument)
        .where(KnowledgeDocument.user_id == current_user.id)
        .order_by(KnowledgeDocument.created_at.desc())
    )
    if conversation_id is None:
        return []
    else:
        await require_owned_conversation(session, conversation_id, current_user.id, writable=False)
        statement = statement.where(KnowledgeDocument.conversation_id == conversation_id)
    result = await session.execute(statement)
    return list(result.scalars().all())


@router.post("/documents", response_model=KnowledgeDocumentRead)
async def create_document(
    payload: KnowledgeDocumentCreate,
    current_user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> KnowledgeDocumentRead:
    if payload.conversation_id is not None:
        await require_owned_conversation(session, payload.conversation_id, current_user.id)
    service = RagService(session, user_id=current_user.id)
    return await service.index_text(payload.model_copy(update={"user_id": current_user.id}))


@router.post("/documents/{document_id}/reindex", response_model=KnowledgeDocumentRead)
async def reindex_document(
    document_id: UUID,
    current_user: CurrentUser,
    session: AsyncSession = Depends(get_session),
    embed: bool = True,
) -> KnowledgeDocumentRead:
    try:
        service = RagService(session, user_id=current_user.id, offline=not embed)
        document = await service.reindex_document(document_id)
    except ValueError as exc:
        await session.rollback()
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


@router.post("/mcp-resource", response_model=KnowledgeDocumentRead)
async def import_mcp_resource(
    payload: McpResourceImportRequest,
    current_user: CurrentUser,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> KnowledgeDocumentRead:
    if payload.conversation_id is not None:
        await require_owned_conversation(session, payload.conversation_id, current_user.id)
    tool = reference_tool(request.app.state.mcp_client, f"mcp_ref.{payload.server_name}.resource")
    if tool is None:
        raise HTTPException(404, "MCP 服务不存在或已停用")
    result = await ToolExecutor().run(
        tool, {"uri": payload.uri}, confirmed=payload.confirmed, session=session,
        user_id=current_user.id, conversation_id=payload.conversation_id,
        identity=McpIdentity(user_id=current_user.id),
    )
    if result.approval_required:
        raise HTTPException(409, "请核对 MCP 服务和资源地址，确认后再导入。")
    if result.status != "success" or not isinstance(result.output, dict):
        raise HTTPException(422, "无法读取此 MCP 资源，请检查地址及服务权限。")
    resource = result.output
    if resource.get("_truncated"):
        raise HTTPException(422, "资源超过单次工具读取上限，请分段导入。")
    content = extract_mcp_resource_text(resource)
    if not content.strip():
        raise HTTPException(status_code=422, detail="MCP resource did not contain text")
    document = KnowledgeDocumentCreate(
        title=payload.title or str(resource.get("name") or payload.uri),
        source_type="mcp_resource",
        source_uri=payload.uri,
        user_id=current_user.id,
        conversation_id=payload.conversation_id,
        content=content,
    )
    return await RagService(session, user_id=current_user.id).index_text(document)


@router.post("/documents/upload", response_model=KnowledgeDocumentRead)
async def upload_document(
    current_user: CurrentUser,
    file: UploadFile = File(...),
    embed: bool = Form(default=True),
    conversation_id: UUID | None = Form(default=None),
    session: AsyncSession = Depends(get_session),
) -> KnowledgeDocumentRead:
    if conversation_id is not None:
        await require_owned_conversation(session, conversation_id, current_user.id)
    name, raw = await read_file(file)
    content, kind = await asyncio.to_thread(extract_document, name, raw)
    payload = KnowledgeDocumentCreate(
        title=name,
        source_type=kind,
        source_uri=f"upload:{name}",
        user_id=current_user.id,
        conversation_id=conversation_id,
        content=content,
    )
    return await RagService(session, user_id=current_user.id, offline=not embed).index_text(payload)


async def require_owned_conversation(
    session: AsyncSession,
    conversation_id: UUID,
    user_id: UUID,
    *,
    writable: bool = True,
) -> None:
    conversation = await get_owned_conversation(session, conversation_id, user_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if writable:
        if (conversation.metadata_ or {}).get("import_digest"):
            raise HTTPException(409, "归档内容只读，请先开启独立对话")
        scope = conversation.memory_scope or {}
        if scope.get("mode", "universal") not in {"universal", "conversation"}:
            raise HTTPException(409, "当前范围不读取对话附件，请切换范围并开启新对话")
