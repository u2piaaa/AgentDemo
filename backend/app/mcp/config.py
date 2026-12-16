from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, PrivateAttr, model_validator

from app.core.config import Settings
from app.core.mcp_security import contains_plaintext_mcp_secret, validate_mcp_settings
from app.core.outbound import credential_headers, valid_endpoint, valid_key


class McpServerConfig(BaseModel):
    name: str = Field(pattern=r"^[a-zA-Z0-9_-]+$")
    transport: Literal["stdio", "http", "sse", "streamable-http"] = "stdio"
    command: str | None = None
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    url: str | None = None
    headers: dict[str, str] = Field(default_factory=dict, repr=False)
    _session_headers: dict[str, str] = PrivateAttr(default_factory=dict)
    _desktop: bool = PrivateAttr(False)
    stdio_framing: Literal["jsonl", "content-length"] = "jsonl"
    protocol_mode: Literal["auto", "legacy", "2026-07-28"] = "auto"
    request_timeout_seconds: float = Field(default=30, gt=0, le=300)
    discovery_mode: Literal["background", "on-demand"] = "background"
    discovery_timeout_seconds: float = Field(default=15, gt=0, le=120)
    discovery_cache_seconds: float = Field(default=60, ge=0, le=3600)
    discovery_max_pages: int = Field(default=20, ge=1, le=100)
    discovery_max_items: int = Field(default=1000, ge=1, le=10000)
    max_response_bytes: int = Field(default=2_097_152, ge=1024, le=16_777_216)
    enabled: bool = True
    tools: list[dict[str, Any]] = Field(default_factory=list)
    resources: list[dict[str, Any]] = Field(default_factory=list)
    prompts: list[dict[str, Any]] = Field(default_factory=list)


class McpConfig(BaseModel):
    servers: list[McpServerConfig] = Field(default_factory=list, max_length=64)
    discovery_concurrency: int = Field(default=4, ge=1, le=16)

    @model_validator(mode="after")
    def unique_names(self):
        names = [server.name.casefold() for server in self.servers]
        if len(names) != len(set(names)):
            raise ValueError("MCP server names must be unique")
        return self


def active_mcp_config(settings: Settings) -> McpConfig:
    """Apply policy before reading private files, starting processes or discovering tools."""
    if not settings.mcp_client_active:
        return McpConfig()
    validate_mcp_settings(settings)
    config = load_mcp_config(settings.mcp_config_path)
    # Native connections never replace an operator-defined command, endpoint or disabled entry.
    existing = {s.name.casefold() for s in config.servers}
    for entry in settings.desktop_mcp_services:
        if entry.name.casefold() in existing or len(config.servers) >= 64:
            continue
        server = McpServerConfig(name=entry.name, transport="streamable-http", url=entry.url)
        server._desktop = True
        if not valid_endpoint(entry.url) or (entry.api_key and not valid_key(entry.api_key)):
            server.enabled = False
        else:
            server._session_headers = credential_headers(entry.api_key, entry.auth)
        config.servers.append(server)
        existing.add(entry.name.casefold())
    for server in config.servers:
        if not settings.permits_mcp_server(server.name) or (
            server.transport not in settings.mcp_allowed_transports
        ) or (server.transport != "stdio" and server.url and not valid_endpoint(server.url)):
            server.enabled = False
    return config


def load_mcp_config(path: Path) -> McpConfig:
    if not path.exists():
        return McpConfig()
    raw = json.loads(path.read_text(encoding="utf-8"))
    if contains_plaintext_mcp_secret(raw):
        raise ValueError("MCP config contains plaintext secret fields")
    servers = raw.get("servers", [])
    if isinstance(servers, dict):
        servers = [{"name": name, **value} for name, value in servers.items()]
    servers = [_resolve_server_command(server, path.parent) for server in servers]
    return McpConfig(servers=servers, discovery_concurrency=raw.get("discovery_concurrency", 4))


def _resolve_server_command(server: dict[str, Any], base_dir: Path) -> dict[str, Any]:
    command = server.get("command")
    if not isinstance(command, str):
        return server
    if "/" not in command and "\\" not in command:
        return server
    command_path = Path(command)
    if command_path.is_absolute():
        return server
    return {**server, "command": str((base_dir / command_path).resolve())}
