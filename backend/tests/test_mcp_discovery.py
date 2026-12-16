import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

from app.agent.runtime import AgentRuntime
from app.mcp.client import McpClientManager
from app.mcp.config import McpConfig, McpServerConfig
from app.mcp.references import requested_references
from app.mcp.registry import UnifiedToolRegistry
from app.services.plugin_registry import PluginRegistry
from test_agent_graph import resume
from test_agent_runtime import FakeGateway, FakeRag, FakeSession, assistant_messages, collect_events
from test_mcp_routes import make_client


def registry_for(*services):
    return UnifiedToolRegistry(
        PluginRegistry(Path(".")), McpClientManager(McpConfig(servers=list(services)))
    )


def item(name="lookup"):
    return {"name": name, "inputSchema": {"type": "object"}}


async def test_startup_does_not_wait_for_unrelated_slow_service():
    slow = McpServerConfig(name="slow", transport="http", url="https://example.org")
    ready = McpServerConfig(name="ready", tools=[item()])
    lazy = McpServerConfig(name="lazy", tools=[item()], discovery_mode="on-demand")
    registry = registry_for(slow, ready, lazy)
    started, release = asyncio.Event(), asyncio.Event()
    seen = []

    async def list_tools(name):
        seen.append(name)
        if name == "slow":
            started.set()
            await release.wait()
        return [item()]

    registry.mcp_client.list_tools = list_tools
    async with asyncio.timeout(2):
        await registry.start()
        await started.wait()
        assert registry.get("mcp.ready.lookup")
        assert registry.get("mcp.lazy.lookup") is None
        assert registry.discovery_status("slow")["checking"]
        assert not await registry.ensure_server("slow", timeout=0.01)
        assert registry.discovery_status("slow")["checking"]
        assert await registry.ensure_server("lazy")
        # The direct waiter timing out must not cancel or duplicate the shared discovery.
        release.set()
        assert await registry.ensure_server("slow")
        assert sorted(seen) == ["lazy", "ready", "slow"]
        assert registry.discovery_status("slow")["discovered"]
        assert not registry.discovery_status("slow")["checking"]
    await registry.shutdown()


async def test_forced_refresh_is_single_flight_and_confined_to_one_service():
    first = McpServerConfig(name="alpha", tools=[item("before")])
    second = McpServerConfig(name="beta", tools=[item("stable")])
    registry = registry_for(first, second)
    await registry.start()
    old = registry.get("mcp.beta.stable")
    arrived, proceed = asyncio.Event(), asyncio.Event()
    calls = []

    async def load(name):
        calls.append(name)
        arrived.set()
        await proceed.wait()
        return [item("after")]

    registry.mcp_client.list_tools = load
    first_waiter = asyncio.create_task(registry.refresh_mcp_tools("alpha", force=True))
    await arrived.wait()
    second_waiter = asyncio.create_task(registry.refresh_mcp_tools("alpha", force=True))
    first_waiter.cancel()
    await asyncio.gather(first_waiter, return_exceptions=True)
    assert registry.get("mcp.alpha.before") is not None
    proceed.set()
    await second_waiter
    assert calls == ["alpha"]
    assert registry.get("mcp.alpha.before") is None
    assert registry.get("mcp.alpha.after") is not None
    assert registry.get("mcp.beta.stable") is old
    registry.mcp_client.list_tools = AsyncMock(side_effect=RuntimeError("SENSITIVE server detail"))
    await registry.refresh_mcp_tools("alpha", force=True)
    assert registry.get("mcp.alpha.after") is None
    assert "SENSITIVE" not in str(registry.list_mcp_errors())
    assert registry.get("mcp.beta.stable") is old
    registry.mcp_client.list_tools = AsyncMock(return_value=[item("recovered")])
    await registry.refresh_mcp_tools("alpha", force=True)
    assert registry.get("mcp.alpha.recovered") is not None
    assert not registry.list_mcp_errors()


async def test_shutdown_cancels_discovery_and_rejects_new_work():
    registry = registry_for(McpServerConfig(name="slow"))
    entered, closed = asyncio.Event(), asyncio.Event()

    async def wait(name):
        try:
            entered.set()
            await asyncio.Event().wait()
        finally:
            closed.set()

    registry.mcp_client.list_tools = wait
    await registry.start()
    await asyncio.wait_for(entered.wait(), 1)
    await registry.shutdown()
    assert closed.is_set()
    assert not await registry.ensure_server("slow")


