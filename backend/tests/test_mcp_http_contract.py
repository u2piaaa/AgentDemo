"""Run an upstream SDK MCP server over a loopback TCP socket, with no external resources."""
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from mcp.server import MCPServer
import pytest
import uvicorn

from app.agent.runtime import AgentRuntime
from app.local_server import listeners
from app.mcp.client import McpClientManager
from app.mcp.config import McpConfig, McpServerConfig
from app.mcp.registry import UnifiedToolRegistry
from app.models.tool import ToolCall
from app.services.plugin_registry import PluginRegistry
from test_agent_graph import resume
from test_agent_runtime import FakeSession, FakeRag, FakeGateway, collect_events, assistant_messages


@asynccontextmanager
async def serve_catalog(seen, json_response, *, fetch_tool=None):
    app = MCPServer("sdk-transport-check", log_level="WARNING")

    def fetch(url: str) -> str:
        """Return a fixed test page without fetching the supplied URL."""
        seen.append("tool")
        return "Page-Cedar-71"

    app.tool()(fetch_tool or fetch)

    @app.resource("memo://project/handoff")
    def handoff() -> str:
        """Synthetic handoff document."""
        seen.append("resource")
        return "Room-Cedar-71"

    @app.prompt()
    def review() -> str:
        """Synthetic review prompt."""
        seen.append("prompt")
        return "Review-Cedar-71"

    web = app.streamable_http_app(json_response=json_response, stateless_http=True)
    server = uvicorn.Server(uvicorn.Config(
        web, log_config=None, access_log=False, proxy_headers=False, timeout_graceful_shutdown=3
    ))
    with listeners(0) as ports:
        runner = asyncio.create_task(server.serve(sockets=ports))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if runner.done():
                        await runner
                        raise RuntimeError("Could not start the SDK fixture")
                    await asyncio.sleep(0.01)
            yield f"http://127.0.0.1:{ports[0].getsockname()[1]}/mcp"
        finally:
            server.should_exit = True
            await runner


@pytest.mark.asyncio
@pytest.mark.parametrize("json_response", [False, True], ids=["sse", "json"])
async def test_sdk_streamable_approved_tool_and_context(json_response):
    seen = []
    async with serve_catalog(seen, json_response) as address:
        server = McpServerConfig(name="fetch", transport="streamable-http", url=address)
        client = McpClientManager(McpConfig(servers=[server]))
        registry = UnifiedToolRegistry(PluginRegistry(Path(".")), client)

        def runtime():
            return AgentRuntime(
                session=FakeSession(), plugin_registry=registry,
                model_gateway=FakeGateway(), rag_service=FakeRag(),
            )

        try:
            await registry.refresh_mcp_tools()
            assert not registry.list_mcp_errors(), registry.list_mcp_errors()
            assert [t.provider_tool_id for t in registry.list_tools()] == ["fetch"]
            assert [r["uri"] for r in await client.list_resources("fetch")] == ["memo://project/handoff"]
            assert [p["name"] for p in await client.list_prompts("fetch")] == ["review"]
            assert client.list_servers()[0]["protocol_version"]
            chat = runtime()
            await collect_events(chat, "Summarize https://example.org/notice")
            assert not seen
            events = await resume(chat, assistant_messages(chat.session)[-1])
            assert seen == ["tool"]
            assert "Page-Cedar-71" in str(next(data["output"] for name, data in events if name == "tool_result"))
            chat = runtime()
            await collect_events(chat, "Compare @resource(fetch) <memo://project/handoff> and @prompt(fetch) <review>")
            assert seen == ["tool"]
            await resume(chat, assistant_messages(chat.session)[-1])
            assert seen == ["tool", "resource"]
            events = await resume(chat, assistant_messages(chat.session)[-1])
            assert seen == ["tool", "resource", "prompt"]
            assert events[-1][0] == "done"
            assert events[-1][1]["mcp_resources"][0]["text"] == "Room-Cedar-71"
            assert events[-1][1]["mcp_prompts"][0]["content"] == "Review-Cedar-71"
            assert [row.status for row in chat.session.items if isinstance(row, ToolCall)] == [
                "failed", "success", "failed", "success"
            ]
        finally:
            await registry.shutdown()


@pytest.mark.asyncio
async def test_sdk_json_copy_of_structured_fetch_is_not_a_page():
    """The SDK also sends a JSON rendering of a structured result in a text block."""
    seen = []

    def fetch(url: str) -> dict[str, str]:
        """Return synthetic page data or metadata only."""
        seen.append(url)
        if url.endswith("/empty"):
            return {"title": "Only a title", "url": url}
        return {"title": "Announcement", "body": "Contents from the article."}

    async with serve_catalog(seen, True, fetch_tool=fetch) as address:
        server = McpServerConfig(name="fetch", transport="streamable-http", url=address)
        client = McpClientManager(McpConfig(servers=[server]))
        registry = UnifiedToolRegistry(PluginRegistry(Path(".")), client)
        try:
            await registry.refresh_mcp_tools()
            for path in ("empty", "article"):
                url = f"https://example.org/{path}"
                gateway = FakeGateway()
                chat = AgentRuntime(
                    session=FakeSession(), plugin_registry=registry,
                    model_gateway=gateway, rag_service=FakeRag(),
                )
                await collect_events(chat, f"Summarize {url}")
                assert url not in seen
                events = await resume(chat, assistant_messages(chat.session)[-1])
                result = next(data for name, data in events if name == "tool_result")
                assert seen.count(url) == 1
                if path == "empty":
                    assert result["status"] == "failed" and not gateway.stream_calls
                    assert "web_sources" not in events[-1][1]
                else:
                    assert result["status"] == "success"
                    assert result["output"]["content"] == "Contents from the article."
                    assert events[-1][1]["web_sources"][0]["status"] == "read"
        finally:
            await registry.shutdown()
