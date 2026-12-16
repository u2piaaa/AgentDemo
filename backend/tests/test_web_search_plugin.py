import json
from pathlib import Path

import httpx
import pytest

from app.core.config import Settings, get_settings
from app.services.plugin_registry import PluginRegistry
from app.services.tool_executor import ToolExecutor
from app.services.web_search import get_search_provider, search_web

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def reset_web_search_settings():
    settings = get_settings()
    original = {
        "web_search_provider": settings.web_search_provider,
        "web_search_api_key": settings.web_search_api_key,
        "web_search_base_url": settings.web_search_base_url,
        "web_search_max_results": settings.web_search_max_results,
        "web_search_timeout_seconds": settings.web_search_timeout_seconds,
    }
    yield settings
    for key, value in original.items():
        setattr(settings, key, value)


def test_disabled_provider_returns_clear_error(reset_web_search_settings) -> None:
    reset_web_search_settings.web_search_provider = "disabled"

    provider = get_search_provider(reset_web_search_settings)

    assert provider.name == "disabled"
    with pytest.raises(RuntimeError, match="Web search provider is disabled"):
        provider.search("query", max_results=1)


def test_mock_provider_returns_structured_results(reset_web_search_settings) -> None:
    reset_web_search_settings.web_search_provider = "mock"
    reset_web_search_settings.web_search_max_results = 2

    payload = search_web("  latest AI news  ", settings=reset_web_search_settings)

    assert payload["query"] == "latest AI news"
    assert payload["provider"] == "mock"
    assert payload["results"][0]["url"] == "https://example.com/mock-search-result"


def test_bing_provider_requires_api_key(reset_web_search_settings) -> None:
    reset_web_search_settings.web_search_provider = "bing"
    reset_web_search_settings.web_search_api_key = ""

    with pytest.raises(RuntimeError, match="WEB_SEARCH_API_KEY is required"):
        search_web("latest AI news", settings=reset_web_search_settings)


def test_tavily_provider_requires_api_key(reset_web_search_settings) -> None:
    reset_web_search_settings.web_search_provider = "tavily"
    reset_web_search_settings.web_search_api_key = ""

    with pytest.raises(RuntimeError, match="WEB_SEARCH_API_KEY is required"):
        search_web("latest AI news", settings=reset_web_search_settings)


def mock_search(monkeypatch, handler):
    client = httpx.Client

    def factory(**kwargs):
        assert not kwargs["follow_redirects"]
        return client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr("app.services.web_search.httpx.Client", factory)


def test_tavily_provider_parses_results(reset_web_search_settings, monkeypatch) -> None:
    def handler(request):
        assert str(request.url) == "https://api.tavily.com/search"
        assert request.headers["Authorization"] == "Bearer tvly-test"
        body = json.loads(request.content)
        assert body["query"] == "latest AI news"
        assert body["max_results"] == 3
        assert "days" not in body and body["topic"] == "news"
        assert body["time_range"] == "day" and body["include_published_date"]
        return httpx.Response(200, json={
            "results": [{"title": "Result title", "url": "https://example.com/result",
                         "content": "Result content"}],
        })

    reset_web_search_settings.web_search_provider = "tavily"
    reset_web_search_settings.web_search_api_key = "tvly-test"
    reset_web_search_settings.web_search_base_url = "https://api.tavily.com/search"
    mock_search(monkeypatch, handler)
    payload = search_web("latest AI news", max_results=3, recency_days=1, settings=reset_web_search_settings)
    assert payload["provider"] == "tavily"
    assert payload["results"][0]["url"] == "https://example.com/result"
    assert payload["results"][0]["snippet"] == "Result content"


def test_web_search_wraps_http_errors_with_configuration_hint(
    reset_web_search_settings, monkeypatch
) -> None:
    def handler(request):
        raise httpx.ConnectError("[SSL: UNEXPECTED_EOF_WHILE_READING] detail: secret")

    reset_web_search_settings.web_search_provider = "tavily"
    reset_web_search_settings.web_search_base_url = ""
    reset_web_search_settings.web_search_api_key = "tvly-test"
    mock_search(monkeypatch, handler)
    with pytest.raises(RuntimeError) as exc_info:
        search_web("latest AI news", settings=reset_web_search_settings)
    message = str(exc_info.value)
    assert "Web search request failed for provider 'tavily'" in message
    assert "UNEXPECTED_EOF_WHILE_READING" in message
    assert "WEB_SEARCH_BASE_URL" in message
    assert "secret" not in message


