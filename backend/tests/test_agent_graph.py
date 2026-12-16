"""Behavioral contracts for the shared graph and single-use approvals."""

import asyncio
import json
from uuid import uuid4

from app.agent.graph import build_agent_graph
from app.agent.runtime import AgentRuntime
from app.schemas import AgentToolPlan, ToolConfirmationRequest
from test_agent_runtime import (
    FakeGateway, FakeRag, FakeRegistry, FakeSession, assistant_messages, collect_events,
    make_read_file_tool, successful_read_file,
)


async def test_compiled_graph_has_no_user_or_stream_state():
    barrier = asyncio.Barrier(8)

    class ParallelGateway(FakeGateway):
        async def stream_reply(self, **kwargs):
            async with asyncio.timeout(8):
                await barrier.wait()
            yield self.reply_text

    async def turn(index):
        answer = f"Isolated response {index}"
        runtime = AgentRuntime(
            session=FakeSession(), plugin_registry=None, user_id=uuid4(),
            model_gateway=ParallelGateway(reply_text=answer), rag_service=FakeRag(),
        )
        events = await collect_events(runtime, f"Question number {index}")
        assert [data["text"] for name, data in events if name == "token"] == [answer]
        assert [m.content for m in assistant_messages(runtime.session)] == [answer]
        assert events[-1][0] == "done"
        return events[-1][1]

    graph = build_agent_graph()
    results = await asyncio.gather(*(turn(index) for index in range(8)))
    assert len({r["trace_id"] for r in results}) == 8
    assert len({r["conversation_id"] for r in results}) == 8
    assert build_agent_graph() is graph


class TwoSteps(AgentRuntime):
    async def _plan_next_step(self, state):
        if len(state.tool_calls) == 2:
            return AgentToolPlan(reason="Two requested files checked.")
        return AgentToolPlan(
            no_tool=False, tool_name="read_file", requires_confirmation=True,
            arguments={"path": f"part-{len(state.tool_calls)}.txt"},
        )


def resume_request(pending):
    approval = pending.metadata_["approval"]
    return ToolConfirmationRequest(
        conversation_id=pending.conversation_id, approval_id=pending.id,
        message=approval["message"], tool_name=approval["tool_name"],
        arguments=approval["arguments"],
    )


async def resume(runtime, pending):
    return [(ev["event"], json.loads(ev["data"]))
            async for ev in runtime.stream_confirmed_tool(resume_request(pending))]


async def test_approval_is_per_dispatch_and_resume_continues_the_loop():
    dispatched = []

    def read(path):
        dispatched.append(path)
        return successful_read_file(path)

    # Even when the plugin itself is permissive an interactive plan can be stricter.
    registry = FakeRegistry(make_read_file_tool(read, requires_confirmation=False))
    session = FakeSession()

    def fresh(limit=3):
        return TwoSteps(
            session=session, plugin_registry=registry, model_gateway=FakeGateway(),
            rag_service=FakeRag(), max_tool_rounds=limit,
        )

    start = await collect_events(fresh(), "Check both parts.")
    assert dispatched == []
    pending = assistant_messages(session)[-1]
    assert start[-1][1]["tool_calls"][-1]["result"]["approval_required"]
    middle = await resume(fresh(), pending)
    assert dispatched == ["part-0.txt"]
    assert pending.metadata_["approval"]["status"] == "completed"
    assert middle[-1][0] == "done"
    assert middle[-1][1]["tool_calls"][-1]["approval_status"] == "pending"
    assert not [event for event, _ in middle if event == "token"]
    end = await resume(fresh(), assistant_messages(session)[-1])
    assert dispatched == ["part-0.txt", "part-1.txt"]
    assert len([item for item in session.items if getattr(item, "role", "") == "user"]) == 1
    assert [call["result"]["status"] for call in end[-1][1]["tool_calls"]] == ["success", "success"]
    assert any(name == "token" for name, _ in end)


async def test_confirmation_does_not_reset_the_step_budget():
    session = FakeSession()
    registry = FakeRegistry(make_read_file_tool(successful_read_file, requires_confirmation=True))
    runtime = TwoSteps(
        session=session, plugin_registry=registry, model_gateway=FakeGateway(),
        rag_service=FakeRag(), max_tool_rounds=1,
    )
    await collect_events(runtime, "Check both parts.")
    events = await resume(runtime, assistant_messages(session)[-1])
    assert len(events[-1][1]["tool_calls"]) == 1
    assert any(e == "token" for e, _ in events)


async def test_old_approval_cannot_authorize_changed_definition_or_target():
    import pytest
    from fastapi import HTTPException

    from app.mcp.client import McpClientManager
    from app.mcp.config import McpConfig, McpServerConfig
    from app.schemas import MessageRead
    from test_agent_runtime import make_mcp_fetch_tool
    from datetime import datetime, UTC

    server = McpServerConfig(name="fetch", url="https://first.example/mcp", transport="http")
    tool = make_mcp_fetch_tool(McpClientManager(McpConfig(servers=[server])))
    session = FakeSession()
    runtime = AgentRuntime(
        session=session, plugin_registry=FakeRegistry(tool),
        model_gateway=FakeGateway(), rag_service=FakeRag(),
    )
    await collect_events(runtime, "Please summarize https://example.org/paper")
    pending = assistant_messages(session)[-1]
    pending.created_at = datetime.now(UTC)
    private = pending.metadata_["continuation"]
    assert len(private["dispatch_signature"]) == 64
    public = MessageRead.model_validate(pending).model_dump(by_alias=True)
    assert "continuation" not in public["metadata"]
    assert public["metadata"]["approval"]["status"] == "pending"
    request = resume_request(pending)
    server.url = "https://second.example/mcp"
    with pytest.raises(HTTPException) as changed:
        await runtime.approvals.claim(None, request)
    assert changed.value.status_code == 409
    server.url = "https://first.example/mcp"
    tool.manifest.parameters["required"] = ["url", "other"]
    with pytest.raises(HTTPException) as schema:
        await runtime.approvals.claim(None, request)
    assert schema.value.status_code == 409
    assert pending.metadata_["approval"]["status"] == "pending"


async def test_a_fresh_runtime_cannot_increase_saved_budget():
    session = FakeSession()
    registry = FakeRegistry(make_read_file_tool(successful_read_file, requires_confirmation=True))

    def fresh(limit):
        return TwoSteps(
            session=session, plugin_registry=registry, model_gateway=FakeGateway(),
            rag_service=FakeRag(), max_tool_rounds=limit,
        )

    await collect_events(fresh(1), "Check both parts.")
    events = await resume(fresh(5), assistant_messages(session)[-1])
    assert len(events[-1][1]["tool_calls"]) == 1
    assert any(e == "token" for e, _ in events)
