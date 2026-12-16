"""Deterministic routing for explicit user intent, independent of model tools."""

import re
import json
from urllib.parse import unquote, urlparse

from app.agent.constants import (
    MCP_FETCH_TOOL_NAME, MCP_GITHUB_FILE_TOOL_IDS, MCP_GITHUB_SERVER_NAME,
    MCP_HUGGINGFACE_SERVER_NAME, WEB_SEARCH_TOOL_NAME,
)
from app.agent.events import emit_event
from app.agent.tool_selection import explicitly_named
from app.mcp.references import requested_references
from app.schemas import AgentExecutionState, AgentToolPlan
from app.services.plugin_registry import TOOL_PROVIDER_MCP_SERVER

FETCH_DEFAULT_MAX_LENGTH = 8000
FETCH_URL_RE = re.compile(r"https?://[^\s<>\"]+", re.IGNORECASE)
GITHUB_URL_RE = re.compile(r"https?://(?:www\.)?github\.com/[^\s<>\"]+", re.IGNORECASE)
HUGGINGFACE_URL_RE = re.compile(
    r"https?://(?:www\.)?(?:huggingface\.co|hf\.co)/[^\s<>\"]+",
    re.IGNORECASE,
)
FETCH_INTENT_TERMS = (
    "fetch",
    "read",
    "retrieve",
    "summarize",
    "summarise",
    "summary",
    "analyze",
    "analyse",
    "page",
    "webpage",
    "\u603b\u7ed3",
    "\u6458\u8981",
    "\u6982\u62ec",
    "\u6293\u53d6",
    "\u8bfb\u53d6",
    "\u5206\u6790",
    "\u7f51\u9875",
    "\u9875\u9762",
)
WEB_SEARCH_TRIGGER_TERMS = (
    "web search",
    "search web",
    "search online",
    "online search",
    "internet search",
    "\u8054\u7f51\u641c\u7d22",
    "\u641c\u7d22\u4e00\u4e0b",
    "\u4e0a\u7f51\u67e5",
    "\u7f51\u4e0a\u641c",
    "\u67e5\u6700\u65b0",
)
WEB_SEARCH_CURRENT_TERMS = (
    "latest",
    "today",
    "recent",
    "recently",
    "news",
    "\u6700\u65b0",
    "\u6700\u8fd1",
    "\u8fd1\u671f",
    "\u4eca\u5929",
    "\u73b0\u5728",
    "\u65b0\u95fb",
    "\u6d88\u606f",
    "\u8d44\u8baf",
)
WEB_SEARCH_CONTEXTUAL_CURRENT_RE = re.compile(
    r"\bcurrent(?:\s+[\w.#+-]+){0,4}\s+(?:price|weather|score|stock|release|"
    r"version|status|model|news|ceo|president)\b|\u5f53\u524d.{0,24}?(?:\u4ef7\u683c|\u5929\u6c14|\u80a1\u4ef7|"
    r"\u6c47\u7387|\u6bd4\u5206|\u884c\u60c5|\u7248\u672c|\u53d1\u5e03|"
    r"\u65b0\u95fb|\u6d88\u606f|\u8d44\u8baf|\u6a21\u578b|\u72b6\u6001)",
    re.IGNORECASE,
)
WEB_SEARCH_FACT_QUERY_TERMS = (
    "price",
    "weather",
    "score",
    "stock",
    "release",
    "version",
    "status",
    "model",
    "news",
    "\u4ec0\u4e48",
    "\u662f\u8c01",
    "\u591a\u5c11",
    "\u4ef7\u683c",
    "\u5929\u6c14",
    "\u80a1\u4ef7",
    "\u6c47\u7387",
    "\u6bd4\u5206",
    "\u884c\u60c5",
    "\u7248\u672c",
    "\u53d1\u5e03",
    "\u65b0\u95fb",
    "\u6d88\u606f",
    "\u8d44\u8baf",
)
WEB_SEARCH_QUERY_FORMAT_TERMS = (
    "summarize",
    "summary",
    "bullet",
    "bullets",
    "bullet points",
    "list",
    "answer in chinese",
    "respond in chinese",
    "explain",
    "\u5206\u6761\u603b\u7ed3\u4e00\u4e0b",
    "\u5206\u6761\u603b\u7ed3",
    "\u5206\u6761",
    "\u603b\u7ed3\u4e00\u4e0b",
    "\u603b\u7ed3",
    "\u7528\u4e2d\u6587\u56de\u7b54",
    "\u4e2d\u6587\u56de\u7b54",
    "\u8bf4\u660e\u4e00\u4e0b",
    "\u89e3\u91ca\u4e00\u4e0b",
)
WEB_SEARCH_QUERY_QUESTION_NOISE = (
    "what are",
    "what is",
    "tell me",
    "\u6709\u4ec0\u4e48",
    "\u6709\u54ea\u4e9b",
    "\u4ec0\u4e48",
    "\u54ea\u4e9b",
)
WEB_SEARCH_QUERY_LABEL_RE = re.compile(
    r"^\s*(?:search\s+query|query|rewritten\s+query|final\s+query|"
    r"\u641c\u7d22\u8bcd|\u67e5\u8be2)[:\uff1a]\s*",
    re.IGNORECASE,
)
WEB_SEARCH_QUESTION_RE = re.compile(r"\b(who|what|when|where|which|how many|how much)\b")


