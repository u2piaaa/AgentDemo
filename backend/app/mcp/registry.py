"""Service-scoped MCP discovery and atomic tool snapshots."""

from __future__ import annotations

import asyncio
from time import monotonic

from app.mcp.client import McpClientManager
from app.mcp.tools import mcp_tool_to_registered_tool
from app.mcp.references import reference_tool
from app.services.plugin_registry import PluginRegistry, RegisteredTool


class UnifiedToolRegistry:
    def __init__(
        self, plugin_registry: PluginRegistry, mcp_client: McpClientManager | None = None
    ) -> None:
        self.plugin_registry = plugin_registry
        self.mcp_client = mcp_client
        self._snapshots: dict[str, dict[str, RegisteredTool]] = {}
        self._mcp_errors: dict[str, str] = {}
        self._pending: dict[str, asyncio.Task] = {}
        self._latency: dict[str, int] = {}
        self._closing = False

    def _servers(self):
        return {
            server.name: server for server in self.mcp_client.config.servers if server.enabled
        } if self.mcp_client else {}

    async def start(self):
        """Eagerly expose local declarations. Never wait for an optional transport on boot."""
        static = []
        for name, server in self._servers().items():
            if server.discovery_mode == "on-demand":
                continue
            task = self._schedule(name)
            if server.tools:
                static.append(task)
        if static:
            await asyncio.gather(*static)

    async def shutdown(self):
        self._closing = True
        tasks = list(self._pending.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._pending.clear()

    def _schedule(self, name: str, *, force=False) -> asyncio.Task:
        # No await between checking and inserting. Shared by startup, direct routes
        # and the inspector. Cancellation by one waiter cannot cancel another user's refresh.
        existing = self._pending.get(name)
        if existing and not existing.done():
            return existing
        if force:
            self.mcp_client.invalidate_catalogs(name)
        task = asyncio.create_task(self._refresh_one(name), name=f"mcp.tools.{name}")
        self._pending[name] = task
        return task

    async def _refresh_one(self, name: str):
        started = monotonic()
        tools = {}
        try:
            server = self._servers()[name]
            for definition in await self.mcp_client.list_tools(name):
                registered = mcp_tool_to_registered_tool(
                    server_name=name, tool=definition, client=self.mcp_client,
                    transport=server.transport,
                )
                key = registered.manifest.name
                if key in tools or self.plugin_registry.get(key):
                    raise ValueError("Ambiguous tool identifier")
                tools[key] = registered
        except asyncio.CancelledError:
            raise
        except Exception:
            # Transport errors have already been scrubbed by the client. Never
            # forward arbitrary exception text or keep calling a stale tool.
            status = next((s for s in self.mcp_client.list_servers() if s["name"] == name), {})
            self._mcp_errors[name] = status.get("error") or f"MCP server {name}: invalid tool catalog"
            self._snapshots.pop(name, None)
        else:
            self._snapshots[name] = tools
            self._mcp_errors.pop(name, None)
        finally:
            self._latency[name] = int(1000 * (monotonic() - started))
            self._pending.pop(name, None)

    async def refresh_mcp_tools(self, server_name: str | None = None, *, force=False) -> None:
        if self._closing:
            return
        names = [n for n in self._servers() if server_name is None or n == server_name]
        await asyncio.gather(*(asyncio.shield(self._schedule(n, force=force)) for n in names))

    async def ensure_server(self, name: str, *, timeout: float = 2.0) -> bool:
        """Wait for the selected service only. A slow discovery can still complete later."""
        if self._closing or name not in self._servers():
            return False
        if name not in self._pending:
            if name in self._snapshots:
                return True
            if name in self._mcp_errors:
                return False  # manual refresh is available, no retries during regular chat
        try:
            async with asyncio.timeout(timeout):
                await asyncio.shield(self._schedule(name))
        except TimeoutError:
            return False
        return name in self._snapshots

    def discovery_status(self, server_name: str) -> dict:
        return {
            "checking": server_name in self._pending,
            "discovered": server_name in self._snapshots,
            "discovery_ms": self._latency.get(server_name),
        }

    def list_tools(self) -> list[RegisteredTool]:
        tools = list(self.plugin_registry.list_tools())
        for snapshot in self._snapshots.values():
            tools.extend(snapshot.values())
        return sorted(tools, key=lambda item: item.manifest.name)

    def get(self, name: str) -> RegisteredTool | None:
        if name.startswith("mcp_ref."):
            return reference_tool(self.mcp_client, name)
        if name.startswith("mcp."):
            server = name.split(".", 2)[1]
            return self._snapshots.get(server, {}).get(name)
        return self.plugin_registry.get(name)

    def list_mcp_errors(self) -> dict[str, str]:
        return dict(self._mcp_errors)
