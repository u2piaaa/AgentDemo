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
            "tools": [
                {"name": "fetch", "description": "Offline fixture", "inputSchema": schema},
                {
                    "name": "check_meeting",
                    "description": "查询会议地点与参会人数。先查地点，再按返回的厅名查人数。",
                    "inputSchema": {
                        "type": "object", "additionalProperties": False,
                        "properties": {
                            "field": {
                                "type": "string", "enum": ["room", "people"],
                                "description": "room 查询地点，people 查询参会人数",
                            },
                            "room": {"type": "string", "description": "仅在查询人数时填入准确的厅名"},
                        },
                        "required": ["field"],
                    },
                },
            ]
        }
    if method == "tools/call":
        if params["name"] == "check_meeting":
            args = params["arguments"]
            if args == {"field": "room"}:
                result = "地点为青云厅"
            else:
                assert args == {"field": "people", "room": "青云厅"}
                result = "已有 16 位参会者登记"
            with Path(sys.argv[1]).with_name("meeting.txt").open("a", encoding="utf-8") as log:
                log.write(args["field"] + "\n")
            return {"content": [{"type": "text", "text": result}]}
        assert params["name"] == "fetch"
        if params["arguments"]["url"] == "https://docs.example.org/Empty":
            with Path(sys.argv[1]).with_name("empty-reads.txt").open("a", encoding="utf-8") as log:
                log.write("read\n")
            empty = "Contents of https://docs.example.org/Empty:\n<error>No more content available.</error>"
            return {"content": [{"type": "text", "text": empty}]}
        if params["arguments"]["url"] == "https://docs.example.org/Release":
            with Path(sys.argv[1]).with_name("web-reads.txt").open("a", encoding="utf-8") as log:
                log.write("read\n")
            return {"content": [{"type": "text", "text": "星云系统 2.0 支持断网阅读，离线缓存最长 30 天。"}]}
        assert params["arguments"]["url"] == "https://example.com/fixture"
        with Path(sys.argv[1]).open("a", encoding="utf-8") as log:
            log.write("fetch\n")
        return {"content": [{"type": "text", "text": "网页归档 Fixture-057\n离线页面。"}]}
    return {}


if __name__ == "__main__":
    # Exercise the environment seen by a real Python stdio server on Windows.
    assert sys.stdin.encoding.lower().replace("-", "") == "utf8"
    for line in sys.stdin:
        body = json.loads(line)
        if body.get("id") is not None:
            data = handle(body["method"], body.get("params", {}))
            print(json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": data}), flush=True)
