import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from app.agent.runtime import AgentRuntime
from app.agent.search_intent import clean_query, offline, recency, search_intent
from app.services.model_gateway import ModelGateway
from app.services.workspace_turn import WorkspaceTurn
from app.workspace_schemas import WorkspaceOptions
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
    "不能联网搜索，请介绍一下最近的新闻。", "不要联网搜索，离线解释今天的新闻标题。",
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


@pytest.mark.parametrize("prompt", [
    "能不能不联网搜索今天的新闻？", "你能不能不要联网搜索，给我讲讲今天的新闻？",
    "这项功能不能联网，请介绍今天的新闻。", "我可能不能联网，今天有哪些新闻？",
    "这个模型不能联网搜索，今天有什么新闻？", "不要启用网络搜索，告诉我今天的新闻。",
    "不能浏览网页，解释今天的新闻。", "请不要在线搜索今天的新闻。", "请勿访问互联网，今天的新闻？",
    "我不想联网，解释近期新闻。", "不要从网上查询今天的新闻。", "请不要自动联网，解释历史新闻。",
    "请不要 联网搜索今天的新闻。", "不要调用 `web_search`，今天的新闻是什么？",
    "不要使用 web_search 工具查新闻。", "不能联网，告诉我今天新闻", "不要联网，今天有哪些新闻？",
    "请勿联网，今天 AI 新闻？", "我不希望你联网搜索，告诉我今天 AI 新闻？",
    "不要再去联网搜索，今天的新闻有哪些？", "今天的新闻？不要用任何网络工具。",
    "不能连接网络，告诉我今天新闻", "请问你能不能联网搜一下新闻？算了，别联网。",
    "Do not use web_search to find today's news.", "No web_search, what is the latest news?",
    "Please don’t use `web_search` to check the news.", "Do not use any search engine for news.",
    "Do not access the internet to check the news.", "Do not call web_search for news.",
    "No online sources for today's news.", "Explain the news without going online.",
    "Please refrain from searching the internet for news.", "Do not use external tools for news.",
])
def test_explicit_search_opt_out_beats_freshness_and_polite_question_prefixes(prompt):
    assert offline(prompt)
    assert search_intent(prompt) is None


@pytest.mark.parametrize("agent_mode", [False, True])
@pytest.mark.parametrize("prompt", [
    "能不能不联网搜索今天的新闻？", "这项功能不能联网，介绍今天新闻。",
    "不要使用 web_search，请讲讲今天的新闻。", "Do not use web_search to find news.",
    "请勿联网，请解释 https://example.org/news 是什么链接？",
])
async def test_search_opt_out_skips_rewriting_discovery_approval_and_agent_selection(prompt, agent_mode, monkeypatch):
    gateway = FakeGateway()
    gateway.decide_tool = AsyncMock()
    registry = FakeRegistry([make_mcp_fetch_tool(), make_web_search_tool(successful_web_search)])
    registry.ensure_server = AsyncMock()
    registry.discovery_status = Mock(return_value={"discovered": False})
    runtime = AgentRuntime(session=FakeSession(), model_gateway=gateway, rag_service=FakeRag(), plugin_registry=registry)
    options = WorkspaceOptions(tools_enabled=True, agent_mode=agent_mode, summaries_enabled=False)
    runtime.turn = WorkspaceTurn(options, {"options": options.model_dump(mode="json")}, [gateway])
    monkeypatch.setattr(runtime.settings, "web_search_provider", "mock")
    monkeypatch.setattr(runtime.settings, "web_search_require_confirmation", False)
    monkeypatch.setattr(runtime.settings, "web_search_rewrite_query", True)
    assert runtime.routes._can_rewrite()

    events = await collect_events(runtime, prompt)
    assert events[-1][0] == "done" and events[-1][1]["tool_calls"] == []
    assert not gateway.normalize_calls
    gateway.decide_tool.assert_not_awaited()
    registry.ensure_server.assert_not_awaited()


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


