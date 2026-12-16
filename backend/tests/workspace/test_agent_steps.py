import json
from pathlib import Path
from uuid import UUID

import httpx
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.models import Message
from app.models.tool import ToolCall
from app.services.model_gateway import ModelGateway
from app.services.plugin_registry import PluginManifest, PluginRegistry, RegisteredTool
from test_runtime import CHAT, gateway as gateway, sse

pytestmark = pytest.mark.integration
PROMPT = "请核对会议室和参会人数"
OPTIONS = {"model_ids": ["default"], "agent_mode": True, "tools_enabled": True}


def setup_agent(ws, monkeypatch, decisions):
    registry = PluginRegistry(Path("."))
    dispatched, inputs = [], []

    def check(topic):
        dispatched.append(topic)
        return {"topic": topic, "evidence": "recorded_" + topic}

    registry.register_tool(RegisteredTool(
        manifest=PluginManifest(
            name="check_meeting", description="核对会议记录", requires_confirmation=False,
            parameters={
                "type": "object", "required": ["topic"], "additionalProperties": False,
                "properties": {"topic": {"type": "string", "enum": ["room", "people"]}},
            },
            entrypoint="local:meeting",
        ), handler=check, base_dir=Path("."),
    ))
    ws.app.state.tool_registry = registry

    async def decide(self, client, url, payload, headers, *, max_bytes):
        assert max_bytes <= 1024 * 1024
        assert payload["tools"][0]["function"]["name"] == "check_meeting"
        assert payload["stream"] is False
        inputs.append(payload["messages"])
        command = decisions[len(inputs) - 1]
        if isinstance(command, Exception):
            raise command
        if command is None:
            return {"choices": [{"finish_reason": "stop", "message": {"content": "<invoke>hidden"}}]}
        return {"choices": [{
            "finish_reason": "tool_calls",
            "message": {"tool_calls": [{
                "type": "function", "id": "step",
                "function": {"name": "check_meeting", "arguments": json.dumps({"topic": command})},
            }]},
        }]}

    monkeypatch.setattr(ModelGateway, "_post_json", decide)
    return inputs, dispatched


def approval(done):
    call = done["tool_calls"][-1]
    return {
        "conversation_id": done["conversation_id"], "approval_id": call["approval_id"],
        "message": PROMPT, "tool_name": call["tool_name"], "arguments": call["arguments"],
    }


async def start(ws, **changes):
    response = await ws.client.post(CHAT + "stream", json={
        "message": PROMPT, "workspace": {**OPTIONS, **changes},
    })
    return sse(response)


async def test_agent_durable_two_step_plan_and_no_replay(ws, gateway, monkeypatch):
    inputs, dispatched = setup_agent(ws, monkeypatch, ["room", "people", None])
    first, blocked = await start(ws)
    assert not gateway and not dispatched and len(inputs) == 1
    assert not [e for e, _ in first if e == "token"]
    assert blocked["agent_run"]["step"] == 1
    assert blocked["agent_run"]["stage"] == "approval"
    assert blocked["agent_run"]["limit"] == 4
    assert blocked["tool_calls"][-1]["source"] == "model"
    assert "private-secret" not in str(first)
    saved = approval(blocked)
    tampered = {**saved, "arguments": {"topic": "people"}}
    assert (await ws.client.post(CHAT + "confirm/stream", json=tampered)).status_code == 409
    assert not dispatched
    response = await ws.client.post(CHAT + "confirm/stream", json=saved)
    _, more = sse(response)
    assert dispatched == ["room"] and not gateway
    assert more["agent_run"]["step"] == 2
    assert more["agent_run"]["id"] == blocked["agent_run"]["id"]
    assert "recorded_room" in str(inputs[1])
    assert (await ws.client.post(CHAT + "confirm/stream", json=saved)).status_code == 409
    # Read via the same persisted history endpoint used by a reloaded browser.
    history_url = "http://fixture/api/conversations/" + more["conversation_id"] + "/messages"
    history = (await ws.client.get(history_url)).json()
    assert history[-1]["metadata"]["agent_run"] == more["agent_run"]
    assert "continuation" not in str(history) and "dispatch_signature" not in str(history)
    saved_second = approval(more)
    events, done = sse(await ws.client.post(CHAT + "confirm/stream", json=saved_second))
    assert dispatched == ["room", "people"] and len(inputs) == 3
    assert done["agent_run"] == {
        **more["agent_run"], "stage": "finished", "stop_code": "complete", "completed": 2,
    }
    assert [call["confirmed_approval_id"] for call in done["tool_calls"]] == [
        saved["approval_id"], saved_second["approval_id"],
    ]
    assert len(gateway) == 1 and "recorded_room" in str(gateway) and "recorded_people" in str(gateway)
    assert "invoke" not in str(events) and "hidden" not in str(events)
    assert (await ws.client.post(CHAT + "confirm/stream", json=saved_second)).status_code == 409
    async with ws.sessions() as session:
        cid = UUID(done["conversation_id"])
        logs = (await session.scalars(select(ToolCall).where(ToolCall.conversation_id == cid))).all()
        assert len([log for log in logs if log.status == "success"]) == 2
        rows = (await session.scalars(select(Message).where(Message.conversation_id == cid))).all()
        assert len([r for r in rows if r.role == "user"]) == 1
        final = next(r for r in rows if r.role == "assistant" and r.content)
        assert final.metadata_["agent_run"] == done["agent_run"]


@pytest.mark.parametrize(("steps", "next_decision", "code"), [
    (1, "people", "step_limit"), (4, "room", "duplicate"), (4, "invalid", "invalid_call"),
    (4, httpx.ConnectError("private-network-error"), "planner_unavailable"),
    (4, TimeoutError("private-timeout"), "planner_timeout"),
])
async def test_planner_stops_at_policy_boundaries(ws, gateway, monkeypatch, steps, next_decision, code):
    inputs, dispatched = setup_agent(ws, monkeypatch, ["room", next_decision])
    monkeypatch.setattr(get_settings(), "agent_max_steps", steps)
    _, pending = await start(ws, agent_steps=8)
    assert pending["agent_run"]["limit"] == min(steps, 8)
    events, outcome = sse(await ws.client.post(CHAT + "confirm/stream", json=approval(pending)))
    assert outcome["agent_run"]["stop_code"] == code
    assert "private-" not in str(events)
    assert dispatched == ["room"]
    assert len(inputs) == (1 if steps == 1 else 2)
    assert len(gateway) == 1


async def test_no_implicit_planner_in_standard_mode(ws, gateway, monkeypatch):
    inputs, dispatched = setup_agent(ws, monkeypatch, ["room"])
    _, done = await start(ws, agent_mode=False)
    assert not inputs and not dispatched and "agent_run" not in done
    for changes in [
        {"agent_steps": 0}, {"model_ids": ["local"]}, {"scope": {"mode": "none"}},
        {"tools_enabled": False}, {"model_ids": ["default", "other"]},
    ]:
        result = await ws.client.post(CHAT + "stream", json={
            "workspace": {**OPTIONS, **changes}, "message": PROMPT,
        })
        assert result.status_code == 422
