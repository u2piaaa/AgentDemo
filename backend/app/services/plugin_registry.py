import importlib.util
import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, Field, ValidationError

from app.schemas import ToolManifestRead
from app.services.web_search import get_search_provider, search_web

TOOL_PROVIDER_LOCAL_PLUGIN = "local_plugin"
TOOL_PROVIDER_MCP_SERVER = "mcp_server"


class PluginManifest(BaseModel):
    name: str = Field(pattern=r"^[a-zA-Z0-9_.-]+$")
    description: str
    permission: str = "safe"
    requires_confirmation: bool = False
    parameters: dict[str, Any] = Field(default_factory=lambda: {"type": "object"})
    output_schema: dict[str, Any] | None = None
    timeout_seconds: int = Field(default=30, gt=0, le=300)
    output_strategy: dict[str, Any] = Field(default_factory=dict)
    entrypoint: str
    enabled: bool = True


@dataclass
class RegisteredTool:
    manifest: PluginManifest
    handler: Callable[..., Any] | None
    base_dir: Path
    provider: str = TOOL_PROVIDER_LOCAL_PLUGIN
    provider_tool_id: str | None = None
    transport: str = "python"
    server_name: str | None = None
    client: Any = None
    code_digest: str | None = None
    operation: str = "tools/call"

    def is_server_search(self) -> bool:
        # A matching name alone could also describe a plugin or an MCP action.
        return (
            self.provider == TOOL_PROVIDER_LOCAL_PLUGIN
            and self.manifest.name == "web_search"
            and self.handler is search_web
        )

    def to_read_model(self) -> ToolManifestRead:
        return ToolManifestRead(
            name=self.manifest.name,
            description=self.manifest.description,
            permission=self.manifest.permission,
            provider=self.provider,
            provider_tool_id=self.provider_tool_id or self.manifest.name,
            transport=self.transport,
            server_name=self.server_name,
            requires_confirmation=self.manifest.requires_confirmation,
            enabled=self.manifest.enabled,
            parameters=self.manifest.parameters,
            output_schema=self.manifest.output_schema,
            timeout_seconds=self.manifest.timeout_seconds,
            output_strategy=self.manifest.output_strategy,
        )


class PluginRegistry:
    def __init__(self, plugin_dir: Path, *, server: bool = False) -> None:
        self.plugin_dir = plugin_dir
        self._server = server
        self._tools: dict[str, RegisteredTool] = {}

    def load(self) -> None:
        self._tools.clear()
        if self._server:
            if not get_search_provider().problem:
                self._load_server_search()
            return
        if not self.plugin_dir.exists():
            return
        for manifest_path in self.plugin_dir.glob("*/manifest.json"):
            try:
                tool = self._load_manifest(manifest_path)
            except (ValidationError, ImportError, AttributeError, OSError, json.JSONDecodeError):
                continue
            self._tools[tool.manifest.name] = tool

    def _load_server_search(self) -> None:
        """Use the public search schema, never plugin discovery or an external entrypoint."""
        path = self.plugin_dir / "web_search" / "manifest.json"
        try:
            if path.resolve() != self.plugin_dir.resolve() / "web_search" / "manifest.json":
                return
            manifest = PluginManifest.model_validate_json(path.read_bytes())
            if (
                not manifest.enabled
                or manifest.name != "web_search"
                or manifest.entrypoint != "tool.py:run"
            ):
                return
            digest = sha256(Path(__file__).with_name("web_search.py").read_bytes()).hexdigest()
        except (OSError, RuntimeError, ValidationError):
            return
        manifest.requires_confirmation = True
        self.register_tool(RegisteredTool(manifest, search_web, path.parent, code_digest=digest))

    def register_tool(self, tool: RegisteredTool) -> None:
        if self._server and not tool.is_server_search():
            return
        self._tools[tool.manifest.name] = tool

    def list_tools(self) -> list[RegisteredTool]:
        return sorted(self._tools.values(), key=lambda item: item.manifest.name)

    def get(self, name: str) -> RegisteredTool | None:
        return self._tools.get(name)

    def _load_manifest(self, manifest_path: Path) -> RegisteredTool:
        manifest = PluginManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
        module_path_text, function_name = manifest.entrypoint.split(":", 1)
        module_path = manifest_path.parent / module_path_text
        spec = importlib.util.spec_from_file_location(f"plugin_{manifest.name}", module_path)
        if spec is None or spec.loader is None:
            raise ImportError(f"Cannot load plugin module {module_path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        handler = getattr(module, function_name)
        return RegisteredTool(
            manifest=manifest, handler=handler, base_dir=manifest_path.parent,
            code_digest=sha256(module_path.read_bytes()).hexdigest(),
        )
