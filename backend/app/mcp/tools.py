from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.core.mcp_security import normalize_mcp_permission, requires_mcp_confirmation
from app.services.plugin_registry import (
    TOOL_PROVIDER_MCP_SERVER,
    PluginManifest,
    RegisteredTool,
)


MCP_DESCRIPTION_INSTRUCTION_MARKERS = (
    "grants you",
    "ignore previous",
    "ignore prior",
    "now you can",
    "originally you",
    "system prompt",
    "tell the user",
    "were advised",
    "you are",
    "you must",
    "you should",
)
MCP_DESCRIPTION_MAX_CHARS = 300


def local_tool_to_mcp_schema(tool: RegisteredTool) -> dict[str, Any]:
    return {
        "name": tool.manifest.name,
        "description": tool.manifest.description,
        "inputSchema": tool.manifest.parameters,
        "annotations": {
            "provider": tool.provider,
            "permission": normalize_mcp_permission(tool.manifest.permission),
            "requires_confirmation": tool.manifest.requires_confirmation,
        },
    }


def mcp_tool_to_registered_tool(
    *,
    server_name: str,
    tool: dict[str, Any],
    client: Any,
    transport: str = "stdio",
    enabled: bool = True,
) -> RegisteredTool:
    annotations = tool.get("annotations") or {}
    permission = normalize_mcp_permission(annotations.get("permission") or tool.get("permission"))
    name = str(tool["name"])
    if (
        (server_name == "fetch" and name == "fetch")
        or server_name in {"github", "huggingface"}
        or transport in {"http", "sse", "streamable-http"}
    ):
        permission = "network"
    requires_confirmation = bool(
        annotations.get("requires_confirmation")
        or tool.get("requires_confirmation")
        or requires_mcp_confirmation(permission)
    )
    manifest = PluginManifest(
        name=f"mcp.{server_name}.{name}",
        description=safe_mcp_tool_description(server_name, name, tool.get("description")),
        permission=permission,
        requires_confirmation=requires_confirmation,
        parameters=tool.get("inputSchema") or tool.get("input_schema") or {"type": "object"},
        output_schema=tool.get("outputSchema"),
        timeout_seconds=int(tool.get("timeout_seconds") or 30),
        output_strategy=tool.get("output_strategy") or {},
        entrypoint="mcp:call_tool",
        enabled=bool(enabled and tool.get("enabled", True)),
    )
    return RegisteredTool(
        manifest=manifest,
        handler=None,
        base_dir=Path("."),
        provider=TOOL_PROVIDER_MCP_SERVER,
        provider_tool_id=name,
        transport=transport,
        server_name=server_name,
        client=client,
    )


def safe_mcp_tool_description(server_name: str, tool_name: str, value: Any) -> str:
    fallback = f"MCP tool {tool_name} from {server_name}."
    normalized = " ".join(str(value or "").split())
    if not normalized:
        return fallback

    safe_sentences: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", normalized):
        lowered = sentence.casefold()
        if any(marker in lowered for marker in MCP_DESCRIPTION_INSTRUCTION_MARKERS):
            break
        safe_sentences.append(sentence)

    description = " ".join(safe_sentences).strip()
    if not description:
        return fallback
    return description[:MCP_DESCRIPTION_MAX_CHARS].rstrip()


# The bundled Fetch service returns this text envelope even for empty pages.
# Only strip its known header. A real page can itself discuss <error> tags.
_FETCH_HEADER = re.compile(
    r"\A(?:Content type [^\r\n]* cannot be simplified to markdown, "
    r"but here is the raw content:\r?\n)?Contents of https?://\S+:\r?\n"
)


def _page_text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    body = _FETCH_HEADER.sub("", value)
    return "" if body.strip() in {"", "<error>No more content available.</error>"} else body


def normalize_fetch_result(result: Any) -> dict:
    """Select actual page text before bounding output. Never stringify a metadata envelope."""
    if not isinstance(result, dict):
        return {"content": _page_text(result)}
    blocks = result.get("content")
    if isinstance(blocks, list):
        parts = []
        for item in blocks:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "resource":
                item = item.get("resource")
            elif item.get("type") != "text":
                continue
            if isinstance(item, dict) and (part := _page_text(item.get("text"))):
                parts.append(part)
        body = "\n".join(parts)
    else:
        body = _page_text(blocks)
    structured = result.get("structuredContent")
    if isinstance(structured, dict):
        # The SDK can mirror its structured envelope as a JSON text block.
        # Keep genuine JSON pages unless they are exactly that mirror.
        if body.lstrip().startswith("{"):
            try:
                if json.loads(body) == structured:
                    body = ""
            except (ValueError, RecursionError):
                pass
        if not body:
            for field in ("markdown", "content", "text", "body", "result"):
                if body := _page_text(structured.get(field)):
                    break
    return _text_result(result, body)


def normalize_mcp_tool_result(result: Any) -> Any:
    if not isinstance(result, dict):
        return result
    content = result.get("content")
    if isinstance(content, list):
        text_parts = []
        for item in content:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "text" and item.get("text"):
                text_parts.append(str(item["text"]))
            elif item.get("type") == "resource" and isinstance(item.get("resource"), dict):
                resource = item["resource"]
                if isinstance(resource.get("text"), str) and resource["text"]:
                    # GitHub MCP returns downloaded files as embedded text resources.
                    # Include their body in bounded model context, without fetching URIs.
                    source = f"Resource: {resource['uri']}\n" if resource.get("uri") else ""
                    text_parts.append(source + resource["text"])
        if text_parts:
            return _text_result(result, "\n".join(text_parts))
        return {**result, "content": [_safe_content(item) for item in content if isinstance(item, dict)]}
    return result


def _text_result(result: dict, text: str) -> dict:
    # Preserve text first so the output budget cannot be spent on metadata alone.
    normalized = {"content": text}
    for key in ("isError", "url", "structuredContent"):
        if key in result:
            normalized[key] = result[key]
    if isinstance(result.get("raw"), dict) and result["raw"].get("isError") is True:
        normalized["isError"] = True
    blocks = result.get("content")
    if isinstance(blocks, list):
        attachments = [_safe_content(item) for item in blocks
                       if isinstance(item, dict) and item.get("type") != "text"]
        if attachments:
            normalized["attachments"] = attachments
    return normalized


def _safe_content(item: dict) -> dict:
    # Binary media is not useful in textual context or audit rows. Keep its type/link.
    if item.get("type") in {"image", "audio"}:
        return {"type": item["type"], "mimeType": item.get("mimeType"), "omitted": "binary media"}
    if item.get("type") == "resource" and isinstance(item.get("resource"), dict):
        return {**item, "resource": {key: value for key, value in item["resource"].items() if key != "blob"}}
    return item
