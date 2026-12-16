"""Explicit MCP context references. Catalogs are not scanned during ordinary chat."""

from __future__ import annotations

from pathlib import Path
import re
from typing import TYPE_CHECKING

from app.mcp.resources import extract_mcp_resource_text
from app.services.plugin_registry import PluginManifest, RegisteredTool, TOOL_PROVIDER_MCP_SERVER

if TYPE_CHECKING:
    from app.mcp.client import McpClientManager


# Non-tool MCP operations use a separate, reserved internal namespace. No server
# can assign itself this dispatch path through tools/list.
_REFERENCE = re.compile(
    r"(?<![\w@])@(resource|prompt)\(([\w-]+)\)\s+(?:<([^<>\r\n]+)>|([^\s<>]+))"
)
_RESOURCE_URI = re.compile(r"\bmcp://([a-zA-Z0-9_-]+)/[^\s<>\x22]+")
_TRAILING = ".,;!?。！？，；、）】」）)'"
_OPERATIONS = {"resource": ("resources/read", "uri"), "prompt": ("prompts/get", "name")}


def requested_references(message: str, client: McpClientManager | None) -> list[dict]:
    if not client or not getattr(client, "config", None):
        return []
    allowed = {s.name: s for s in client.config.servers if s.enabled}
    targets = []
    seen = set()

    def add(kind, name, value):
        key = (name, kind, value)
        if name in allowed and key not in seen and 0 < len(value) <= 2048 and len(targets) < 3:
            seen.add(key)
            targets.append({
                "tool": f"mcp_ref.{name}.{kind}",
                "arguments": {_OPERATIONS[kind][1]: value},
            })

    for match in _REFERENCE.finditer(message):
        kind, name, bracketed, token = match.groups()
        add(kind, name, bracketed or token.rstrip(_TRAILING))
    # A legacy mcp://SERVER/... link also selects that server. Preserve explicit
    # inline prompt names from that same local config without calling prompts/list.
    for match in _RESOURCE_URI.finditer(_REFERENCE.sub(" ", message)):
        name = match.group(1)
        add("resource", name, match.group(0).rstrip(_TRAILING))
        server = allowed.get(name)
        if server is None:
            continue
        for prompt in server.prompts:
            label = prompt.get("name")
            if not label or not prompt.get("messages") or any(
                a.get("required") for a in prompt.get("arguments", ()) if isinstance(a, dict)
            ):
                continue
            if re.search(rf"(?<!\w){re.escape(label)}(?!\w)", message):
                add("prompt", name, label)
    return targets


def reference_tool(client: McpClientManager | None, key: str) -> RegisteredTool | None:
    parts = key.split(".")
    if not client or len(parts) != 3 or parts[0] != "mcp_ref" or parts[2] not in _OPERATIONS:
        return None
    _, name, kind = parts
    server = next((s for s in client.config.servers if s.name == name and s.enabled), None)
    if not server:
        return None
    operation, field = _OPERATIONS[kind]
    remote = bool(server.command or server.url)
    return RegisteredTool(
        manifest=PluginManifest(
            name=key, description=f"Read one MCP {kind} from {name}",
            permission="network" if remote else "read",
            requires_confirmation=remote,
            parameters={
                "type": "object",
                "properties": {field: {"type": "string", "minLength": 1, "maxLength": 2048}},
                "required": [field], "additionalProperties": False,
            },
            entrypoint=f"mcp:{operation}",
        ),
        handler=None, base_dir=Path("."), provider=TOOL_PROVIDER_MCP_SERVER,
        provider_tool_id=operation, transport=server.transport, server_name=name, client=client,
        operation=operation,
    )


async def read_reference(tool: RegisteredTool, arguments: dict) -> dict:
    if tool.operation == "resources/read":
        uri = arguments["uri"]
        resource = await tool.client.read_resource(tool.server_name, uri)
        text = extract_mcp_resource_text(resource)
        if not text:
            raise ValueError("MCP resource did not contain text")
        return {"uri": uri, "name": str(resource.get("name") or uri), "text": text}
    if tool.operation == "prompts/get":
        name = arguments["name"]
        prompt = await tool.client.get_prompt(tool.server_name, name)
        text = extract_mcp_resource_text({"contents": prompt.get("messages", [])})
        if not text:
            raise ValueError("MCP prompt did not contain text")
        return {"name": name, "content": text}
    raise ValueError("Unsupported MCP context operation")