class DirectRoutes:
    def __init__(self, runtime):
        self.runtime = runtime

    @property
    def plugin_registry(self):
        return self.runtime.plugin_registry

    @property
    def settings(self):
        return self.runtime.settings

    @property
    def model_gateway(self):
        return self.runtime.model_gateway

    @property
    def mcp_client(self):
        return self.runtime.mcp_client

    async def match(self, state: AgentExecutionState) -> AgentToolPlan | None:
        for target in requested_references(state.message, self.mcp_client):
            if any(call["tool_name"] == target["tool"] and call["arguments"] == target["arguments"]
                   for call in state.tool_calls):
                continue
            tool = self.plugin_registry.get(target["tool"])
            if tool is not None:
                return AgentToolPlan(
                    no_tool=False, tool_name=target["tool"], provider=tool.provider,
                    provider_tool_id=tool.provider_tool_id, server_name=tool.server_name,
                    arguments=target["arguments"], reason="读取你指定的 MCP 上下文。",
                    requires_confirmation=tool.manifest.requires_confirmation,
                )
        if state.tool_calls:
            return None
        github_plan = self._plan_github_tool(state)
        if github_plan is not None:
            return github_plan
        path = self._extract_read_file_path(state.message)
        if path is not None and self._requests_file_read(state.message):
            tool = self.plugin_registry.get("read_file") if self.plugin_registry else None
            return AgentToolPlan(
                no_tool=False,
                tool_name="read_file",
                provider=tool.provider if tool else "local_plugin",
                provider_tool_id=tool.provider_tool_id if tool else "read_file",
                server_name=tool.server_name if tool else None,
                arguments={"path": path},
                reason="The user asked to read a local file before answering.",
                requires_confirmation=bool(tool and tool.manifest.requires_confirmation),
            )
        if self._requests_huggingface_tool(state.message):
            return self._plan_huggingface_tool(state)
        fetch_plan = self._plan_fetch_tool(state)
        if fetch_plan is not None:
            return fetch_plan
        if self._requests_web_search(state.message):
            tool = self.plugin_registry.get(WEB_SEARCH_TOOL_NAME) if self.plugin_registry else None
            return AgentToolPlan(
                no_tool=False,
                tool_name=WEB_SEARCH_TOOL_NAME,
                provider=tool.provider if tool else "local_plugin",
                provider_tool_id=tool.provider_tool_id if tool else WEB_SEARCH_TOOL_NAME,
                server_name=tool.server_name if tool else None,
                arguments=await self._web_search_arguments(state.message),
                reason="The user asked for current or external web information.",
                requires_confirmation=bool(
                    tool and tool.manifest.enabled
                    and (tool.manifest.requires_confirmation or self.settings.web_search_require_confirmation)
                ),
            )
        if self.runtime._tool_availability_answer(state.message) is not None:
            return AgentToolPlan(no_tool=True, reason="The user asked about available tools.")
        return self._plan_mcp_tool(state)

    async def prepare_tool_route(self, message: str) -> None:
        registry = self.plugin_registry
        if not registry or not hasattr(registry, "ensure_server"):
            return
        server = None
        if self._extract_github_reference(message):
            server = MCP_GITHUB_SERVER_NAME
        elif self._requests_huggingface_tool(message):
            server = MCP_HUGGINGFACE_SERVER_NAME
        elif self._extract_fetch_url(message):
            server = "fetch"
        elif specific := re.search(r"\bmcp\.([\w-]+)\.", message):
            server = specific.group(1)
        if server and not registry.discovery_status(server)["discovered"]:
            emit_event("status", {"label": "discovering_tools", "server": server})
            await registry.ensure_server(server)

    def _plan_early_confirmable_tool(self, state: AgentExecutionState) -> AgentToolPlan | None:
        if self._extract_github_reference(state.message) is not None:
            plan = self._plan_github_tool(state)
        elif self._requests_huggingface_tool(state.message):
            return None
        else:
            plan = self._plan_fetch_tool(state)
        if (
            plan is not None
            and not plan.no_tool
            and plan.requires_confirmation
        ):
            return plan
        return None

    def _plan_fetch_tool(self, state: AgentExecutionState) -> AgentToolPlan | None:
        url = self._extract_fetch_url(state.message)
        if url is None:
            return None
        tool = self.plugin_registry.get(MCP_FETCH_TOOL_NAME) if self.plugin_registry else None
        if tool is None:
            if not self._requests_fetch_url(state.message):
                return None
            return AgentToolPlan(
                no_tool=True,
                reason="The user asked to read a specific web page, but the fetch MCP tool is not available.",
            )
        return AgentToolPlan(
            no_tool=False,
            tool_name=tool.manifest.name,
            provider=tool.provider,
            provider_tool_id=tool.provider_tool_id,
            server_name=tool.server_name,
            arguments={"url": url, "max_length": self._fetch_max_length()},
            reason="The user asked to fetch and summarize a specific web page URL.",
            requires_confirmation=tool.manifest.requires_confirmation,
        )

    def _plan_github_tool(self, state: AgentExecutionState) -> AgentToolPlan | None:
        reference = self._extract_github_reference(state.message)
        if reference is None:
            return None
        if not reference["path"]:
            request_text = self._message_without_urls(state.message)
            requested_path = self._extract_read_file_path(request_text)
            if requested_path is None and re.search(
                r"(?<![A-Za-z0-9_.-])readme(?![A-Za-z0-9_.-])", request_text, re.IGNORECASE
            ):
                requested_path = "README.md"
            if requested_path is not None:
                reference = {**reference, "path": requested_path.replace("\\", "/")}
        tool = self._find_mcp_tool(MCP_GITHUB_SERVER_NAME, MCP_GITHUB_FILE_TOOL_IDS)
        if tool is None:
            return AgentToolPlan(
                no_tool=True,
                reason=(
                    "The user shared a GitHub link, but the GitHub MCP file-content "
                    "tool is not available."
                ),
            )
        return AgentToolPlan(
            no_tool=False,
            tool_name=tool.manifest.name,
            provider=tool.provider,
            provider_tool_id=tool.provider_tool_id,
            server_name=tool.server_name,
            arguments=self._github_file_arguments(tool, reference),
            reason="The user shared a GitHub link, so read repository content through GitHub MCP before answering.",
            requires_confirmation=tool.manifest.requires_confirmation,
        )

    def _plan_huggingface_tool(self, state: AgentExecutionState) -> AgentToolPlan | None:
        if not self._requests_huggingface_tool(state.message):
            return None
        tools = self._find_mcp_server_tools(MCP_HUGGINGFACE_SERVER_NAME)
        if not tools:
            return AgentToolPlan(
                no_tool=True,
                reason=(
                    "The user asked for Hugging Face Hub resources, but the "
                    "Hugging Face MCP server is not available."
                ),
            )
        tool = self._select_huggingface_tool(state.message, tools)
        tool = tool or explicitly_named(state.message, tools)
        if tool is None:
            return None
        arguments = self._huggingface_arguments(tool, state.message)
        reason = "The user asked to search or read Hugging Face Hub resources through MCP."
        return AgentToolPlan(
            no_tool=False,
            tool_name=tool.manifest.name,
            provider=tool.provider,
            provider_tool_id=tool.provider_tool_id,
            server_name=tool.server_name,
            arguments=arguments,
            reason=reason,
            requires_confirmation=tool.manifest.requires_confirmation,
        )

    def _plan_mcp_tool(self, state: AgentExecutionState) -> AgentToolPlan | None:
        if not self.plugin_registry or not hasattr(self.plugin_registry, "list_tools"):
            return None
        candidates = [
            tool
            for tool in self.plugin_registry.list_tools()
            if tool.provider == TOOL_PROVIDER_MCP_SERVER
        ]
        tool = explicitly_named(state.message, candidates)
        if tool is None:
            return None
        # Required parameters must be chosen explicitly, never manufactured
        # from a partial name match. Agent mode can propose a validated call.
        if tool.manifest.parameters.get("required"):
            if self.runtime.agent_mode:
                return None
            return AgentToolPlan(
                reason="这个工具需要参数，请在分步执行中描述用途和所需参数。",
                stop_code="needs_arguments",
            )
        return AgentToolPlan(
            no_tool=False, tool_name=tool.manifest.name,
            provider=tool.provider, provider_tool_id=tool.provider_tool_id,
            server_name=tool.server_name, arguments={},
            reason="使用你明确指定的工具。",
            requires_confirmation=tool.manifest.requires_confirmation,
        )

    def _requests_fetch_url(self, message: str) -> bool:
        lowered = message.lower()
        return any(term in lowered for term in FETCH_INTENT_TERMS)

    def _fetch_max_length(self) -> int:
        return max(1, min(FETCH_DEFAULT_MAX_LENGTH, self.settings.max_tool_output_chars))

    def _extract_fetch_url(self, message: str) -> str | None:
        match = FETCH_URL_RE.search(message)
        if match is None:
            return None
        return match.group(0).rstrip(".,;:!?)\u3002\uff0c\uff1b\uff1a\uff01\uff1f\uff09\u3011\u300d'\"")

    def _extract_github_reference(self, message: str) -> dict[str, str] | None:
        match = GITHUB_URL_RE.search(message)
        if match is None:
            return None
        url = match.group(0).rstrip(".,;:!?)\u3002\uff0c\uff1b\uff1a\uff01\uff1f\uff09\u3011\u300d'\"")
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            return None
        if parsed.netloc.lower() not in {"github.com", "www.github.com"}:
            return None
        parts = [unquote(part) for part in parsed.path.strip("/").split("/") if part]
        if len(parts) < 2:
            return None
        owner = parts[0]
        repo = parts[1].removesuffix(".git")
        if not owner or not repo:
            return None
        reference = {
            "url": url,
            "owner": owner,
            "repo": repo,
            "path": "",
            "ref": "",
        }
        if len(parts) >= 5 and parts[2] == "blob":
            reference["ref"] = parts[3]
            reference["path"] = "/".join(parts[4:])
        elif len(parts) >= 4 and parts[2] == "tree":
            reference["ref"] = parts[3]
            reference["path"] = "/".join(parts[4:])
        return reference

    def _find_mcp_tool(self, server_name: str, provider_tool_ids: tuple[str, ...]):
        if not self.plugin_registry or not hasattr(self.plugin_registry, "list_tools"):
            return None
        for provider_tool_id in provider_tool_ids:
            for tool in self.plugin_registry.list_tools():
                if (
                    tool.provider == TOOL_PROVIDER_MCP_SERVER
                    and tool.server_name == server_name
                    and tool.provider_tool_id == provider_tool_id
                    and tool.manifest.enabled
                ):
                    return tool
        return None

    def _find_mcp_server_tools(self, server_name: str) -> list:
        if not self.plugin_registry or not hasattr(self.plugin_registry, "list_tools"):
            return []
        return [
            tool
            for tool in self.plugin_registry.list_tools()
            if (
                tool.provider == TOOL_PROVIDER_MCP_SERVER
                and tool.server_name == server_name
                and tool.manifest.enabled
            )
        ]

    def _requests_huggingface_tool(self, message: str) -> bool:
        lowered = message.lower()
        return (
            "hugging face" in lowered
            or "huggingface" in lowered
            or "hf.co/" in lowered
            or "huggingface.co/" in lowered
            or "\u62b1\u62b1\u8138" in lowered
        )

    def _select_huggingface_tool(self, message: str, tools: list):
        lowered = message.lower()
        category_terms = [
            (
                ("repo", "repository", "details", "readme", "\u4ed3\u5e93", "\u8be6\u60c5"),
                ("hub_repo_details", "repo_details", "repository details"),
            ),
            (
                ("dataset", "datasets", "\u6570\u636e\u96c6"),
                ("dataset_search", "hub_repo_search", "repo_search"),
            ),
            (("space", "spaces"), ("space_search", "spaces semantic search")),
            (("paper", "papers", "\u8bba\u6587"), ("paper_search", "papers semantic search")),
            (
                ("doc", "docs", "documentation", "peft", "lora", "\u6587\u6863"),
                ("hf_doc_search", "doc_search", "documentation"),
            ),
            (("job", "jobs", "run", "manage", "\u8fd0\u884c", "\u7ba1\u7406"), ("job", "jobs")),
            (
                ("model", "models", "\u6a21\u578b", "qwen", "quant", "\u91cf\u5316"),
                ("model_search", "hub_repo_search", "repo_search"),
            ),
        ]
        if HUGGINGFACE_URL_RE.search(message):
            category_terms.insert(
                0,
                (("repo",), ("hub_repo_details", "repo_details", "repository details")),
            )
        for message_terms, tool_terms in category_terms:
            if not any(term in lowered for term in message_terms):
                continue
            matched = self._find_tool_by_terms(tools, tool_terms)
            if matched is not None:
                return matched
        return None

    def _find_tool_by_terms(self, tools: list, terms: tuple[str, ...]):
        for tool in tools:
            haystack = " ".join(
                [
                    tool.manifest.name.lower(),
                    str(tool.provider_tool_id or "").lower(),
                    tool.manifest.description.lower(),
                ]
            )
            if any(term in haystack for term in terms):
                return tool
        return None

    def _huggingface_arguments(self, tool, message: str) -> dict[str, str | list[str]]:
        schema = tool.manifest.parameters if isinstance(tool.manifest.parameters, dict) else {}
        properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        required = set(schema.get("required") or [])
        reference = self._extract_huggingface_reference(message)
        arguments: dict[str, str | list[str]] = {}

        def accepts(name: str) -> bool:
            return not properties or name in properties or name in required

        if reference is not None:
            for name in ("repo_id", "repository", "id"):
                if accepts(name):
                    arguments[name] = reference["repo_id"]
                    break
            if accepts("repo_type"):
                arguments["repo_type"] = reference["repo_type"]
            elif accepts("type"):
                arguments["type"] = reference["repo_type"]
            if accepts("url"):
                arguments["url"] = reference["url"]

        if accepts("repo_types"):
            repo_type = self._infer_huggingface_repo_type(message)
            if repo_type is not None:
                arguments["repo_types"] = [repo_type]

        query_value = self._huggingface_query(message)
        for name in ("query", "q", "search", "text", "prompt"):
            if accepts(name) and name not in arguments:
                arguments[name] = query_value
                break
        return arguments

    def _huggingface_query(self, message: str) -> str:
        query = " ".join(message.strip().split())
        query = re.split(
            r"\b(?:and\s+)?(?:summari[sz]e|list|show)\b|[\uff0c,]\s*(?:and\s+)?summari[sz]e|\u5e76\u603b\u7ed3",
            query,
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0].strip(" .,\u3002\uff0c")
        english_patterns = [
            r"^(?:please\s+)?(?:search|find|look\s+up|show)\s+(?:on\s+)?hugging\s+face\s+(?:hub\s+)?(?:models?|datasets?|spaces?|papers?|docs?|documentation)?\s*(?:for|about)?\s*",
            r"^(?:please\s+)?(?:search|find|look\s+up|show)\s+(?:hugging\s+face\s+)?(?:models?|datasets?|spaces?|papers?|docs?|documentation)\s+(?:for|about)\s+",
        ]
        for pattern in english_patterns:
            query = re.sub(pattern, "", query, flags=re.IGNORECASE).strip()
        chinese_replacements = (
            "\u5728 Hugging Face \u4e0a",
            "\u5728 HuggingFace \u4e0a",
            "Hugging Face \u4e0a",
            "HuggingFace \u4e0a",
            "\u641c\u7d22",
            "\u67e5\u4e00\u4e0b",
            "\u67e5",
            "\u627e",
        )
        for term in chinese_replacements:
            query = query.replace(term, " ")
        query = " ".join(query.strip(" .,\u3002\uff0c").split())
        return query or " ".join(message.strip().split())

    def _extract_huggingface_reference(self, message: str) -> dict[str, str] | None:
        match = HUGGINGFACE_URL_RE.search(message)
        if match is None:
            return None
        url = match.group(0).rstrip(".,;:!?)\u3002\uff0c\uff1b\uff1a\uff01\uff1f\uff09\u3011\u300d'\"")
        parsed = urlparse(url)
        parts = [unquote(part) for part in parsed.path.strip("/").split("/") if part]
        repo_type = "model"
        if parts and parts[0] in {"datasets", "spaces"}:
            repo_type = "dataset" if parts[0] == "datasets" else "space"
            parts = parts[1:]
        if len(parts) < 2:
            return None
        return {"url": url, "repo_id": "/".join(parts[:2]), "repo_type": repo_type}

    def _infer_huggingface_repo_type(self, message: str) -> str | None:
        lowered = message.lower()
        if any(term in lowered for term in ("dataset", "datasets", "\u6570\u636e\u96c6")):
            return "dataset"
        if any(term in lowered for term in ("space", "spaces")):
            return "space"
        if any(term in lowered for term in ("model", "models", "\u6a21\u578b", "qwen", "quant", "\u91cf\u5316")):
            return "model"
        return None

    def _github_file_arguments(self, tool, reference: dict[str, str]) -> dict[str, str]:
        schema = tool.manifest.parameters if isinstance(tool.manifest.parameters, dict) else {}
        properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        required = set(schema.get("required") or [])

        def accepts(name: str) -> bool:
            return not properties or name in properties or name in required

        arguments: dict[str, str] = {}
        if accepts("owner"):
            arguments["owner"] = reference["owner"]
        if accepts("repo"):
            arguments["repo"] = reference["repo"]
        if accepts("repository"):
            arguments["repository"] = f"{reference['owner']}/{reference['repo']}"
        if reference["path"] or accepts("path"):
            arguments["path"] = reference["path"]
        if reference["ref"]:
            if accepts("ref"):
                arguments["ref"] = reference["ref"]
            elif accepts("sha"):
                arguments["sha"] = reference["ref"]
            elif accepts("branch"):
                arguments["branch"] = reference["ref"]
        if accepts("url"):
            arguments["url"] = reference["url"]
        return arguments

    def _message_without_urls(self, message: str) -> str:
        return FETCH_URL_RE.sub(" ", message)

    def _requests_web_search(self, message: str) -> bool:
        lowered = self._message_without_urls(message).lower()
        if any(term in lowered for term in WEB_SEARCH_TRIGGER_TERMS):
            return True
        has_current_fact_signal = any(
            term in lowered for term in WEB_SEARCH_CURRENT_TERMS
        ) or WEB_SEARCH_CONTEXTUAL_CURRENT_RE.search(lowered)
        if not has_current_fact_signal:
            return False
        return (
            WEB_SEARCH_QUESTION_RE.search(lowered) is not None
            or "\uff1f" in lowered
            or "?" in lowered
            or any(term in lowered for term in WEB_SEARCH_FACT_QUERY_TERMS)
        )

    async def _web_search_arguments(self, message: str) -> dict[str, str | int]:
        arguments: dict[str, str | int] = {
            "query": await self._normalized_web_search_query(message)
        }
        recency_days = self._infer_web_search_recency_days(message)
        if recency_days is not None:
            arguments["recency_days"] = recency_days
        return arguments

    async def _normalized_web_search_query(self, message: str) -> str:
        tool = self.plugin_registry.get(WEB_SEARCH_TOOL_NAME) if self.plugin_registry else None
        if not self.settings.web_search_rewrite_query or (tool and not tool.manifest.enabled):
            return self._fallback_web_search_query(message)
        try:
            candidate = await self.model_gateway.normalize_web_search_query(message)
        except Exception:
            candidate = ""
        query = self._clean_web_search_query(candidate, message)
        if query:
            return query
        return self._fallback_web_search_query(message)

    def _clean_web_search_query(self, candidate: str, message: str) -> str:
        text = str(candidate or "").strip()
        if not text:
            return ""
        if text.startswith("```"):
            text = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", text)
            text = re.sub(r"\s*```$", "", text).strip()
        parsed_query = self._query_from_json_text(text)
        if parsed_query is not None:
            text = parsed_query
        text = next((line.strip() for line in text.splitlines() if line.strip()), "")
        text = re.sub(r"^\s*[-*#\d.)\]]+\s*", "", text).strip()
        text = WEB_SEARCH_QUERY_LABEL_RE.sub("", text).strip()
        text = re.sub(
            r"(?i)^the\s+(?:best|concise|final)?\s*search\s+query\s+"
            r"(?:is|should\s+be)\s*[:\uff1a]?\s*",
            "",
            text,
        ).strip()
        text = text.strip("`'\"\u201c\u201d\u2018\u2019")
        text = self._remove_query_format_terms(text)
        text = self._compact_query_text(text)
        if not text:
            return ""
        lowered = text.lower()
        if any(term in lowered for term in ("query should", "i would search", "here is")):
            return ""
        if any(term.lower() in lowered for term in WEB_SEARCH_QUERY_FORMAT_TERMS):
            return ""
        if any(term.lower() in lowered for term in WEB_SEARCH_QUERY_QUESTION_NOISE):
            return ""
        if text == self._compact_query_text(message):
            return ""
        if len(text) > 120:
            return ""
        if len(re.findall(r"\S+", text)) > 14:
            return ""
        return text

    def _query_from_json_text(self, text: str) -> str | None:
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return None
        if isinstance(parsed, str):
            return parsed
        if isinstance(parsed, dict):
            for key in ("query", "search_query", "q"):
                value = parsed.get(key)
                if isinstance(value, str):
                    return value
        return None

    def _fallback_web_search_query(self, message: str) -> str:
        text = self._message_without_urls(message)
        lowered = text.lower()
        has_ai = "ai" in lowered or "\u4eba\u5de5\u667a\u80fd" in text
        has_news = "news" in lowered or "\u65b0\u95fb" in text or "\u6d88\u606f" in text
        if has_ai and has_news:
            if any(term in lowered for term in ("today", "now", "\u4eca\u5929", "\u73b0\u5728")):
                return "AI news today"
            return "latest AI news"

        for term in (*WEB_SEARCH_TRIGGER_TERMS, *WEB_SEARCH_QUERY_FORMAT_TERMS):
            text = re.sub(re.escape(term), " ", text, flags=re.IGNORECASE)
        text = re.sub(
            r"(?i)\b(?:please|could\s+you|can\s+you|tell\s+me|find|search|look\s+up)\b",
            " ",
            text,
        )
        for term in (
            "\u8bf7",
            "\u4e00\u4e0b",
            "\u5e2e\u6211",
            "\u67e5\u4e00\u4e0b",
            "\u6709\u4ec0\u4e48",
            "\u6709\u54ea\u4e9b",
        ):
            text = text.replace(term, " ")
        text = self._remove_query_format_terms(text)
        text = self._compact_query_text(text)
        return text[:120].strip() or "latest news"

    def _remove_query_format_terms(self, text: str) -> str:
        cleaned = text
        for term in WEB_SEARCH_QUERY_FORMAT_TERMS:
            cleaned = re.sub(re.escape(term), " ", cleaned, flags=re.IGNORECASE)
        return cleaned

    def _compact_query_text(self, text: str) -> str:
        text = re.sub(r"[\r\n\t]+", " ", text)
        text = re.sub(r"[，,。.!！?？；;：:、]+", " ", text)
        return " ".join(text.strip().split())

    def _infer_web_search_recency_days(self, message: str) -> int | None:
        lowered = message.lower()
        if any(term in lowered for term in ("today", "now", "\u4eca\u5929", "\u73b0\u5728")):
            return 1
        if any(term in lowered for term in ("latest", "current", "news", "\u6700\u65b0", "\u65b0\u95fb")):
            return 7
        return None

    def _requests_file_read(self, message: str) -> bool:
        lowered = message.lower()
        read_terms = ("read", "open", "inspect", "读取", "读一下", "查看", "看看")
        summary_terms = ("summarize", "summary", "总结", "概括", "归纳")
        return any(term in lowered for term in read_terms) and (
            any(term in lowered for term in summary_terms)
            or self._extract_read_file_path(message) is not None
        )

    def _extract_read_file_path(self, message: str) -> str | None:
        quoted = re.search(r"[`\"'“”‘’]([^`\"'“”‘’]+\.[A-Za-z0-9]+)[`\"'“”‘’]", message)
        if quoted:
            return quoted.group(1).strip()
        bare = re.search(
            r"(?P<path>[\w./\\-]+\.(?:md|txt|py|json|ya?ml|toml))",
            message,
            re.IGNORECASE,
        )
        if bare:
            return bare.group("path").strip(" 。.!！？,，")
        return None
