import asyncio
from typing import TYPE_CHECKING, Any

from app.agent.events import done_event, emit_event, emit_runtime_event, emit_status
from app.agent.search_intent import asks_search_capability
from app.agent.state import AgentGraphState
from app.schemas import AgentExecutionState, AgentToolPlan
from app.services.model_gateway import ModelRoute

if TYPE_CHECKING:
    from app.agent.runtime import AgentRuntime


class AgentGraphNodes:
    def __init__(self, runtime: "AgentRuntime") -> None:
        self.runtime = runtime

    async def ensure_conversation(self, state: AgentGraphState) -> dict[str, Any]:
        emit_status("ensure_conversation", state)
        conversation = await self.runtime._ensure_conversation_from_state(state)
        return {"conversation_id": conversation.id, "conversation": conversation,
                "workspace": self.runtime.turn.snapshot if self.runtime.turn else None}

    async def load_context(self, state: AgentGraphState) -> dict[str, Any]:
        emit_status("load_history", state)
        conversation_id = state.get("conversation_id")
        if conversation_id is None:
            raise RuntimeError("Cannot load history without a conversation")
        history, memory_summaries = [], []
        if not self.runtime.turn or not self.runtime.turn.stateless:
            history = await self.runtime._load_recent_history(conversation_id)
            if not self.runtime.turn or self.runtime.turn.summaries:
                memory_summaries = await self.runtime._load_active_memory_summaries(conversation_id)
        conversation = state.get("conversation")
        if conversation is not None and state.get("save_user_message", True):
            await self.runtime._auto_title_conversation(conversation, state["message"], history)
        return {
            "history": history, "memory_summaries": memory_summaries,
            "route": self.runtime.model_gateway.route(
                state.get("task_type", "conversation"), state["message"]
            ),
        }

    async def save_user_message(self, state: AgentGraphState) -> dict[str, Any]:
        if not state.get("save_user_message", True):
            return {}
        conversation_id = state.get("conversation_id")
        if conversation_id is None:
            raise RuntimeError("Cannot save user message without a conversation")
        await self.runtime._save_message(conversation_id, "user", state["message"])
        # A later model failure or disconnect must not orphan a committed first prompt.
        emit_status("save_user_message", state, conversation_id=str(conversation_id))
        return {}

    async def preflight_confirmable_tool(self, state: AgentGraphState) -> dict[str, Any]:
        execution_state = graph_state_to_execution_state(state)
        if (not state.get("max_tool_rounds") or (self.runtime.turn and not self.runtime.turn.tools)
                or asks_search_capability(state["message"])):
            return {}
        await self.runtime.routes.prepare_tool_route(state["message"])
        plan = self.runtime._plan_early_confirmable_tool(execution_state)
        if plan is None:
            return {}
        emit_status("planning", state)
        return self._publish_plan(state, plan)

    async def retrieve_context(self, state: AgentGraphState) -> dict[str, Any]:
        if (self.runtime.turn and self.runtime.turn.stateless) or asks_search_capability(state["message"]):
            return {}
        emit_status("retrieving_context", state)
        conversation_id = state.get("conversation_id")
        citations = []
        try:
            async with asyncio.timeout(self.runtime.settings.agent_retrieval_timeout_seconds):
                citations = self.runtime._dump_citations(
                    await self.runtime._retrieve_context(state["message"], conversation_id, state.get("history"))
                )
        except TimeoutError:
            await self.runtime.session.rollback()
            emit_status("retrieval_timeout", state)
        return {
            "citations": citations,
            "route": self.runtime.model_gateway.route(
                state.get("task_type", "conversation"), state["message"]
            ),
        }

    def _publish_plan(self, state: AgentGraphState, plan: AgentToolPlan, **extra):
        update = {"plan": plan, **extra}
        payload = plan.model_dump()
        if self.runtime.agent_mode:
            completed = state["tool_rounds"]
            run = {
                "id": (state.get("agent_run") or {}).get("id", state["trace_id"]),
                "step": completed if plan.no_tool else completed + 1,
                "limit": state["max_tool_rounds"],
                "completed": completed,
                "stage": ("finished" if plan.no_tool else
                          "approval" if plan.requires_confirmation else "executing"),
                "stop_code": (plan.stop_code or "complete") if plan.no_tool else None,
            }
            update["agent_run"] = payload["agent_run"] = run
        emit_event("plan", payload)
        return update

    async def plan(self, state: AgentGraphState) -> dict[str, Any]:
        if self.runtime.turn and not self.runtime.turn.tools:
            return self._publish_plan(state, AgentToolPlan(reason="本轮不使用工具"))
        if state.get("finish_search"):
            return self._publish_plan(state, AgentToolPlan(
                reason="已跳过后续网页读取，按已有来源回答。", stop_code="snippets_only",
            ))
        queue = state.get("search_fetch_targets")
        reached = state.get("tool_rounds", 0) >= state.get("max_tool_rounds", 0)
        if reached and (self.runtime.agent_mode or not (queue or state.get("confirmed_search_target"))):
            limit = state["max_tool_rounds"]
            plan = AgentToolPlan(
                stop_code="step_limit",
                reason=(f"本轮已执行 {limit} 步，按已有结果回答。" if self.runtime.agent_mode
                        else f"Stopped after the maximum of {limit} tool round(s)."),
            )
            return self._publish_plan(state, plan, search_fetch_targets=[])
        if name := state.get("confirmed_tool_name"):
            tool = self.runtime.plugin_registry.get(name) if self.runtime.plugin_registry else None
            plan = AgentToolPlan(
                no_tool=False, source="approved", tool_name=name,
                provider=tool.provider if tool else "local_plugin",
                provider_tool_id=tool.provider_tool_id if tool else name,
                server_name=tool.server_name if tool else None,
                arguments=state.get("confirmed_arguments", {}),
                reason=state.get("confirmed_reason", "Confirmed by the user."),
            )
            return self._publish_plan(state, plan)
        if queue:
            plan = self.runtime.dispatcher.page_plan(queue[0])
            if plan is None:
                plan = AgentToolPlan(reason="Fetch is unavailable. Use the saved search snippets.")
                return self._publish_plan(state, plan, search_fetch_targets=[])
            return self._publish_plan(
                state, plan, search_fetch_targets=queue[1:], confirmed_search_target=queue[0],
            )

        if self.runtime.agent_mode:
            emit_status("selecting_tool", state, step=state["tool_rounds"] + 1,
                        limit=state["max_tool_rounds"])
        else:
            emit_status("planning", state)
        plan = await self.runtime._plan_next_step(graph_state_to_execution_state(state))
        return self._publish_plan(state, plan)

    async def execute_tool(self, state: AgentGraphState) -> dict[str, Any]:
        execution_state = graph_state_to_execution_state(state)
        approved = bool(
            state.get("approval_id")
            and state.get("confirmed_tool_name") == execution_state.plan.tool_name
            and state.get("confirmed_arguments") == execution_state.plan.arguments
        )
        await self.runtime.dispatcher.execute(execution_state, confirmed=approved)
        last = execution_state.tool_calls[-1]
        return {
            **execution_state_updates(execution_state),
            "awaiting_approval": bool(last["result"].get("approval_required")),
            # An approval authorizes one exact dispatch, even inside a longer plan.
            "confirmed_tool_name": None,
            "confirmed_arguments": {},
            "confirmed_reason": "",
            "tool_rounds": state.get("tool_rounds", 0) + int(
                self.runtime.agent_mode or not state.get("confirmed_search_target")
            ),
        }

    async def await_confirmation(self, state: AgentGraphState) -> dict[str, Any]:
        execution_state = graph_state_to_execution_state(state)
        # Background tasks report the executor's block and require an interactive chat.
        if state.get("task_id") is None:
            emit_status("saving_confirmation", state)
            await self.runtime.approvals.create(
                execution_state, state["route"], state.get("task_type", "conversation"),
                self.runtime.settings.agent_approval_ttl_seconds,
                context_refs=self.runtime.context_refs,
                signature=self.runtime.dispatcher.pending_signature,
                step_limit=state["max_tool_rounds"],
            )
        emit_runtime_event(done_event(state["conversation_id"], execution_state, state["route"]))
        return execution_state_updates(execution_state)

    async def generate_answer(self, state: AgentGraphState) -> dict[str, Any]:
        route = state["route"]
        execution_state = graph_state_to_execution_state(state)
        tool_availability_answer = None
        if not state.get("confirmed_tool_name") and not execution_state.tool_calls:
            tool_availability_answer = self.runtime._tool_availability_answer(
                execution_state.message
            )
        prepared = (execution_state.final_answer or tool_availability_answer
                    or self.runtime._search_results_fallback_answer(execution_state))
        diagnostic = None
        if not execution_state.tool_calls and execution_state.plan.stop_code in {
            "needs_arguments", "invalid_target", "unavailable",
        }:
            diagnostic = execution_state.plan.reason
        elif not prepared:
            diagnostic = self.runtime._tool_failure_answer(execution_state)
        prepared = diagnostic or prepared
        if prepared:
            # Keep the user's selected routes for future turns, but distinguish
            # this direct reply from text authored by the selected model.
            if self.runtime.turn:
                self.runtime.turn.snapshot["answer_origin"] = "runtime"
                if diagnostic and self.runtime.turn.options.remember:
                    # Prior steps may have sources even if this reply only reports an error.
                    self.runtime.turn.snapshot["capture_skipped"] = "no_result"
                execution_state.workspace = self.runtime.turn.snapshot
            # No retrieved library passages went into this reply.
            execution_state.citations = []
            emit_event("status", {"label": "generating", "model": "runtime"})
            execution_state.final_answer = self.runtime._sanitize_model_answer(prepared, execution_state)
            emit_event("token", {"text": execution_state.final_answer})
        else:
            emit_event("status", {"label": "generating", "model": route.model_name})
            async for token in self.runtime._generate_answer(execution_state, route.model_name):
                emit_event("token", {"text": token})

        updates = execution_state_updates(execution_state)
        if prepared:
            updates["route"] = ModelRoute("本机直接返回", "runtime", "Direct runtime response")
        elif execution_state.answers:
            updates["route"] = ModelRoute(**execution_state.workspace["primary_model"])
        return updates

    async def save_assistant_message(self, state: AgentGraphState) -> dict[str, Any]:
        emit_status("save_assistant_message", state)
        execution_state = graph_state_to_execution_state(state)
        await self.runtime._save_assistant_message(execution_state, state["route"])
        return execution_state_updates(execution_state)

    async def update_memory_summary(self, state: AgentGraphState) -> dict[str, Any]:
        conversation_id = state.get("conversation_id")
        if conversation_id is None:
            raise RuntimeError("Cannot update memory summary without a conversation")
        turn = self.runtime.turn
        # Recompacting the latest conversation now could disclose newer
        # messages to the model used by an older approval.
        if (not state.get("approval_id") and (not turn or turn.summaries)
                and not asks_search_capability(state["message"])):
            await self.runtime._maybe_update_memory_summary(conversation_id)
        execution_state = graph_state_to_execution_state(state)
        emit_runtime_event(done_event(conversation_id, execution_state, state["route"]))
        return {}


