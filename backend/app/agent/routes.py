"""Deterministic routing for explicit user intent, independent of model tools."""

import re

from app.agent.constants import MCP_FETCH_TOOL_NAME, WEB_SEARCH_TOOL_NAME
from app.agent.hub_routes import hub_request
from app.agent.events import emit_event
from app.agent.search_intent import SearchIntent, offline, search_intent
from app.core.public_web import first_url, public_link, without_urls
from app.services.web_search import get_search_provider
from app.agent.tool_selection import explicitly_named
from app.mcp.references import requested_references
from app.schemas import AgentExecutionState, AgentToolPlan
from app.services.plugin_registry import TOOL_PROVIDER_MCP_SERVER

FETCH_DEFAULT_MAX_LENGTH = 8000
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
        if offline(state.message):
            if not state.tool_calls and not first_url(state.message):
                local = self._plan_read_file(state)
                if local:
                    return local
            return AgentToolPlan(reason="按要求跳过联网工具。")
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
        if hub := self._hub_plan(state.message):
            return hub
        if first_url(state.message):
            return self._plan_fetch_tool(state)
        if local := self._plan_read_file(state):
            return local
        if intent := search_intent(state.message):
            plan = self._search_plan(intent)
            if not plan.requires_confirmation and self._can_rewrite():
                plan.arguments = await intent.arguments(
                    self.model_gateway, state.message, rewrite=True,
                    timeout=self.settings.web_search_rewrite_timeout_seconds,
                )
            return plan
        if self.runtime._tool_availability_answer(state.message) is not None:
            return AgentToolPlan(no_tool=True, reason="The user asked about available tools.")
        return self._plan_mcp_tool(state)

    def _plan_read_file(self, state: AgentExecutionState) -> AgentToolPlan | None:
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
        return None

    def _can_rewrite(self) -> bool:
        tool = self.plugin_registry.get(WEB_SEARCH_TOOL_NAME) if self.plugin_registry else None
        return bool(tool and tool.manifest.enabled and self.settings.web_search_rewrite_query
                    and (not self.runtime.turn or not get_search_provider(self.settings).problem))

    def _search_plan(self, intent: SearchIntent) -> AgentToolPlan:
        tool = self.plugin_registry.get(WEB_SEARCH_TOOL_NAME) if self.plugin_registry else None
        return AgentToolPlan(
            no_tool=False, tool_name=WEB_SEARCH_TOOL_NAME,
            provider=tool.provider if tool else "local_plugin",
            provider_tool_id=tool.provider_tool_id if tool else WEB_SEARCH_TOOL_NAME,
            server_name=tool.server_name if tool else None,
            arguments={"query": intent.query, **({"recency_days": intent.days} if intent.days else {})},
            reason="The user asked for current or external web information.",
            requires_confirmation=bool(
                tool and tool.manifest.enabled and (tool.manifest.requires_confirmation
                    or self.settings.web_search_require_confirmation or self.runtime.agent_mode)
            ),
        )

    async def prepare_tool_route(self, message: str) -> None:
        registry = self.plugin_registry
        if (not registry or not hasattr(registry, "ensure_server") or offline(message)
                or requested_references(message, self.mcp_client)):
            return
        url = first_url(message)
        if url and not public_link(url):
            return
        server = None
        if request := hub_request(message, url):
            if not request.ids:
                return
            server = request.server
        elif url:
            server = "fetch"
        elif specific := re.search(r"\bmcp\.([\w-]+)\.", message):
            server = specific.group(1)
        if server and not registry.discovery_status(server)["discovered"]:
            emit_event("status", {"label": "discovering_tools", "server": server})
            await registry.ensure_server(server)

    def _plan_early_confirmable_tool(self, state: AgentExecutionState) -> AgentToolPlan | None:
        message = state.message
        if offline(message) or requested_references(message, self.mcp_client):
            return None
        if hub := self._hub_plan(message):
            plan = hub
        elif first_url(message):
            plan = self._plan_fetch_tool(state)
        elif (not self._extract_read_file_path(message)
              and (self.runtime.agent_mode or self.settings.web_search_require_confirmation)
              and (intent := search_intent(message))):
            plan = self._search_plan(intent)
        else:
            return None
        if plan and not plan.no_tool and (plan.requires_confirmation or self.runtime.agent_mode):
            plan.requires_confirmation = True
            return plan
        return None

    def _plan_fetch_tool(self, state: AgentExecutionState) -> AgentToolPlan | None:
        url = first_url(state.message)
        if url is None:
            return None
        if not public_link(url):
            return AgentToolPlan(reason="网址不适合公开网页读取，请检查目标。", stop_code="invalid_target")
        tool = self.plugin_registry.get(MCP_FETCH_TOOL_NAME) if self.plugin_registry else None
        if tool is None:
            if not self._requests_fetch_url(state.message):
                return None
            return AgentToolPlan(
                no_tool=True,
                reason="网页读取服务暂不可用，请在运行详情中检查 Fetch MCP。本次未读取网页。",
                stop_code="unavailable",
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

    def _hub_plan(self, message: str) -> AgentToolPlan | None:
        url = first_url(message)
        path = None
        if url and "github.com/" in url.casefold():
            request_text = without_urls(message)
            path = self._extract_read_file_path(request_text)
            if path is None and re.search(r"(?<![\w.-])readme(?![\w.-])", request_text, re.I | re.ASCII):
                path = "README.md"
        request = hub_request(message, url, path)
        if not request:
            return None
        registry = self.plugin_registry
        return request.plan(registry.list_tools() if registry and hasattr(registry, "list_tools") else [])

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