@pytest.mark.parametrize("name", ["http-json", "searxng", "brave", "bing"])
def test_search_contracts(name, monkeypatch):
    cfg = Settings(
        _env_file=None, web_search_provider=name, web_search_max_results=2,
        web_search_api_key="sample-token" if name != "searxng" else "",
        web_search_base_url="http://localhost:9001/own/search",
        web_search_auth="api-key" if name == "http-json" else "auto",
    )
    provider = get_search_provider(cfg)
    assert "sample-token" not in repr(cfg) + cfg.model_dump_json() + repr(provider)
    assert "/own" not in json.dumps(provider.describe())

    def handler(request):
        assert request.url.path == "/own/search"
        def rows(key):
            return [{"url": "https://example.org/" + path, key: "text"} for path in ("a", "a", "b", "c")]

        if name == "http-json":
            assert json.loads(request.content) == {"query": "test", "max_results": 2, "recency_days": 6}
            assert request.headers["api-key"] == "sample-token"
            data = {"items": rows("summary")}
        elif name == "searxng":
            assert "authorization" not in request.headers
            assert b"q=test&format=json" in request.content and b"time_range=week" in request.content
            data = {"results": rows("content")}
        elif name == "brave":
            assert request.headers["X-Subscription-Token"] == "sample-token"
            assert json.loads(request.content) == {"q": "test", "count": 2, "freshness": "pw"}
            data = {"web": {"results": rows("description")}}
        else:
            assert request.headers["Ocp-Apim-Subscription-Key"] == "sample-token"
            assert request.url.params["freshness"] == "Week"
            data = {"webPages": {"value": rows("snippet")}}
        assert "authorization" not in request.headers
        return httpx.Response(200, json=data)

    mock_search(monkeypatch, handler)
    results = search_web("test", max_results=9, recency_days=6, settings=cfg)["results"]
    assert [r["url"] for r in results] == ["https://example.org/a", "https://example.org/b"]
    assert results[0]["snippet"] == "text"


@pytest.mark.parametrize("bad", ["http://example.org/search", "https://example.org?token=x",
                                  "https://user:secret@example.org", "unknown:", ""])
def test_no_search_to_invalid_endpoint(bad, monkeypatch):
    cfg = Settings(_env_file=None, web_search_provider="http-json", web_search_base_url=bad)
    mock_search(monkeypatch, lambda _: pytest.fail("must not connect"))
    with pytest.raises(RuntimeError, match="WEB_SEARCH_BASE_URL"):
        search_web("hello", settings=cfg)


@pytest.mark.parametrize("status,body", [
    (302, {}), (401, {"error": "token"}), (200, {"invalid": True}),
    (200, {"results": [{"url": "javascript:alert()"}]}),
    (200, {"results": [{"url": "https://example.org", "content": "private-key"}]}),
    (200, {"results": ["x" * 2100000]}),
])
def test_search_response_safety(status, body, monkeypatch):
    calls = []
    def handler(request):
        calls.append(1)
        return httpx.Response(status, json=body, headers={"location": "https://redirect.example/"})

    cfg = Settings(
        _env_file=None, web_search_provider="http-json", web_search_api_key="private-key",
        web_search_base_url="https://private.example/private-path",
    )
    mock_search(monkeypatch, handler)
    with pytest.raises(RuntimeError) as exc:
        search_web("sensitive query", settings=cfg)
    assert len(calls) == 1
    assert all(s not in str(exc.value) for s in ("private", "sensitive", "redirect"))


@pytest.mark.asyncio
async def test_web_search_plugin_loads_and_runs_with_mock_provider(reset_web_search_settings) -> None:
    reset_web_search_settings.web_search_provider = "mock"
    registry = PluginRegistry(ROOT / "plugins")
    registry.load()
    tool = registry.get("web_search")

    assert tool is not None
    assert tool.manifest.permission == "network"
    assert tool.manifest.requires_confirmation is False

    result = await ToolExecutor().run(tool, {"query": "latest AI news"})

    assert result.status == "success"
    assert result.output["provider"] == "mock"
    assert result.output["results"][0]["source"] == "mock"


@pytest.mark.asyncio
async def test_web_search_plugin_rejects_empty_query(reset_web_search_settings) -> None:
    reset_web_search_settings.web_search_provider = "mock"
    registry = PluginRegistry(ROOT / "plugins")
    registry.load()
    tool = registry.get("web_search")
    assert tool is not None

    result = await ToolExecutor().run(tool, {"query": "   "})

    assert result.status == "failed"
    assert result.error == "Query is required"


@pytest.mark.parametrize(("query", "days", "field", "expected"), [
    ("天气预报", 1, "max_age_hours", 1),
    ("latest GPU prices", 7, "max_age_hours", 1),
    ("发布版本", 30, "time_range", "month"),
    ("版本汇总", 365, "time_range", "year"),
    ("research on weather news", 7, "time_range", "week"),
    ("发布记录", 14, "start_date", None),
])
def test_tavily_uses_current_freshness_fields(query, days, field, expected, reset_web_search_settings):
    from datetime import date, timedelta

    reset_web_search_settings.web_search_provider = "tavily"
    body = get_search_provider(reset_web_search_settings)._parameters(query, 5, days)["json"]
    assert body[field] == (expected or (date.today() - timedelta(days=days)).isoformat())
    assert set(body) & {"days", "time_range", "max_age_hours", "start_date"} == {field}
    assert (body.get("topic") == "news") == ("news" in query)
