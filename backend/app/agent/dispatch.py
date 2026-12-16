"""A graph step dispatches exactly one action through ToolExecutor.

Search pages are queued, not executed recursively. This makes every external page
a separate audited action with the same approval and cancellation semantics.
"""

from typing import TYPE_CHECKING

from app.agent.constants import MCP_FETCH_TOOL_NAME, WEB_SEARCH_TOOL_NAME
from app.agent.events import emit_event
from app.core.mcp_security import McpIdentity
from app.schemas import AgentExecutionState, AgentToolPlan, ToolRunResponse
from app.services.tool_identity import tool_signature

if TYPE_CHECKING:
    from app.agent.runtime import AgentRuntime


class ToolDispatcher:
    def __init__(self, runtime: "AgentRuntime"):
        self.runtime = runtime
        self.pending_signature: str | None = None
        self.approved_signature: str | None = None

    def _get(self, name):
        registry = self.runtime.plugin_registry
        return registry.get(name) if registry else None

    async def run(self, state: AgentExecutionState, *, confirmed: bool = False) -> ToolRunResponse:
        plan = state.plan
        tool = self._get(plan.tool_name) if plan.tool_name else None
        if tool is None:
            return ToolRunResponse(
                tool_name=plan.tool_name or "unknown", status="failed",
                error=f"Tool is not available: {plan.tool_name}",
            )
        # Keep a reference to this exact tool across awaits. A concurrent catalog
        # refresh cannot silently replace it between validation and dispatch.
        signature = tool_signature(tool) if confirmed or plan.requires_confirmation else None
        if confirmed and (not signature or signature != self.approved_signature):
            return ToolRunResponse(
                tool_name=plan.tool_name, status="failed",
                error="Tool configuration changed. Check the target and submit a new request.",
            )
        self.approved_signature = self.pending_signature = None
        result = await self.runtime.tool_executor.run(
            tool, plan.arguments,
            confirmed=confirmed, require_confirmation=plan.requires_confirmation,
            session=self.runtime.session, user_id=state.user_id,
            conversation_id=state.conversation_id, task_id=state.task_id,
            identity=McpIdentity(user_id=state.user_id),
        )
        if getattr(result, "approval_required", False):
            self.pending_signature = signature or tool_signature(tool)
        return result

    async def execute(self, state: AgentExecutionState, *, confirmed: bool) -> None:
        plan = state.plan
        target = state.confirmed_search_target
        call = {
            "tool_name": plan.tool_name, "provider": plan.provider,
            "provider_tool_id": plan.provider_tool_id, "server_name": plan.server_name,
            "arguments": plan.arguments, "reason": plan.reason,
            **({"step": state.agent_run["step"], "source": plan.source} if state.agent_run else {}),
            "requires_confirmation": plan.requires_confirmation,
            **({"search_enrichment": True} if target else {}),
            **({"confirmed_approval_id": str(state.approval_id)} if confirmed else {}),
        }
        emit_event("tool_call", {**call, "trace_id": state.trace_id})
        result = await self.run(state, confirmed=confirmed)
        if result.approval_required:
            call["requires_confirmation"] = True
        if target:
            call["search_target"] = target
            state.confirmed_search_target = None
            observation = self.runtime._format_search_fetch_observation(result, target)
        elif (plan.tool_name.startswith("mcp_ref.") and result.status == "success"
              and isinstance(result.output, dict)):
            entry = {**result.output, "server_name": plan.server_name}
            if plan.provider_tool_id == "resources/read":
                state.mcp_resources.append(entry)
            else:
                state.mcp_prompts.append(entry)
            observation = f"Loaded {plan.provider_tool_id} from {plan.server_name} as quoted context."
        else:
            observation = self.runtime._format_tool_observation(result)
        output = result.model_dump()
        state.tool_calls.append({**call, "result": output})
        state.observations.append(observation)
        emit_event("tool_result", output)

        if result.approval_required:
            return
        if plan.tool_name == WEB_SEARCH_TOOL_NAME and result.status == "success":
            await self._queue_pages(state, result)
        elif target and not state.search_fetch_targets:
            self._finish_pages(state)

    async def _queue_pages(self, state: AgentExecutionState, result: ToolRunResponse):
        if not self.runtime.settings.web_search_fetch_results:
            return
        registry = self.runtime.plugin_registry
        if registry and hasattr(registry, "ensure_server"):
            await registry.ensure_server("fetch")
        tool = self._get(MCP_FETCH_TOOL_NAME)
        if tool is None or not tool.manifest.enabled:
            state.observations.append(
                "Search result page content was not fetched because the Fetch MCP tool "
                f"`{MCP_FETCH_TOOL_NAME}` is not available. "
                "Fall back to the web search titles, snippets, and source URLs."
            )
            return
        state.search_fetch_targets = self.runtime._search_result_fetch_targets(result)
        if not state.search_fetch_targets:
            state.observations.append(
                "Search results did not include any unique http/https URLs. "
                "Fall back to the search snippets."
            )

    def page_plan(self, target: dict[str, str]) -> AgentToolPlan | None:
        tool = self._get(MCP_FETCH_TOOL_NAME)
        if not tool or not tool.manifest.enabled or not self.runtime.settings.web_search_fetch_results:
            return None
        return AgentToolPlan(
            no_tool=False, source="page", tool_name=tool.manifest.name, provider=tool.provider,
            provider_tool_id=tool.provider_tool_id, server_name=tool.server_name,
            arguments={"url": target["url"], "max_length": self.runtime.routes._fetch_max_length()},
            reason="Fetch this search result page to supplement the saved search snippets.",
            requires_confirmation=self.runtime.agent_mode or tool.manifest.requires_confirmation,
        )

    def _finish_pages(self, state: AgentExecutionState):
        attempts = [call for call in state.tool_calls if call.get("search_enrichment")]
        if any(call["result"]["status"] == "success" for call in attempts):
            return
        state.observations.append(
            "All search result page fetches failed. Fall back to search titles, snippets "
            "and source URLs. Explain that page-body fetching failed."
        )
        fallback = self.runtime._search_results_fallback_answer(state)
        if fallback:
            state.final_answer = fallback
