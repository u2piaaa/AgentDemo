"""A single execution graph. Request-owned services arrive in LangGraph context.

Only the immutable topology is shared. In particular no user identity, credentials,
tool catalog, DB session or approval can be captured by a compiled node.
"""

from collections.abc import Awaitable, Callable
from functools import lru_cache
from typing import Any, Literal

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from app.agent.nodes import AgentGraphNodes
from app.agent.state import AgentGraphState


NodeMethod = Callable[[AgentGraphNodes, AgentGraphState], Awaitable[dict[str, Any]]]


def _bind(method: NodeMethod):
    async def run(state: AgentGraphState, runtime: Runtime[AgentGraphNodes]):
        return await method(runtime.context, state)

    return run


@lru_cache(maxsize=1)
def build_agent_graph():
    graph = StateGraph(AgentGraphState, context_schema=AgentGraphNodes)
    for method in (
        AgentGraphNodes.ensure_conversation,
        AgentGraphNodes.load_context,
        AgentGraphNodes.save_user_message,
        AgentGraphNodes.preflight_confirmable_tool,
        AgentGraphNodes.retrieve_context,
        AgentGraphNodes.plan,
        AgentGraphNodes.execute_tool,
        AgentGraphNodes.await_confirmation,
        AgentGraphNodes.generate_answer,
        AgentGraphNodes.save_assistant_message,
        AgentGraphNodes.update_memory_summary,
    ):
        graph.add_node(method.__name__, _bind(method))

    graph.add_conditional_edges(START, _entry)
    graph.add_edge("ensure_conversation", "load_context")
    graph.add_conditional_edges("load_context", _after_history)
    graph.add_edge("save_user_message", "preflight_confirmable_tool")
    graph.add_conditional_edges("preflight_confirmable_tool", _after_preflight)
    graph.add_edge("retrieve_context", "plan")
    graph.add_conditional_edges("plan", _after_plan)
    graph.add_conditional_edges("execute_tool", _after_tool)
    graph.add_edge("await_confirmation", END)
    graph.add_edge("generate_answer", "save_assistant_message")
    graph.add_edge("save_assistant_message", "update_memory_summary")
    graph.add_edge("update_memory_summary", END)
    return graph.compile()


def _entry(state: AgentGraphState) -> Literal["ensure_conversation", "load_context"]:
    return "load_context" if state.get("approval_id") else "ensure_conversation"


def _after_history(state: AgentGraphState) -> Literal["plan", "save_user_message"]:
    # Restored turns have a frozen evidence set. Never capture newer messages or documents.
    return "plan" if state.get("approval_id") else "save_user_message"


def _after_preflight(state: AgentGraphState) -> Literal["execute_tool", "retrieve_context"]:
    plan = state.get("plan")
    if plan and not plan.no_tool and plan.requires_confirmation:
        return "execute_tool"
    return "retrieve_context"


def _after_plan(state: AgentGraphState) -> Literal["generate_answer", "execute_tool"]:
    plan = state.get("plan")
    return "execute_tool" if plan and not plan.no_tool else "generate_answer"


def _after_tool(state: AgentGraphState) -> Literal["plan", "await_confirmation"]:
    return "await_confirmation" if state.get("awaiting_approval") else "plan"
