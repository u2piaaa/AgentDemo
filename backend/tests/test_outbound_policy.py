import json

import pytest

from app.core.config import Settings
from app.mcp.config import active_mcp_config
from app.mcp.client import McpClientManager
from app.mcp.registry import UnifiedToolRegistry
from app.services.plugin_registry import PluginRegistry


@pytest.mark.parametrize("setting", [
    {"mcp_enabled": False}, {"mcp_client_enabled": False}, {"mcp_server_names": []},
    {"mcp_access_policy": "disabled"},
])
async def test_off_skips_even_reading_mcp_files_or_refreshing(tmp_path, setting):
    config = tmp_path / "broken.json"
    config.write_text("unavailable")
    settings = Settings(_env_file=None, mcp_config_path=config, **setting)
    client = McpClientManager(active_mcp_config(settings))
    registry = UnifiedToolRegistry(PluginRegistry(tmp_path), client)
    assert not settings.permits_mcp_server("github")
    await registry.refresh_mcp_tools()
    assert client.list_servers() == registry.list_tools() == []


async def test_mcp_permissions_are_applied_before_transport_and_discovery(tmp_path, monkeypatch):
    config = tmp_path / "servers.json"
    config.write_text(json.dumps({"servers": {
        "fetch": {"command": "not-run", "transport": "stdio"},
        "old": {"transport": "sse", "url": "https://old.example/mcp"},
        "other": {"command": "not-run", "transport": "stdio"},
        "plain": {"transport": "http", "url": "http://remote.example/mcp"},
        "disabled": {"transport": "stdio", "command": "not-run", "enabled": False},
    }}))
    settings = Settings(_env_file=None, mcp_config_path=config,
                        mcp_server_names=["fetch", "old", "plain", "disabled"])
    client = McpClientManager(active_mcp_config(settings))
    registry = UnifiedToolRegistry(PluginRegistry(tmp_path), client)
    calls = []

    async def discover(name):
        calls.append(name)
        return []

    monkeypatch.setattr(client, "list_tools", discover)
    await registry.refresh_mcp_tools()
    assert calls == ["fetch"]
    states = {s["name"]: s["status"] for s in client.list_servers()}
    assert {k for k, v in states.items() if v == "disabled"} == {"old", "other", "plain", "disabled"}