def graph_state_to_execution_state(state: AgentGraphState) -> AgentExecutionState:
    return AgentExecutionState(
        workspace=state.get("workspace"),
        agent_run=state.get("agent_run"),
        answers=state.get("answers", []),
        user_id=state.get("user_id"),
        task_id=state.get("task_id"),
        conversation_id=state.get("conversation_id"),
        message=state["message"],
        history=list(state.get("history", [])),
        memory_summaries=list(state.get("memory_summaries", [])),
        citations=list(state.get("citations", [])),
        mcp_resources=list(state.get("mcp_resources", [])),
        mcp_prompts=list(state.get("mcp_prompts", [])),
        plan=state.get("plan", AgentToolPlan()),
        tool_calls=list(state.get("tool_calls", [])),
        observations=list(state.get("observations", [])),
        search_fetch_targets=list(state.get("search_fetch_targets", [])),
        confirmed_search_target=state.get("confirmed_search_target"),
        final_answer=state.get("final_answer", ""),
        context_budget=state.get("context_budget", {}),
        approval_id=state.get("approval_id"),
        trace_id=state["trace_id"],
    )


def execution_state_updates(state: AgentExecutionState) -> dict[str, Any]:
    return {
        "workspace": state.workspace,
        "agent_run": state.agent_run,
        "answers": state.answers,
        "conversation_id": state.conversation_id,
        "history": state.history,
        "memory_summaries": state.memory_summaries,
        "citations": state.citations,
        "mcp_resources": state.mcp_resources,
        "mcp_prompts": state.mcp_prompts,
        "plan": state.plan,
        "tool_calls": state.tool_calls,
        "observations": state.observations,
        "search_fetch_targets": state.search_fetch_targets,
        "confirmed_search_target": state.confirmed_search_target,
        "final_answer": state.final_answer,
        "context_budget": state.context_budget,
        "approval_id": state.approval_id,
        "trace_id": state.trace_id,
    }
