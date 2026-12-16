import asyncio
import json
from pathlib import Path

import httpx
import pytest

from app.agent.tool_selection import alias, explicitly_named, shortlist
from app.services.model_gateway import ModelGateway
from app.services.plugin_registry import PluginManifest, RegisteredTool
from app.services.tool_protocols import (
    Function, InvalidToolDecision, parse_arguments, read_decision,
)
from test_service_protocols import config

ACTION = Function("read_note", "Read a note", {
    "type": "object", "required": ["name"],
    "properties": {"name": {"type": "string"}, "page": {"type": "integer"}},
})
MESSAGES = [{"role": "system", "content": "pick one"}, {"role": "user", "content": "find pdf"}]
FUNCTION = {"name": "read_note", "arguments": '{"name":"pdf"}'}
CALL = {"type": "function", "function": FUNCTION, "id": "one"}
CHOICE = {
    "finish_reason": "tool_calls",
    "message": {"content": "discard private reasoning", "tool_calls": [CALL]},
}
RESPONSE_CALL = {**FUNCTION, "type": "function_call", "status": "completed", "call_id": "one"}
MESSAGE_CALL = {"type": "tool_use", "name": "read_note", "id": "one", "input": {"name": "pdf"}}


@pytest.mark.parametrize(("protocol", "reply"), [
    ("chat-completions", {"choices": [CHOICE]}),
    ("responses", {"status": "completed", "output": [{"type": "reasoning"}, RESPONSE_CALL]}),
    ("messages", {"stop_reason": "tool_use", "content": [MESSAGE_CALL]}),
])
async def test_structured_tool_wire_formats(protocol, reply):
    async def transport(request):
        assert request.headers["accept"] == "application/json"
        data = json.loads(request.content)
        assert data["stream"] is False
        assert data["model"] == "first"
        tool = data["tools"][0]
        if protocol == "messages":
            assert request.url.path == "/v1/messages" and request.headers["x-api-key"] == "secret-1"
            assert data["tool_choice"]["disable_parallel_tool_use"]
            assert tool["input_schema"] == ACTION.parameters
        else:
            assert request.headers["authorization"] == "Bearer secret-1"
            assert data["parallel_tool_calls"] is False
            if protocol == "responses":
                assert request.url.path == "/v1/responses" and data["store"] is False
                assert tool["parameters"] == ACTION.parameters and tool["strict"] is False
            else:
                assert request.url.path == "/v1/chat/completions"
                assert tool["function"]["parameters"] == ACTION.parameters
        return httpx.Response(200, json=reply)

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
        gateway = ModelGateway(config(llm_options={"protocol": protocol}), client=client)
        proposal = await gateway.decide_tool(MESSAGES, [ACTION])
    assert proposal.tool_name == "read_note"
    assert proposal.arguments == {"name": "pdf"}
    assert "private" not in str(proposal)


@pytest.mark.parametrize(("protocol", "reply"), [
    ("chat-completions", {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(CALL)}}]}),
    ("messages", {"stop_reason": "end_turn", "content": [{"type": "text", "text": "<invoke/>"}]}),
    ("responses", {"status": "completed", "output": [{"type": "message", "content": "tool_call"}]}),
])
def test_model_prose_never_becomes_a_decision(protocol, reply):
    assert read_decision(protocol, reply, {"read_note"}).no_tool


@pytest.mark.parametrize(("protocol", "reply"), [
    ("chat-completions", {"choices": [{**CHOICE, "finish_reason": "length"}]}),
    ("chat-completions", {"choices": [CHOICE, CHOICE]}),
    ("chat-completions", {"choices": [{**CHOICE, "message": {"tool_calls": [CALL, CALL]}}]}),
    ("chat-completions", {"choices": [{"finish_reason": "stop", "message": {"function_call": CALL}}]}),
    ("messages", {"stop_reason": "tool_use", "content": [MESSAGE_CALL, MESSAGE_CALL]}),
    ("messages", {"stop_reason": "tool_use", "content": [{**MESSAGE_CALL, "input": "not an object"}]}),
    ("messages", {"stop_reason": "max_tokens", "content": [MESSAGE_CALL]}),
    ("responses", {"status": "failed", "output": [RESPONSE_CALL]}),
    ("responses", {"status": "completed", "output": [{**RESPONSE_CALL, "status": "incomplete"}]}),
    ("responses", {"status": "completed", "output": [RESPONSE_CALL, RESPONSE_CALL]}),
    ("responses", {"status": "completed", "output": [{**RESPONSE_CALL, "name": "unknown"}]}),
    ("responses", {"status": "completed", "output": [{"type": "web_search_call"}]}),
])
def test_invalid_or_multiple_calls_fail_closed(protocol, reply):
    with pytest.raises(InvalidToolDecision):
        read_decision(protocol, reply, {"read_note"})


@pytest.mark.parametrize("raw", [
    "[1]", "{", '{"a":1,"a":2}', '{"v":NaN}', {"long": "a" * 9000},
    {"nested": [[[[[[[[[[[[[12]]]]]]]]]]]]]}, {"a": "\x00"}, {"n": list(range(150))},
])
def test_limits_apply_to_arbitrary_tool_arguments(raw):
    with pytest.raises(InvalidToolDecision):
        parse_arguments(raw)


async def test_planner_shares_total_time_budget_and_never_leaks_response():
    async def slow(request):
        await asyncio.sleep(10)

    async with httpx.AsyncClient(transport=httpx.MockTransport(slow)) as client:
        gateway = ModelGateway(config(agent_planner_timeout_seconds=0.01), client)
        with pytest.raises(TimeoutError):
            await gateway.decide_tool(MESSAGES, [ACTION])


def test_many_tools_use_bounded_list_unique_aliases_and_no_private_defaults():
    def make(name):
        return RegisteredTool(
            PluginManifest(
                name=name, description="查询会议记录", entrypoint="mcp:call_tool",
                parameters={"type": "object", "properties": {
                    "topic": {"type": "string", "default": "private fixture"},
                }},
            ), handler=None, base_dir=Path("."), server_name="team", provider_tool_id=name.split(".")[-1],
        )
    tools = [make(f"mcp.team.action{i}") for i in range(270)]
    tools[-1].manifest.enabled = False
    tools[-2].manifest.parameters = {"$ref": "https://example.test/schema"}
    tools[-3].manifest.parameters = {"type": "object", "description": "a" * 24000}
    target = tools[-4]
    candidates = shortlist(tools, "use mcp.team.action266 to look up this topic", limit=8,
                           budget=3300, allow_search=False, allow_fetch=False)
    assert candidates[0].tool is target
    assert len(candidates) <= 8 and all(item.tool not in tools[-3:] for item in candidates)
    assert "private fixture" not in str([item.function for item in candidates])
    assert alias("a.b") != alias("a_b") and len(alias("a.b" * 60)) <= 64
    assert explicitly_named("use team action1", tools) is tools[1]
    assert explicitly_named("use team action101x", tools) is None