async def test_plain_chat_never_scans_remote_resources_or_prompts():
    server = McpServerConfig(
        name="work", transport="http", url="https://tools.example/mcp", discovery_mode="on-demand"
    )
    registry = registry_for(server)
    client = registry.mcp_client
    client.list_resources = AsyncMock(return_value=[])
    client.list_prompts = AsyncMock(return_value=[])
    client.list_tools = AsyncMock(return_value=[])
    await registry.start()
    runtime = AgentRuntime(
        session=FakeSession(), plugin_registry=registry,
        model_gateway=FakeGateway(), rag_service=FakeRag(),
    )
    result = await collect_events(runtime, "Please introduce this project. Use a warm tone.")
    assert result[-1][0] == "done"
    client.list_resources.assert_not_called()
    client.list_prompts.assert_not_called()
    client.list_tools.assert_not_called()


async def test_explicit_remote_reference_has_approval_and_tool_audit():
    from app.models.tool import ToolCall

    server = McpServerConfig(
        name="work", transport="http", url="https://tools.example/mcp", tools=[item()]
    )
    registry = registry_for(server)
    client = registry.mcp_client
    registry.ensure_server = AsyncMock(return_value=False)
    client.read_resource = AsyncMock(return_value={"contents": [{"text": "Isolated reference"}]})
    client.get_prompt = AsyncMock(return_value={"messages": [{"content": {"text": "Example"}}]})
    session = FakeSession()
    runtime = AgentRuntime(
        session=session, plugin_registry=registry,
        model_gateway=FakeGateway(), rag_service=FakeRag(),
    )
    initial = await collect_events(runtime, "Compare @resource(work) <demo://spec> and @prompt(work) review.")
    assert initial[-1][1]["tool_calls"][-1]["approval_status"] == "pending"
    client.read_resource.assert_not_called()
    client.get_prompt.assert_not_called()
    await resume(runtime, assistant_messages(session)[-1])
    client.read_resource.assert_awaited_once_with("work", "demo://spec")
    client.get_prompt.assert_not_called()
    result = await resume(runtime, assistant_messages(session)[-1])
    client.get_prompt.assert_awaited_once_with("work", "review")
    registry.ensure_server.assert_not_called()
    assert result[-1][1]["mcp_resources"][0]["text"] == "Isolated reference"
    assert result[-1][1]["mcp_prompts"][0]["content"] == "Example"
    assert [row.status for row in session.items if isinstance(row, ToolCall)] == [
        "failed", "success", "failed", "success"
    ]


def test_references_have_exact_server_limits_and_distinct_namespace():
    client = registry_for(
        McpServerConfig(name="work"), McpServerConfig(name="off", enabled=False)
    ).mcp_client
    refs = requested_references(
        "@prompt(off) a @resource(missing) x @prompt(work) x @prompt(work) x "
        "@resource(work) demo://a @resource(work) demo://b @resource(work) demo://c", client
    )
    assert [r["arguments"] for r in refs] == [{"name": "x"}, {"uri": "demo://a"}, {"uri": "demo://b"}]


def test_selected_service_routes_filter_contents_and_validate_names(tmp_path):
    client = make_client(tmp_path, True)
    source = client.app.state.mcp_client.config.servers[0]
    source.resources = [{"name": "note", "uri": "demo://note", "text": "DO NOT SEND"}]
    source.prompts = [{"name": "review", "messages": [{"content": "DO NOT SEND"}]}]
    assert client.post("/api/mcp/refresh?server_name=other").status_code == 404
    assert client.get("/api/mcp/resources?server_name=other").status_code == 404
    data = client.post("/api/mcp/refresh?server_name=static").json()
    assert data[0]["discovered"] and not data[0]["checking"]
    assert data[0]["discovery_ms"] >= 0
    for catalog in ("resources", "prompts"):
        response = client.get(f"/api/mcp/{catalog}?server_name=static")
        assert response.status_code == 200
        assert "DO NOT SEND" not in response.text
        assert response.json()[0]["server_name"] == "static"
