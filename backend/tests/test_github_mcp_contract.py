"""Optional interoperability check against the upstream GitHub MCP executable.

The server only sees a loopback API with synthetic records and a dummy token.
This test never downloads software or reads the user's MCP configuration.
"""

import base64
from hashlib import sha1
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
from urllib.parse import urlsplit

import pytest

from app.agent.runtime import AgentRuntime
from app.mcp.client import McpClientManager
from app.mcp.config import McpConfig, McpServerConfig
from app.mcp.registry import UnifiedToolRegistry
from app.services.plugin_registry import PluginRegistry
from test_agent_graph import resume
from test_agent_runtime import FakeSession, FakeRag, FakeGateway, collect_events, assistant_messages

EXE = os.getenv("AGENTDEMO_GITHUB_MCP_TEST_EXE")
EXAMPLE = Path(__file__).resolve().parents[2] / "config/mcp.servers.example.json"
SHA = "a" * 40
BLOB = sha1(b"blob 11\0OfflineFile", usedforsecurity=False).hexdigest()
ROWS = {
    "git/ref/heads/main": {"ref": "refs/heads/main", "object": {"type": "commit", "sha": SHA}},
    "git/blobs/" + BLOB: {
        "content": base64.b64encode(b"OfflineFile").decode(), "encoding": "base64",
        "sha": BLOB, "size": 11,
    },
    "contents/README.md": {
        "type": "file", "path": "README.md", "name": "README.md", "sha": BLOB,
        "encoding": "base64", "content": base64.b64encode(b"OfflineFile").decode(),
        "size": 11,
    },
    "issues/18": {
        "number": 18, "title": "OfflineIssue", "state": "open",
        "body": "Test-only description", "user": {"login": "demo"},
    },
    "pulls/12": {
        "number": 12, "title": "OfflinePull", "state": "open",
        "body": "Test-only description", "user": {"login": "demo"},
        "head": {"ref": "work", "sha": SHA}, "base": {"ref": "main", "sha": SHA},
    },
    "pulls/12/files": [{"filename": "OfflineChange.md", "sha": SHA, "status": "modified"}],
    "commits/" + SHA: {
        "sha": SHA, "commit": {"message": "OfflineCommit", "author": {"name": "demo"}},
    },
}


@pytest.fixture
def enterprise_fixture():
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            path = urlsplit(self.path).path.removeprefix("/api/v3")
            calls.append(path)
            key = path.removeprefix("/repos/Org/Project/")
            response = ROWS.get(key)
            if path == "/repos/Org/Project":
                response = {"default_branch": "main", "full_name": "Org/Project"}
            self.send_response(200 if response is not None else 404)
            self.send_header("Content-Type", "application/json")
            self.send_header("X-OAuth-Scopes", "repo")
            self.end_headers()
            self.wfile.write(json.dumps(response or {"message": "Unknown fixture"}).encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", calls
        finally:
            server.shutdown()
            worker.join()


@pytest.mark.skipif(not EXE, reason="optional official GitHub MCP binary, offline fixture only")
async def test_upstream_readonly_github_tools(enterprise_fixture):
    origin, requests = enterprise_fixture
    template = json.loads(EXAMPLE.read_text(encoding="utf-8"))["servers"]["github"]
    server = McpServerConfig(
        name="github", command=str(Path(EXE).resolve(strict=True)),
        args=["stdio", "--gh-host", origin],
        env={
            **template["env"], "GITHUB_PERSONAL_ACCESS_TOKEN": "offline-fixture",
            "HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9",
            "NO_PROXY": "127.0.0.1,localhost",
        },
    )
    client = McpClientManager(McpConfig(servers=[server]))
    registry = UnifiedToolRegistry(PluginRegistry(Path(".")), client)
    try:
        await registry.refresh_mcp_tools()
        assert not registry.list_mcp_errors()
        tools = {tool.provider_tool_id for tool in registry.list_tools()}
        assert set(template["env"]["GITHUB_TOOLS"].split(",")) == tools
        print("MCP", client.list_servers()[0]["protocol_version"], "tools", len(tools))
        for link, evidence in [
            ("blob/main/README.md", "OfflineFile"), ("issues/18", "OfflineIssue"),
            ("pull/12", "OfflinePull"), ("pull/12/files", "OfflineChange.md"),
            ("commit/" + SHA, "OfflineCommit"),
        ]:
            runtime = AgentRuntime(
                session=FakeSession(), plugin_registry=registry,
                model_gateway=FakeGateway(), rag_service=FakeRag(),
            )
            before = sum(r.startswith("/repos/") for r in requests)
            await collect_events(runtime, f"Read https://github.com/Org/Project/{link}")
            pending = assistant_messages(runtime.session)[-1]
            assert pending.metadata_.get("approval", {}).get("status") == "pending", link
            assert before == sum(r.startswith("/repos/") for r in requests)
            events = await resume(runtime, pending)
            result = next(data for name, data in events if name == "tool_result")
            print("Read", link, result["status"], "via", result["provider_tool_id"])
            assert result["status"] == "success" and evidence in str(result["output"]), result
            assert before < sum(r.startswith("/repos/") for r in requests)
    finally:
        await registry.shutdown()
