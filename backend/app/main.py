from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.services.workspace_changes import ChangeMiddleware, WorkspaceChanges
from app.api.routes import (
    auth,
    conversations,
    health,
    history,
    knowledge,
    mcp,
    memory,
    memories,
    task_schedules,
    tasks,
    tools,
    transfer,
    workspace,
)
from app.core.config import get_settings
from app.core.security import secrets_equal
from app.mcp.client import McpClientManager
from app.mcp.config import active_mcp_config
from app.services.web_search import get_search_provider
from app.mcp.registry import UnifiedToolRegistry
from app.services.plugin_registry import PluginRegistry
from app.services.task_scheduler import TaskScheduler


class AccessTokenMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        settings = get_settings()
        if not settings.agent_access_token:
            return await call_next(request)
        if request.method == "OPTIONS":
            return await call_next(request)
        if not request.url.path.startswith("/api"):
            return await call_next(request)
        is_health_path = request.url.path == "/api/health" or request.url.path.startswith(
            "/api/health/"
        )
        if is_health_path or request.url.path in {"/api/auth/status", "/api/auth/check"}:
            return await call_next(request)
        token = request.headers.get("x-agent-access-token")
        if not secrets_equal(token, settings.agent_access_token):
            return JSONResponse({"detail": "Invalid access token", "code": "access_token_required"}, status_code=401)
        return await call_next(request)


class AuthResponseHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Pragma"] = "no-cache"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    app.state.plugin_registry = PluginRegistry(settings.plugin_dir, server=settings.is_server)
    app.state.plugin_registry.load()
    search = app.state.plugin_registry.get("web_search")
    if search is not None:
        if get_search_provider(settings).problem:
            search.manifest.enabled = False
        if settings.web_search_require_confirmation:
            search.manifest.requires_confirmation = True
    app.state.mcp_client = McpClientManager(
        None if settings.is_server else active_mcp_config(settings)
    )
    app.state.tool_registry = UnifiedToolRegistry(app.state.plugin_registry, app.state.mcp_client)
    await app.state.tool_registry.start()
    app.state.task_scheduler = TaskScheduler(tool_registry=app.state.tool_registry)
    app.state.task_scheduler.start()
    try:
        yield
    finally:
        await app.state.task_scheduler.shutdown()
        await app.state.tool_registry.shutdown()


async def server_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # FastAPI's default validation details can include entire submitted credentials.
    return JSONResponse({"detail": "请求参数不符合要求。"}, status_code=422)


def create_app() -> FastAPI:
    settings = get_settings()
    options = (
        {"openapi_url": None, "docs_url": None, "redoc_url": None} if settings.is_server else {}
    )
    app = FastAPI(title=settings.app_name, version=__version__, lifespan=lifespan, **options)
    app.state.changes = WorkspaceChanges()
    app.add_middleware(ChangeMiddleware, changes=app.state.changes)
    app.add_middleware(AccessTokenMiddleware)
    app.add_middleware(AuthResponseHeadersMiddleware)
    if settings.is_server:
        from app.server_http import ServerOriginMiddleware

        app.add_exception_handler(RequestValidationError, server_validation_error)
        app.add_middleware(ServerOriginMiddleware, origin=settings.server_origin)
        app.include_router(auth.session_router, prefix="/api")
    else:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_origin_regex=settings.cors_origin_regex,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
        app.include_router(auth.router, prefix="/api")
    app.include_router(health.router, prefix="/api")
    app.include_router(conversations.router, prefix="/api")
    app.include_router(tasks.router, prefix="/api")
    app.include_router(task_schedules.router, prefix="/api")
    app.include_router(knowledge.router, prefix="/api")
    app.include_router(memory.router, prefix="/api")
    app.include_router(memories.router, prefix="/api")
    app.include_router(workspace.router, prefix="/api")
    app.include_router(transfer.router, prefix="/api")
    app.include_router(history.router, prefix="/api")
    app.include_router(tools.router, prefix="/api")
    app.include_router(mcp.router, prefix="/api")
    return app


app = create_app()
