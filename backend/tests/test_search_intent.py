import asyncio
from unittest.mock import AsyncMock

import pytest

from app.agent.runtime import AgentRuntime
from app.agent.search_intent import clean_query, recency, search_intent
from app.services.model_gateway import ModelGateway
from test_agent_runtime import (
    FakeGateway, FakeRag, FakeRegistry, FakeSession, collect_events, make_mcp_fetch_tool,
    make_web_search_tool, successful_web_search,
)


@pytest.mark.parametrize(("prompt", "days"), [
    ("今天 AI 有什么新闻？请列出来源", 1), ("AI news", 7),
    ("latest Windows updates", 7), ("latest", 7), ("What is the current prime rate?", None),
    ("Bitcoin 当前价格", None), ("现在汇率怎样？", 1), ("最近两国是否有新公告？", 7),
    ("过去 10 天的机器人新闻汇总", 10), ("Check stock prices in the last 2 weeks", 14),
    ("最近 6 个月的手机发布趋势", 180), ("上周 AI 新闻有哪些？", 14),
    ("news from March 2023", None), ("请上网查 2019 年的金价并附上链接", None),
    ("Help verify solar forecasts with sources", None), ("Sources for the solar power forecast", None),
    ("请给出火星大气成分的来源链接", None), ("请联网查询 PyTorch 2.10.1 的特性", None),
    ("search online for 'vegan sourdough'", None),
])
def test_explicit_search_and_dates(prompt, days):
    intent = search_intent(prompt)
    assert intent and intent.query
    assert intent.days == days


@pytest.mark.parametrize("prompt", [
    "不用联网，今天有什么 AI 新闻？", "不要使用联网搜索，请介绍你自己",
    "Do not search the web for recent news", "No web search, cite sources from my notes",
    "Use only my notes for the latest announcements", "What's the latest in our project?",
    "最近我有几个待办？", "What do I need to do today?", "我今天有几个会议", "昨天我说了什么？", "今天我把文件放哪了？", "当前对话里最近的消息是什么？",
    "我上传的文档里有哪些新闻？", "最近的附件里是什么？", "搜索一下我的笔记里的报价",
    "给这个项目写个最新版本介绍", "扮演新闻播音员", "Write a poem about today's news",
    "Translate today's news headline into French", "请把这份文件改写成新闻稿",
    "你现在是一个编辑，语气放轻松", "Explain a neural network", "简单讲讲神经网络是怎么训练的",
    "Check my sources in this conversation", "MCP references", "Is web_search available?",
    "今天帮我写一个简单的例子", "https://example.org/today/news",
])
def test_regular_or_private_question_is_not_a_web_search(prompt):
    assert search_intent(prompt) is None


def test_search_query_keeps_entities_dates_and_fails_closed_on_unusable_rewrites():
    q = search_intent("今天 NVIDIA 在台北发布了哪些 AI 新闻？请分条总结").query
    assert all(word in q for word in ("NVIDIA", "台北", "AI"))
    assert "分条" not in q and "总结" not in q
    assert clean_query("AI news today", q) == ""
    assert clean_query("PyTorch latest", "PyTorch 2.10.1") == ""
    assert clean_query('{"query":"NVIDIA AI Taipei release"}', q) == "NVIDIA AI Taipei release"
    assert clean_query("NVIDIA AI\nunsafe", q) == ""
    assert clean_query("<invoke>secret", q) == ""
    assert recency("past 200 weeks") == 365


async def test_rewrite_timeout_keeps_the_user_topic():
    query = "联网查询 OpenAI API 最新版本 8.6.1"
    intent = search_intent(query)
    class Gateway:
        async def normalize_web_search_query(self, prompt):
            await asyncio.sleep(2)
    async with asyncio.timeout(1):
        result = await intent.arguments(Gateway(), query, rewrite=True, timeout=0.01)
    assert "OpenAI API" in result["query"] and "8.6.1" in result["query"]


async def test_model_rewrite_is_bounded_and_closes_stream(monkeypatch):
    closed = False
    async def long_response(*args, **kwargs):
        nonlocal closed
        try:
            yield "a" * 1500
            pytest.fail("oversized response should have been closed")
        finally:
            closed = True
    gateway = ModelGateway()
    monkeypatch.setattr(gateway, "stream_reply", long_response)
    assert await gateway.normalize_web_search_query("news") == ""
    assert closed


async def test_approved_search_uses_local_query_before_retrieval_or_rewrite(monkeypatch):
    gateway = FakeGateway()
    runtime = AgentRuntime(
        session=FakeSession(), plugin_registry=FakeRegistry([make_web_search_tool(successful_web_search)]),
        model_gateway=gateway, rag_service=FakeRag(),
    )
    monkeypatch.setattr(runtime.settings, "web_search_require_confirmation", True)
    monkeypatch.setattr(runtime.settings, "web_search_rewrite_query", True)
    runtime._retrieve_context = AsyncMock(side_effect=AssertionError("no retrieval yet"))
    events = await collect_events(runtime, "请联网搜索近期 NVIDIA 发布的 AI 新闻")
    assert not gateway.normalize_calls
    runtime._retrieve_context.assert_not_called()
    assert "NVIDIA" in events[-1][1]["tool_calls"][-1]["arguments"]["query"]
    assert events[-1][1]["tool_calls"][-1]["approval_status"] == "pending"


async def test_offline_request_suppresses_even_an_explicit_url_and_keeps_tools_idle():
    registry = FakeRegistry([make_mcp_fetch_tool(), make_web_search_tool(successful_web_search)])
    gateway = FakeGateway()
    runtime = AgentRuntime(
        session=FakeSession(), plugin_registry=registry, model_gateway=gateway, rag_service=FakeRag(),
    )
    events = await collect_events(runtime, "不要联网，只解释 https://example.com/news 这个链接的构成")
    assert not gateway.normalize_calls and events[-1][1]["tool_calls"] == []


@pytest.mark.parametrize("name", ["OpenAI", "MemoryBox", "GitHub", "Qwen3.5", "MCP"])
def test_query_rewrite_cannot_drop_named_products(name):
    assert not clean_query("general product news", f"{name}产品新闻")
    assert clean_query(f"{name} news", f"{name}新闻") == f"{name} news"


async def test_chinese_period_after_url_does_not_swallow_offline_instruction():
    runtime = AgentRuntime(
        session=FakeSession(), plugin_registry=FakeRegistry([make_mcp_fetch_tool()]),
        model_gateway=FakeGateway(), rag_service=FakeRag(),
    )
    events = await collect_events(runtime, "参考 https://example.com/origin，不要联网")
    assert all(kind != "tool_call" for kind, _ in events)


@pytest.mark.parametrize(("question", "clean"), [
    ("请联网搜索星云系统的最新发布说明，标明来源。", "星云系统的最新发布说明"),
    ("联网查询南山展览，请注明出处", "南山展览"),
    ("星云系统最新发布，附上原文链接", "星云系统最新发布"),
    ("Latest OpenAI release with sources", "Latest OpenAI release"),
    ("Latest release, include your citations", "Latest release"),
])
def test_output_instructions_stay_out_of_web_query(question, clean):
    assert search_intent(question).query == clean


@pytest.mark.parametrize("prompt", [
    "Only use my uploaded notes and include your citations",
    "Use only my notes for updates, include your citations",
    "Check my files for the latest release, include your citations",
    "查我上传的文档有哪些新闻，请标明来源",
    "只用本地材料，标注出处",
])
def test_asking_for_citations_alone_does_not_override_private_scope(prompt):
    assert search_intent(prompt) is None
