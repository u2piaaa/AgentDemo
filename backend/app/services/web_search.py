"""Search adapters. A query is sent to exactly one operator-selected service."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from hashlib import sha256
import json
from time import monotonic
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.core.config import Settings, get_settings
from app.core.outbound import AuthMode, credential_headers, loopback, valid_endpoint, valid_key

MAX_BYTES = 2 * 1024 * 1024
DEFAULTS = {
    "tavily": "https://api.tavily.com/search",
    "brave": "https://api.search.brave.com/res/v1/web/search",
}
PROVIDERS = {"tavily", "brave", "searxng", "http-json", "bing"}
ALIASES = {"": "disabled", "none": "disabled", "off": "disabled", "http": "http-json", "generic": "http-json"}


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str
    source: str
    published_at: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        return asdict(self)


class SearchError(RuntimeError):
    """Only fixed local explanations and numeric status codes may reach the audit trail."""


@dataclass(frozen=True)
class SearchProvider:
    name: str
    url: str = field(repr=False)
    key: str = field(repr=False)
    auth: AuthMode
    limit: int
    timeout: int

    @property
    def problem(self) -> str | None:
        if self.name == "disabled":
            return "Web search provider is disabled. 请在服务设置中配置联网搜索。"
        if self.name == "mock":
            return None
        if self.name not in PROVIDERS:
            return "Unsupported WEB_SEARCH_PROVIDER. 请检查搜索服务类型。"
        if not self.key and self.name in {"bing", "brave", "tavily"}:
            return "WEB_SEARCH_API_KEY is required for this search service."
        if self.key and not valid_key(self.key):
            return "Check WEB_SEARCH_API_KEY."
        if not valid_endpoint(self.url):
            return "Check WEB_SEARCH_BASE_URL. 远程服务请填写完整 HTTPS 地址，本机可用 HTTP。"
        return None

    @property
    def signature(self) -> str | None:
        if self.problem:
            return None
        return sha256(f"{self.name}\0{self.url}\0{self.auth}".encode()).hexdigest()

    def describe(self) -> dict:
        # Never return a path, full URL, malformed user input or key to the browser.
        return {
            "provider": self.name if self.name in PROVIDERS | {"disabled", "mock"} else "unknown",
            "host": urlsplit(self.url).hostname if not self.problem and self.name != "mock" else None,
            "max_results": self.limit,
            "timeout": self.timeout,
            "configured": self.problem is None,
        }

    def _parameters(self, query: str, limit: int, days: int | None) -> dict:
        if self.name == "tavily":
            payload = {
                "query": query, "max_results": limit, "search_depth": "basic",
                "include_answer": False, "include_raw_content": False,
            }
            if days:
                payload.update(topic="news", days=days)
            return {"json": payload}
        if self.name == "searxng":
            form = {"q": query, "format": "json", "categories": "general"}
            period = _period(days, ("day", "week", "month"))
            if period:
                form["time_range"] = period
            return {"data": form}
        if self.name in {"brave", "bing"}:
            params = {"q": query, "count": limit}
            brave = self.name == "brave"
            if not brave:
                params["responseFilter"] = "Webpages"
            freshness = _period(days, ("pd", "pw", "pm") if brave else ("Day", "Week", "Month"))
            if freshness:
                params["freshness"] = freshness
            return {"json" if brave else "params": params}
        return {"json": {"query": query, "max_results": limit, "recency_days": days}}

    def search(
        self, query: str, *, max_results: int, recency_days: int | None = None,
    ) -> list[SearchResult]:
        if self.problem:
            raise SearchError(self.problem)
        if self.name == "mock":
            return [SearchResult(
                title=f"Mock result for {query}", url="https://example.com/mock-search-result",
                snippet=f"Deterministic mock web search result for query: {query}", source="mock",
            )]
        headers = {"Accept": "application/json"}
        default = {"bing": "Ocp-Apim-Subscription-Key", "brave": "X-Subscription-Token"}
        headers.update(credential_headers(self.key, self.auth, default=default.get(self.name, "bearer")))
        limit = max(1, min(max_results, self.limit))
        days = max(1, recency_days) if recency_days is not None else None
        params = self._parameters(query, limit, days)
        method = "GET" if self.name == "bing" else "POST"
        try:
            started = monotonic()
            with httpx.Client(
                timeout=self.timeout, follow_redirects=False, trust_env=not loopback(self.url),
            ) as client, client.stream(method, self.url, headers=headers, **params) as response:
                response.raise_for_status()
                raw = bytearray()
                for block in response.iter_bytes():
                    if monotonic() - started > self.timeout:
                        raise httpx.ReadTimeout("Timeout")
                    if len(raw) + len(block) > MAX_BYTES:
                        raise SearchError("Web search response exceeded the size limit.")
                    raw.extend(block)
            return self._results(json.loads(raw), limit)
        except httpx.HTTPError as exc:
            raise SearchError(_format_http_error(self.name, exc)) from None
        except (UnicodeError, ValueError, RecursionError, httpx.InvalidURL):
            raise SearchError("Invalid search response or WEB_SEARCH_BASE_URL. 请检查搜索接口类型。") from None

    def _results(self, data: Any, limit: int) -> list[SearchResult]:
        if not isinstance(data, dict) or data.get("error"):
            raise ValueError()
        if self.name in {"bing", "brave"}:
            group = data.get("webPages" if self.name == "bing" else "web")
            if group is None and isinstance(data.get("query"), dict):
                return []
            data = group if isinstance(group, dict) else {}
        rows = next((data[k] for k in ("results", "items", "data", "value") if k in data), None)
        if not isinstance(rows, list):
            raise ValueError()
        results = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            url = _text(item, "url", "link", "href")
            try:
                parsed = urlsplit(url)
                if (
                    parsed.scheme not in {"http", "https"} or not parsed.hostname
                    or parsed.username is not None or len(url) > 4096 or "\\" in url
                    or any(ord(c) <= 32 for c in url)
                ):
                    continue
            except ValueError:
                continue
            result = SearchResult(
                title=_text(item, "title", "name")[:512] or url,
                url=url, snippet=_text(item, "snippet", "summary", "content", "description")[:4000],
                source=_text(item, "source", "engine")[:100] or self.name,
                published_at=_text(item, "published_at", "date", "publishedDate",
                                   "dateLastCrawled", "page_age", "published_date")[:100] or None,
            )
            if self.key and any(self.key in (v or "") for v in result.to_dict().values()):
                raise SearchError("Web search service returned credential material. Response discarded.")
            results.append(result)
            if len(results) >= limit:
                break
        if rows and not results:
            raise ValueError()
        return results


def get_search_provider(settings: Settings | None = None) -> SearchProvider:
    settings = settings or get_settings()
    name = settings.web_search_provider.strip().lower()
    name = ALIASES.get(name, name)
    return SearchProvider(
        name, settings.web_search_base_url or DEFAULTS.get(name, ""),
        settings.web_search_api_key, settings.web_search_auth,
        max(1, min(20, settings.web_search_max_results)),
        max(1, min(20, settings.web_search_timeout_seconds)),
    )


def search_web(
    query: str, *, max_results: int | None = None, recency_days: int | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    query = " ".join(query.strip().split())
    if not query:
        raise ValueError("Query is required")
    provider = get_search_provider(settings)
    limit = provider.limit if max_results is None else max_results
    results = provider.search(query, max_results=limit, recency_days=recency_days)
    return {"query": query, "provider": provider.name, "results": [r.to_dict() for r in results]}


def _text(item: dict, *keys: str) -> str:
    return next((item[k] for k in keys if isinstance(item.get(k), str) and item[k]), "")


def _period(days: int | None, options: tuple[str, str, str]) -> str | None:
    if not days or days > 31:
        return None
    return options[0 if days <= 1 else 1 if days <= 7 else 2]


def _format_http_error(provider: str, exc: httpx.HTTPError) -> str:
    detail = "network error"
    if isinstance(exc, httpx.HTTPStatusError):
        detail = f"HTTP {exc.response.status_code}"
    elif isinstance(exc, httpx.TimeoutException):
        detail = "timeout"
    elif "UNEXPECTED_EOF_WHILE_READING" in str(exc):
        detail = "TLS: UNEXPECTED_EOF_WHILE_READING"
    return (
        f"Web search request failed for provider '{provider}': {detail}. "
        "Check WEB_SEARCH_BASE_URL, network/proxy access, and TLS compatibility."
    )
