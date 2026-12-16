from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.auth import CurrentUser
from app.core.mcp_security import McpIdentity
from app.db.database import get_session
from app.schemas import ToolManifestRead, ToolRunRequest, ToolRunResponse
from app.services.tool_executor import ToolExecutor

router = APIRouter(prefix="/tools", tags=["tools"])


@router.get("", response_model=list[ToolManifestRead])
async def list_tools(request: Request, current_user: CurrentUser) -> list[ToolManifestRead]:
    registry = request.app.state.tool_registry
    return [tool.to_read_model() for tool in registry.list_tools()]


@router.post("/{tool_name}/run", response_model=ToolRunResponse)
async def run_tool(
    tool_name: str,
    payload: ToolRunRequest,
    request: Request,
    current_user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> ToolRunResponse:
    registry = request.app.state.tool_registry
    tool = registry.get(tool_name)
    if tool is None or not tool.manifest.enabled:
        raise HTTPException(status_code=404, detail="Tool not found")
    return await ToolExecutor().run(
        tool,
        payload.arguments,
        confirmed=payload.confirmed,
        session=session, user_id=current_user.id,
        identity=McpIdentity(user_id=current_user.id),
    )
