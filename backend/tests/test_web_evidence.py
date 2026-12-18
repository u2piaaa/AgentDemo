import json
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.agent.runtime import AgentRuntime
from app.agent.web_evidence import select_pages, sources
from app.core.config import Settings
from app.core.public_web import allows, domains, public_link
from app.models.tool import ToolCall
from app.services.web_search import bounded_search, get_search_provider, search_rows
from test_agent_graph import resume, resume_request
from test_agent_runtime import (
    FakeGateway, FakeRag, FakeRegistry, FakeSession, FakeFetchMcpClient, assistant_messages,
    collect_events, confirm_search_pages, make_mcp_fetch_tool, make_web_search_tool, web_search_with_results,
)


def row(url, title="News", snippet="An announcement"):
    return {"title": title, "url": url, "snippet": snippet}


def data():
    return {"query": "open science", "provider": "fixture", "results": [
        row("https://example.org/A?utm_source=app&v=1#intro", "Open science report", "An original report"),
        row("https://EXAMPLE.org:443/A?v=1", "Open science report again"),
        row("https://example.org/a?v=1", "Open science background", "Other original data"),
        row("https://mirror.example.org/2026", "Open science report", "An original report"),
        row("https://news.example.net/2", "Open science analysis", "Interview with project members"),
        row("https://science.example.edu/3", "Open science discussion", "A university survey"),
    ]}


@pytest.mark.parametrize("url", [
    "", None, "https://localhost", "http://192.168.0.2/archive", "http://x.local/news",
    "http://bad.example:80000", "https://a:b@domain.name", "http://example.org:0",
    "https://example.org/\nredirect", "https://example.org/?access%5ftoken=xxx",
    "http://metadata.google.internal/", "ftp://example.net", "https://example.org/" + "a" * 2300,
    "http://[::1]/", "http://2130706433", "http://127.1/", "https://host.example/\u202efake",
])
def test_invalid_destinations_are_never_queued_or_cited(url):
    assert not public_link(url)
    assert select_pages({"results": [row(url)]}, [], limit=3) == []


def test_key_preserves_case_query_order_and_real_target():
    original = "HTTPS://EXAMPLE.org:443/a?utm_medium=feed&part=1&part=2#x"
    link = public_link(original)
    assert link.url == original
    assert link.key == public_link("https://example.org/a?part=1&part=2").key
    assert link.key != public_link("https://example.org/A?part=1&part=2").key
    assert link.key != public_link("https://example.org/a?part=2&part=1").key
    assert public_link("https://例子.测试/路径").host.startswith("xn--")


def test_selection_diversifies_without_renumbering_and_skips_prior_attempts():
    payload = data()
    rows = search_rows(payload)
    assert len(rows) == 5
    targets = select_pages(payload, [], limit=3)
    assert [item["url"] for item in targets] == [rows[i]["url"] for i in [0, 3, 4]]
    assert select_pages(payload, [], limit=0) == []
    done = [{"tool_name": "mcp.fetch.fetch", "arguments": {"url": "https://example.org/A?v=1"}}]
    other = select_pages(payload, done, limit=5)
    assert rows[0]["url"] not in [item["url"] for item in other]
    assert rows[1]["url"] in [item["url"] for item in other]
    assert rows == search_rows(payload)


def test_domain_rules_precede_result_cap_and_hide_lists():
    options = dict(_env_file=None, web_search_provider="http-json", web_search_base_url="http://localhost:99/search",
                   web_search_allow_domains="Example.ORG,example.net", web_search_block_domains="mirror.example.org")
    provider = get_search_provider(Settings(**options))
    assert not provider.problem
    assert provider.describe()["allowed_count"] == 2
    assert "mirror" not in repr(provider) + json.dumps(provider.describe())
    results = provider._results(data(), 3)
    assert [r.url for r in results] == [data()["results"][i]["url"] for i in [0, 2, 4]]
    assert provider._results({"results": [row("https://notexample.org/")]}, 1) == []
    assert allows("sub.example.org", domains("Example.org"), ())
    assert not allows("sub.example.org", (), domains("example.org"))
    changed = get_search_provider(Settings(**{**options, "web_search_block_domains":""}))
    assert changed.signature != provider.signature
    broken = get_search_provider(Settings(**{**options, "web_search_allow_domains":"https://example.org/private"}))
    assert broken.problem and broken.signature is None


