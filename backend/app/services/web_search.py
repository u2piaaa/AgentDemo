"""Search adapters. A query is sent to exactly one operator-selected service."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from hashlib import sha256
from html import unescape
import json
import re
from time import monotonic
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.core.config import Settings, get_settings
from app.core.public_web import allows, domains, public_link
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
    allow: tuple[str, ...] = field(default=(), repr=False)
    block: tuple[str, ...] = field(default=(), repr=False)
    invalid_domain: bool = False
    pages: int = 3

    @property
    def problem(self) -> str | None:
        if self.invalid_domain:
            return "Check WEB_SEARCH_ALLOW_DOMAINS and WEB_SEARCH_BLOCK_DOMAINS. 请填写不含协议和路径的域名。"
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
        policy = self.name, self.url, self.auth, self.allow, self.block, self.pages, self.limit
        return sha256(json.dumps(policy).encode()).hexdigest()

    def describe(self) -> dict:
        # Never return a path, full URL, malformed user input or key to the browser.
        return {
            "provider": self.name if self.name in PROVIDERS | {"disabled", "mock"} else "unknown",
            "host": urlsplit(self.url).hostname if not self.problem and self.name != "mock" else None,
            "max_results": self.limit, "max_pages": self.pages,
            "allowed_count": len(self.allow), "blocked_count": len(self.block),
            "timeout": self.timeout,
            "configured": self.problem is None,
        }

    def _parameters(self, query: str, limit: int, days: int | None) -> dict:
        if self.name == "tavily":
            payload = {
                "query": query, "max_results": limit, "search_depth": "basic",
                "include_answer": False, "include_raw_content": False, "include_published_date": True,
            }
            news = re.search(r"\b(?:news|headlines?)\b|新闻|要闻|快讯|头条|资讯", query, re.I)
            if news:
                payload["topic"] = "news"
            if days:
                # A live page may have an old publication date. Request a fresh
                # copy rather than excluding the page by its first publication.
                if not news and re.search(
                    r"\b(?:weather|forecasts?|prices?|exchange rates?|quotes?|live scores?)\b"
                    r"|天气|预报|气温|价格|股价|汇率|行情|实时比分", query, re.I,
                ):
                    payload["max_age_hours"] = 1
                elif days in {1, 7, 30, 365}:
                    payload["time_range"] = {1: "day", 7: "week", 30: "month", 365: "year"}[days]
                else:
                    payload["start_date"] = (date.today() - timedelta(days=min(days, 365))).isoformat()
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
            if not allows("example.com", self.allow, self.block):
                return []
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
        seen = set()
        valid = False
        for item in rows[:500]:
            if not isinstance(item, dict):
                continue
            link = public_link(_text(item, "url", "link", "href").strip())
            if not link or link.key in seen:
                continue
            valid = True
            if not allows(link.host, self.allow, self.block):
                continue
            seen.add(link.key)
            result = SearchResult(
                title=_plain(item, 300, "title", "name") or link.host,
                url=link.url,
                snippet=_plain(item, 1500, "snippet", "summary", "content", "description"),
                source=_plain(item, 100, "source", "engine") or self.name,
                published_at=_plain(item, 80, "published_at", "date", "publishedDate",
                                    "published_date") or None,
            )
            if self.key and any(self.key in (v or "") for v in result.to_dict().values()):
                raise SearchError("Web search service returned credential material. Response discarded.")
            results.append(result)
            if len(results) >= limit:
                break
        if rows and not valid:
            raise ValueError()
        return results


def get_search_provider(settings: Settings | None = None) -> SearchProvider:
    settings = settings or get_settings()
    name = settings.web_search_provider.strip().lower()
    name = ALIASES.get(name, name)
    invalid = False
    try:
        allow = domains(settings.web_search_allow_domains)
        block = domains(settings.web_search_block_domains)
    except ValueError:
        allow = block = ()
        invalid = True
    return SearchProvider(
        name, settings.web_search_base_url or DEFAULTS.get(name, ""),
        settings.web_search_api_key, settings.web_search_auth,
        max(1, min(20, settings.web_search_max_results)),
        max(1, min(20, settings.web_search_timeout_seconds)),
        allow, block, invalid, settings.web_search_fetch_max_pages,
    )


def search_web(
    query: str, *, max_results: int | None = None, recency_days: int | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    query = " ".join(query.strip().split())
    if not query:
        raise ValueError("Query is required")
    if len(query) > 360:
        raise ValueError("Search query exceeds 360 characters")
    provider = get_search_provider(settings)
    limit = provider.limit if max_results is None else max_results
    results = provider.search(query, max_results=limit, recency_days=recency_days)
    return {"query": query, "provider": provider.name, "results": [r.to_dict() for r in results]}


def _plain(item: dict, limit: int, *keys: str) -> str:
    value = unescape(_text(item, *keys)[:limit * 4])
    if re.search(r"(?i)(?:[|｜]DSML|<\s*/?\s*(?:tool_calls?|invoke|function_calls?|tool_use)\b)", value):
        return ""
    value = re.sub(r"</?(?:b|em|strong|mark|br|span)(?:\s[^>]{0,200})?/?>", "", value, flags=re.I)
    value = re.sub(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]", " ", value)
    return " ".join(value.split())[:limit]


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


def search_rows(output: object) -> list[dict]:
    if isinstance(output, str):
        try:
            output = json.loads(output)
        except (ValueError, RecursionError):
            return []
    items = output.get("results") if isinstance(output, dict) else None
    if not isinstance(items, list):
        return []
    rows = []
    seen = set()
    for item in items[:500]:
        if not isinstance(item, dict):
            continue
        link = public_link(item.get("url"))
        if not link or link.key in seen:
            continue
        seen.add(link.key)
        rows.append({
            "url": link.url, "title": _plain(item, 240, "title") or link.host,
            "snippet": _plain(item, 1500, "snippet"), "source": _plain(item, 100, "source"),
            "published_at": _plain(item, 80, "published_at") or None,
        })
        if len(rows) == 20:
            break
    return rows


def bounded_search(output: dict, budget: int) -> dict:
    """Reserve full URLs first. Truncate excerpts across rows, never a destination."""

    def size(value):
        return len(json.dumps(value, ensure_ascii=False))

    result = {"query": _text(output, "query")[:360], "provider": _text(output, "provider")[:64],
              "results": [], "_truncated": True}
    if size(result) > budget:
        return {"results": [], "_truncated": True} if budget >= 35 else {}
    rows = search_rows(output)
    kept = []
    for row in rows:
        result["results"].append({**row, "title": row["title"][:96], "snippet": ""})
        if size(result) <= budget:
            kept.append(row)
        else:
            result["results"].pop()
    clipped = len(kept) != len(rows) or bool(output.get("_truncated"))
    for index, (raw, item) in enumerate(zip(kept, result["results"], strict=True)):
        share = (budget - size(result)) // (len(kept) - index)
        # Count escapes as well as characters in each serialized value.
        for key in ("title", "snippet"):
            start = len(item[key])
            value = raw[key]
            if start >= len(value) or not share:
                clipped |= start < len(value)
                continue
            target = size(item[key]) + share
            low, high = start, min(len(value), start + share)
            while low < high:
                mid = (low + high + 1) // 2
                if size(value[:mid]) <= target:
                    low = mid
                else:
                    high = mid - 1
            share -= size(value[:low]) - size(item[key])
            item[key] = value[:low]
            clipped |= low < len(value)
    if not clipped:
        result.pop("_truncated")
    return result