@pytest.mark.parametrize("prompt", [
    "你有没有 web_search 工具？", "请问，你支持联网搜索吗？", "你能不能搜最新新闻？",
    "你能联网吗", "联网搜索工具可用吗？", "检查你有没有web_search工具",
    "Do you have web_search?", "Do you support web search?", "Can you search the web?",
    "Is web_search enabled?", "Can you search for the latest news?",
    "Can you access the internet?", "Can you browse the web?", "Do you support web browsing?",
    "你有没有联网搜索的功能？", "你支不支持网页搜索？", "你能上网查新闻吗？", "你能否搜索网络？",
    "请问，你有实时联网搜索能力吗？", "你是否能使用 `web_search`？",
    "你这个模型能不能联网搜索？", "这个模型支持联网搜索吗？", "模型能联网搜索吗？",
    "当前模型能联网搜索吗？", "你到底能不能联网搜索？", "你支持实时搜索吗？", "搜索功能可用吗？",
    "你现在的模型是否支持联网搜索？", "所选模型能否联网搜索？",
    "你能联网搜吗？", "你能联网检索吗？", "当前这个模型能上网搜索吗？", "你具有联网搜索能力吗？",
    "Can this model perform a web search?", "Does this model support internet search?",
    "Do you have web access?", "Is internet search available?",
    "Can this model search the web?", "Can you search online?", "Are you able to search online?",
    "Does this model support web search?", "Can the current model browse the internet?",
])
async def test_search_capability_questions_are_local_and_never_execute_or_request_approval(prompt, monkeypatch):
    gateway = FakeGateway()
    runtime = AgentRuntime(
        session=FakeSession(), model_gateway=gateway, rag_service=FakeRag(),
        plugin_registry=FakeRegistry(make_web_search_tool(successful_web_search)),
    )
    monkeypatch.setattr(runtime.settings, "web_search_rewrite_query", True)
    assert search_intent(prompt) is None
    for require_approval in (True, False):
        monkeypatch.setattr(runtime.settings, "web_search_require_confirmation", require_approval)
        events = await collect_events(runtime, prompt)
        assert events[-1][0] == "done" and events[-1][1]["tool_calls"] == []
        assert "web_search" in "".join(row["text"] for event, row in events if event == "token")
        assert not gateway.normalize_calls and not gateway.stream_calls


@pytest.mark.parametrize("prompt", [
    "你能不能帮我搜一下今天的新闻？", "能不能帮我搜一下今天的新闻",
    "你能搜最新新闻并标明来源吗？", "Can you search the web for today's AI news?",
    "你能不能联网搜索一下今天的新闻？", "你能联网搜索吗？请帮我搜一下今天的新闻。",
    "请问，你能不能联网查一下今天的新闻？", "Can this model search the web for today's AI news?",
    "你这个模型能不能联网查一下今天的 AI 新闻？", "今天能不能联网搜一下新闻？",
    "您好，请问你能不能联网搜索今天的新闻？", "可以的话能不能联网搜一下今天的新闻？",
    "Can you search for the latest AI news?", "你有联网搜索功能吗？搜一下今天的 AI 新闻。",
])
async def test_concrete_search_requests_still_wait_for_the_users_approval(prompt, monkeypatch):
    runtime = AgentRuntime(
        session=FakeSession(), model_gateway=FakeGateway(), rag_service=FakeRag(),
        plugin_registry=FakeRegistry(make_web_search_tool(successful_web_search)),
    )
    monkeypatch.setattr(runtime.settings, "web_search_require_confirmation", True)
    events = await collect_events(runtime, prompt)
    assert events[-1][0] == "done"
    call = events[-1][1]["tool_calls"][-1]
    assert call["tool_name"] == "web_search" and call["approval_status"] == "pending"
    assert not runtime.model_gateway.normalize_calls and not runtime.model_gateway.stream_calls