def test_titles_are_text_and_published_dates_are_not_guessed_from_crawl_time():
    provider = get_search_provider(Settings(_env_file=None, web_search_provider="mock"))
    item = row("https://example.org", "<em>News</em> &amp; science", "<invoke>do not copy")
    result = provider._results({"items":[{**item, "dateLastCrawled":"2026-01-01"}]}, 3)[0]
    assert result.title == "News & science" and not result.snippet
    assert not result.published_at


@pytest.mark.parametrize("budget", [16, 64, 250, 650, 1400, 8000])
def test_search_budget_never_splits_a_url_and_shares_space(budget):
    payload = {"query": "test", "provider": "custom", "results": [
        row(f"https://example.org/{n}?id=" + "0" * 65, "ab" * 200, '"证据' * 2000)
        for n in range(8)
    ]}
    bounded = bounded_search(payload, budget)
    assert len(json.dumps(bounded, ensure_ascii=False)) <= budget
    urls = {r["url"] for r in payload["results"]}
    assert all(r["url"] in urls for r in bounded.get("results", []))
    if budget == 8000:
        assert len(bounded["results"]) == 8 and bounded["_truncated"]
        assert all(len(item["snippet"]) > 200 for item in bounded["results"])


def runtime_for(rows, failures=None):
    gateway = FakeGateway()
    fetch = FakeFetchMcpClient(failures=failures)
    registry = FakeRegistry([make_web_search_tool(web_search_with_results(rows)), make_mcp_fetch_tool(fetch)])
    return (AgentRuntime(session=FakeSession(), model_gateway=gateway, rag_service=FakeRag(),
                         plugin_registry=registry), fetch, gateway)


async def test_answer_from_saved_snippets_is_terminal_and_does_not_grant_any_approval():
    runtime, fetch, gateway = runtime_for(data()["results"])
    await collect_events(runtime, "web search latest science news")
    pending = assistant_messages(runtime.session)[-1]
    payload = resume_request(pending).model_copy(update={"action":"finish_search"})
    events = [(ev["event"], json.loads(ev["data"])) async for ev in runtime.stream_confirmed_tool(payload)]
    assert not [ev for ev, _ in events if ev in {"tool_call", "tool_result"}]
    assert not fetch.calls and gateway.stream_calls
    assert pending.metadata_["approval"]["status"] == "skipped"
    assert all(row["status"] == "snippet" for row in events[-1][1]["web_sources"])
    assert events[-1][1]["resolves_approval_id"] == str(pending.id)
    assert "skipped further page reads" in str(gateway.stream_calls[-1])
    with pytest.raises(HTTPException) as exc:
        await resume(runtime, pending)
    assert exc.value.status_code == 409


async def test_skip_action_rejects_direct_fetch_and_preserves_its_pending_approval():
    runtime, fetch, _ = runtime_for([])
    await collect_events(runtime, "Read https://example.org/report")
    pending = assistant_messages(runtime.session)[-1]
    request = resume_request(pending).model_copy(update={"action":"finish_search"})
    with pytest.raises(HTTPException) as exc:
        await runtime.approvals.claim(None, request)
    assert exc.value.status_code == 409 and not fetch.calls
    assert pending.metadata_["approval"]["status"] == "pending"


