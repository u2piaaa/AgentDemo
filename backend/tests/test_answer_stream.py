"""Streaming must be safe even when every protocol marker is split mid-token."""

import asyncio
import json

import pytest

from app.agent.response_policy import AnswerStream, visible_text, AgentResponsePolicy
from app.agent.runtime import AgentRuntime
from app.schemas import AgentExecutionState, ChatRequest
from app.services.model_gateway import ModelResponseError
from test_agent_runtime import FakeGateway, FakeRag, FakeSession, assistant_messages, collect_events


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("intro<｜DSML｜invoke name='x'>secret</｜DSML｜invoke>done", "introdone"),
        ("一段<||dsml||tool_calls>\n<invoke name='a'>secret</invoke></tool_calls>结束", "一段结束"),
        ("hello <Tool_Call>secret\nanother line", "hello "),
        ("ok<function_calls><invoke>secret</invoke></function_calls>.", "ok."),
        ("ok <｜tool▁calls▁begin｜>secret", "ok "),
        ("ok invoke  name = 'x'\nsecret", "ok "),
        ("ok ｜DSML｜tool_calls\nsecret", "ok "),
        ("ok </invoke>secret", "ok "),
        ("no tool\n<tool_use>secret</tool_use>text", "no tool\ntext"),
        ("清单\n|第一|第二|\n|1|2|\ni < 2 右侧", "清单\n|第一|第二|\n|1|2|\ni < 2 右侧"),
        ("invite invocation invoke this method", "invite invocation invoke this method"),
        ("i", "i"),
        ("  \n  text  \n ", "  \n  text  \n "),
    ],
)
def test_all_boundaries_release_only_a_safe_prefix(raw, expected):
    assert visible_text(raw) == expected
    for chunks in [[raw[:i], raw[i:]] for i in range(len(raw) + 1)] + [list(raw)]:
        stream = AnswerStream()
        emitted = ""
        for part in chunks:
            emitted += stream.push(part)
            assert expected.startswith(emitted)
        result = stream.finish(visible_text)
        assert emitted + result[stream.sent :] == expected


async def test_client_receives_safe_text_while_model_is_still_generating():
    unlock = asyncio.Event()

    async def generate(**_):
        yield "先给答案"
        await unlock.wait()
        for char in "。<｜DSML｜invoke>secret</｜DSML｜invoke>然后解释。":
            yield char

    gateway = FakeGateway()
    gateway.stream_reply = generate
    runtime = AgentRuntime(
        session=FakeSession(), plugin_registry=None, model_gateway=gateway, rag_service=FakeRag()
    )
    visible = ""
    async with asyncio.timeout(3):
        async for event in runtime.stream(ChatRequest(message="hello")):
            assert "secret" not in event["data"]
            if event["event"] == "token":
                visible += json.loads(event["data"])["text"]
                if not unlock.is_set():
                    assert visible == "先给答案"
                    assert not assistant_messages(runtime.session)
                    unlock.set()
    assert visible == "先给答案。然后解释。"
    assert assistant_messages(runtime.session)[0].content == visible


async def test_abrupt_provider_failure_does_not_persist_the_preview():
    async def generate(**_):
        yield "visible text<｜DS"
        yield "ML｜invoke name='x'>secret"
        raise ModelResponseError("stream closed")

    gateway = FakeGateway()
    gateway.stream_reply = generate
    runtime = AgentRuntime(
        session=FakeSession(), plugin_registry=None, model_gateway=gateway, rag_service=FakeRag()
    )
    events = await collect_events(runtime, "hello")
    assert [data["text"] for name, data in events if name == "token"] == ["visible text"]
    assert events[-1][0] == "error"
    assert not assistant_messages(runtime.session)


def test_fallback_tool_output_cannot_reintroduce_protocol():
    state = AgentExecutionState(
        message="读取本地文件",
        tool_calls=[
            {
                "tool_name": "read_file",
                "result": {
                    "status": "success",
                    "output": {"content": "text<invoke>secret</invoke>"},
                },
            }
        ],
    )
    response = AgentResponsePolicy()._sanitize_model_answer("<invoke>secret</invoke>", state)
    assert "text" in response and "secret" not in response and "invoke" not in response