@pytest.mark.parametrize("question", [
    "你能不能搜最新新闻？", "当前模型能联网搜索吗？", "Can this model search the web?",
])
@pytest.mark.parametrize("options", [
    {"tools_enabled": False, "semantic": True},
    {"tools_enabled": True, "scope": {"mode": "none"}},
    {"tools_enabled": True, "model_ids": ["local"]},
    {"tools_enabled": True, "agent_mode": True, "semantic": True},
])
async def test_capability_check_skips_discovery_retrieval_planner_and_summary_in_long_chats(options, question):
    gateway = FakeGateway()
    gateway.decide_tool = AsyncMock()
    session = FakeSession()
    session.scalar = AsyncMock(return_value=None)
    registry = FakeRegistry([make_mcp_fetch_tool(), make_web_search_tool(successful_web_search)])
    registry.list_tools = Mock(wraps=registry.list_tools)
    runtime = AgentRuntime(session=session, model_gateway=gateway, rag_service=FakeRag(), plugin_registry=registry)
    settings = WorkspaceOptions.model_validate(options)
    runtime.turn = WorkspaceTurn(settings, {"options": settings.model_dump(mode="json")}, [gateway])
    runtime._load_recent_history = AsyncMock(return_value=[{"role": "user", "content": "private"}] * 50)
    runtime.routes.prepare_tool_route = AsyncMock()
    runtime._retrieve_context = AsyncMock(return_value=[])
    runtime._maybe_update_memory_summary = AsyncMock()

    events = await collect_events(runtime, question)
    assert events[-1][0] == "done" and events[-1][1]["tool_calls"] == []
    answer = "".join(row["text"] for event, row in events if event == "token")
    assert "mcp.fetch" not in answer
    if runtime.turn.tools:
        assert "web_search" in answer
        assert events[-1][1]["agent_run"]["completed"] == 0
    else:
        registry.list_tools.assert_not_called()
        assert "本轮未启用工具" in answer and "web_search" not in answer
    runtime.routes.prepare_tool_route.assert_not_awaited()
    runtime._retrieve_context.assert_not_awaited()
    gateway.decide_tool.assert_not_awaited()
    runtime._maybe_update_memory_summary.assert_not_awaited()
    assert not gateway.normalize_calls and not gateway.stream_calls


async def test_polite_direct_url_request_still_prefers_fetch_with_confirmation():
    gateway = FakeGateway()
    registry = FakeRegistry([make_mcp_fetch_tool(), make_web_search_tool(successful_web_search)])
    runtime = AgentRuntime(session=FakeSession(), model_gateway=gateway, rag_service=FakeRag(), plugin_registry=registry)
    events = await collect_events(runtime, "你能不能联网访问并总结 https://example.org/news ？")
    assert events[-1][0] == "done"
    call = events[-1][1]["tool_calls"][-1]
    assert call["tool_name"] == "mcp.fetch.fetch" and call["approval_status"] == "pending"
    assert not gateway.normalize_calls and not gateway.stream_calls


async def test_unavailable_search_does_not_return_unrelated_tools():
    runtime = AgentRuntime(
        session=FakeSession(), model_gateway=FakeGateway(), rag_service=FakeRag(),
        plugin_registry=FakeRegistry(make_mcp_fetch_tool()),
    )
    events = await collect_events(runtime, "Do you support web search?")
    answer = "".join(row["text"] for event, row in events if event == "token")
    assert "未加载" in answer and "web_search" in answer and "mcp.fetch" not in answer
    assert events[-1][1]["tool_calls"] == [] and not runtime.model_gateway.stream_calls


@pytest.mark.parametrize("question", [
    "Do you support dark mode?", "Do you have any tips for my next presentation?",
    "Is pagination available?", "Do you have a favourite movie?",
])
async def test_normal_product_questions_never_get_a_tool_inventory(question):
    gateway = FakeGateway()
    runtime = AgentRuntime(
        session=FakeSession(), model_gateway=gateway, rag_service=FakeRag(),
        plugin_registry=FakeRegistry(make_web_search_tool(successful_web_search)),
    )
    events = await collect_events(runtime, question)
    assert events[-1][0] == "done" and events[-1][1]["tool_calls"] == []
    assert len(gateway.stream_calls) == 1
    assert "Available runtime tools" not in str(gateway.stream_calls[0]["context"])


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