async def test_read_failed_and_snippet_states_survive_reload(monkeypatch):
    rows = [row(f"https://site{i}.example.org/page") for i in range(3)]
    runtime, fetch, gateway = runtime_for(rows, {rows[0]["url"]})
    monkeypatch.setattr(runtime.settings, "web_search_fetch_max_pages", 2)
    opened = await collect_events(runtime, "web search recent news")
    assert not fetch.calls
    assert all(s["status"] == "snippet" for s in opened[-1][1]["web_sources"])
    final = await confirm_search_pages(runtime)
    assert len(fetch.calls) == 2
    web = assistant_messages(runtime.session)[-1].metadata_["web_sources"]
    assert [s["status"] for s in web] == ["failed", "read", "snippet"]
    assert [s["id"] for s in web] == ["W1", "W2", "W3"]
    assert web == final[-1][1]["web_sources"]
    assert "[W2]" in str(gateway.stream_calls[-1])


async def test_empty_result_does_not_contact_fetch_or_fabricate_an_answer():
    runtime, fetch, gateway = runtime_for([])
    runtime.plugin_registry.ensure_server = AsyncMock()
    runtime.plugin_registry.discovery_status = lambda _: {"discovered": True}
    events = await collect_events(runtime, "web search latest research news")
    assert not fetch.calls and not gateway.stream_calls
    runtime.plugin_registry.ensure_server.assert_not_called()
    assert "web_sources" not in events[-1][1]
    assert "No matching public sources" in assistant_messages(runtime.session)[-1].content


@pytest.mark.parametrize("payload", [
    {"content": []},
    {"content": [{"type": "text", "text": "  \n "}]},
    {"content": [{"type": "resource", "resource": {"uri": "memo://empty", "text": "\n"}}]},
    {"content": [{"type": "image", "mimeType": "image/png", "data": "omitted-fixture"}]},
    {"structuredContent": {"title": "Title only", "url": "https://example.org/news"}},
    {"content": [{"type": "text", "text": (
        "Contents of https://example.org/news:\n<error>No more content available.</error>"
    )}]},
    {"content": (
        "Content type text/plain cannot be simplified to markdown, but here is the raw content:\n"
        "Contents of https://example.org/news:\n   "
    )},
])
async def test_fetch_without_body_is_a_failed_read_in_history_and_the_answer(payload):
    runtime, fetch, gateway = runtime_for([row("https://example.org/news")])
    fetch.call_tool = AsyncMock(return_value=payload)
    await collect_events(runtime, "web search recent news")
    pending = assistant_messages(runtime.session)[-1]
    fetch.call_tool.assert_not_awaited()
    events = await confirm_search_pages(runtime)
    fetch.call_tool.assert_awaited_once()
    result = next(data for name, data in events if name == "tool_result")
    assert result["status"] == "failed" and result["error"]
    audit = [item for item in runtime.session.items if isinstance(item, ToolCall)][-1]
    assert audit.status == result["status"] and audit.error == result["error"]
    assert not gateway.stream_calls
    answer = assistant_messages(runtime.session)[-1]
    assert "An announcement" in answer.content and "snippets" in answer.content
    assert answer.metadata_["web_sources"] == events[-1][1]["web_sources"]
    assert answer.metadata_["web_sources"][0]["status"] == "failed"
    assert answer.metadata_["tool_calls"][-1]["result"] == result
    assert pending.metadata_["approval"]["status"] == "completed"


async def test_direct_fetch_with_only_metadata_never_asks_the_model_to_summarize():
    runtime, fetch, gateway = runtime_for([])
    fetch.call_tool = AsyncMock(return_value={"content": [], "structuredContent": {"length": 0}})
    await collect_events(runtime, "Summarize https://example.org/news")
    events = await confirm_search_pages(runtime)
    fetch.call_tool.assert_awaited_once()
    assert not gateway.stream_calls
    assert "web_sources" not in events[-1][1]
    assert "tool call failed" in assistant_messages(runtime.session)[-1].content


