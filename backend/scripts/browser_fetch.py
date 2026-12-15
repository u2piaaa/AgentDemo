"""A deterministic stdio MCP server for check_workspace.py. Never visits the URL."""

import json
from pathlib import Path
import sys


def handle(method, params):
    if method == "initialize":
        return {
            "protocolVersion": "2025-11-25",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "offline-smoke", "version": "1"},
        }
    if method == "tools/list":
        schema = {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "max_length": {"type": "integer"},
                "start_index": {"type": "integer"},
                "raw": {"type": "boolean"},
            },
            "required": ["url"],
        }
        return {
            "tools": [{"name": "fetch", "description": "Offline fixture", "inputSchema": schema}]
        }
    if method == "tools/call":
        assert params["name"] == "fetch"
        assert params["arguments"]["url"] == "https://example.com/fixture"
        with Path(sys.argv[1]).open("a", encoding="utf-8") as log:
            log.write("fetch\n")
        return {"content": [{"type": "text", "text": "网页归档 Fixture-057\n离线页面。"}]}
    return {}


if __name__ == "__main__":
    for line in sys.stdin:
        body = json.loads(line)
        if body.get("id") is not None:
            data = handle(body["method"], body.get("params", {}))
            print(json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": data}), flush=True)
