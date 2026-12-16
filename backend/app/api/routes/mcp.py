from fastapi import APIRouter, HTTPException, Request

from app.api.routes.auth import CurrentUser

router = APIRouter(prefix="/mcp", tags=["mcp"])


@router.get("/servers")
async def list_mcp_servers(request: Request, current_user: CurrentUser) -> list[dict]:
    servers = request.app.state.mcp_client.list_servers()
    tool_registry = getattr(request.app.state, "tool_registry", None)
    if tool_registry is None:
        return servers

    errors = tool_registry.list_mcp_errors()
    registered_counts = {server["name"]: 0 for server in servers}
    for tool in tool_registry.list_tools():
        server_name = getattr(tool, "server_name", None)
        if server_name in registered_counts:
            registered_counts[server_name] += 1

    enriched = []
    for server in servers:
        server_name = str(server["name"])
        item = {
            **server, "registered_tool_count": registered_counts.get(server_name, 0),
            **tool_registry.discovery_status(server_name),
        }
        if server_name in errors:
            item["status"] = "error"
            item["error"] = errors[server_name]
        enriched.append(item)
    return enriched


def _service(request: Request, name: str | None):
    if name is not None and not any(
        row["name"] == name and row["status"] != "disabled"
        for row in request.app.state.mcp_client.list_servers()
    ):
        raise HTTPException(404, "MCP 服务不存在或已停用")
    return name


async def _catalog(request: Request, kind: str, server_name: str | None):
    name = _service(request, server_name)
    client = request.app.state.mcp_client
    try:
        items = await (client.list_resources(name) if kind == "resources" else client.list_prompts(name))
    except RuntimeError as exc:
        raise HTTPException(502, "无法读取该服务的目录，请检查连接和权限。") from exc
    # Configured catalogs can contain complete resources and private prompt bodies.
    # Browsing a catalog is distinct from requesting its contents.
    public = ("server_name", "transport", "name", "description", "uri", "mimeType", "arguments")
    return [{k: v for k, v in item.items() if k in public} for item in items]


@router.post("/refresh")
async def refresh_mcp_servers(
    request: Request, current_user: CurrentUser, server_name: str | None = None,
) -> list[dict]:
    await request.app.state.tool_registry.refresh_mcp_tools(_service(request, server_name), force=True)
    return await list_mcp_servers(request, current_user)


@router.get("/resources")
async def list_mcp_resources(
    request: Request, current_user: CurrentUser, server_name: str | None = None,
) -> list[dict]:
    return await _catalog(request, "resources", server_name)


@router.get("/prompts")
async def list_mcp_prompts(
    request: Request, current_user: CurrentUser, server_name: str | None = None,
) -> list[dict]:
    return await _catalog(request, "prompts", server_name)