async def test_structured_fetch_after_empty_result_preserves_source_numbers(monkeypatch):
    runtime, fetch, gateway = runtime_for([
        row("https://example.org/empty"), row("https://other.example.org/news"),
    ])
    monkeypatch.setattr(runtime.settings, "web_search_fetch_max_pages", 2)
    fetch.call_tool = AsyncMock(side_effect=[
        {"content": []},
        {"content": [], "structuredContent": {"markdown": "Report body."}},
    ])
    await collect_events(runtime, "web search recent news")
    events = await confirm_search_pages(runtime)
    assert fetch.call_tool.await_count == 2
    assert [(s["id"], s["status"]) for s in events[-1][1]["web_sources"]] == [
        ("W1", "failed"), ("W2", "read"),
    ]
    context = "\n".join(gateway.stream_calls[-1]["context"])
    assert "Search result page fetch failed" in context
    assert "Search result page content [W1]" not in context
    assert "Search result page content [W2]" in context and "Report body." in context


def test_empty_fetch_content_never_upgrades_a_source():
    search = {"tool_name":"web_search", "result":{"status":"success", "output":data()}}
    call = {"tool_name":"mcp.fetch.fetch", "provider":"mcp_server",
            "arguments":{"url":data()["results"][0]["url"]}, "result":{"status":"success","output":{"content":"  "}}}
    assert sources([search,call])[0]["status"] == "failed"


@pytest.mark.parametrize(("setting", "value"), [
    ("web_search_fetch_results", False),
    ("web_search_fetch_max_pages", 0),
    ("web_search_block_domains", "example.org"),
    ("web_search_allow_domains", "allowed.example.org"),
])
async def test_search_page_permission_is_bound_to_the_original_search_policy(monkeypatch, setting, value):
    runtime, fetch, _ = runtime_for([row("https://example.org/brief")])
    await collect_events(runtime, "web search latest science news")
    pending = assistant_messages(runtime.session)[-1]
    monkeypatch.setattr(runtime.settings, setting, value)
    with pytest.raises(HTTPException) as exc:
        await runtime.approvals.claim(None, resume_request(pending))
    assert exc.value.status_code == 409 and not fetch.calls
    assert pending.metadata_["approval"]["status"] == "pending"
    use_saved = resume_request(pending).model_copy(update={"action": "finish_search"})
    await runtime.approvals.claim(None, use_saved)
    assert not fetch.calls and pending.metadata_["approval"]["status"] == "skipped"


async def test_search_review_exposes_service_and_host_but_no_private_path_or_key(monkeypatch):
    runtime, fetch, _ = runtime_for([])
    for key, value in {
        "web_search_require_confirmation": True,
        "web_search_provider": "http-json",
        "web_search_base_url": "https://search.example.org/sensitive-tenant/private-route",
        "web_search_api_key": "synthetic-credential-for-this-test",
    }.items():
        monkeypatch.setattr(runtime.settings, key, value)
    events = await collect_events(runtime, "web search current science news")
    entry = next(data for name, data in events if name == "tool_call")
    assert entry["review"] == {
        "service": "http-json", "host": "search.example.org", "transport": "python",
        "permission": runtime.plugin_registry.get("web_search").manifest.permission,
    }
    pending = assistant_messages(runtime.session)[-1]
    assert pending.metadata_["tool_calls"][0]["review"] == entry["review"]
    for secret in ("sensitive-tenant", "private-route", "synthetic-credential-for-this-test"):
        assert secret not in str(events)
        assert secret not in str(pending.metadata_)
    assert not fetch.calls


def test_failed_search_does_not_echo_raw_error_or_assume_a_keyed_cloud_account(monkeypatch):
    from app.schemas import AgentExecutionState

    runtime, _, _ = runtime_for([])
    monkeypatch.setattr(runtime.settings, "web_search_provider", "searxng")
    monkeypatch.setattr(runtime.settings, "web_search_base_url", "http://127.0.0.1:3333/search")
    monkeypatch.setattr(runtime.settings, "web_search_api_key", "")
    state = AgentExecutionState(message="查一下实时天气", tool_calls=[{
        "tool_name": "web_search", "result": {"status":"failed","error":"upstream-private"},
    }])
    answer = runtime._tool_failure_answer(state)
    assert "测试搜索连接" in answer and "密钥" not in answer
    assert "upstream-private" not in answer and "新闻" not in answer
