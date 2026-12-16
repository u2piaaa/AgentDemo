"""Native tool decisions for all chat transports. Never parse assistant prose as a call."""

from dataclasses import dataclass
import json
import math
from typing import Any

from app.core.config import Settings
from app.services.chat_protocols import ChatRequest, ModelResponseError, chat_request


@dataclass(frozen=True)
class StructuredToolPlan:
    no_tool: bool
    tool_name: str | None = None
    arguments: dict[str, Any] | None = None
    reason: str = ""


@dataclass(frozen=True)
class Function:
    name: str
    description: str
    parameters: dict[str, Any]


class InvalidToolDecision(ModelResponseError):
    def __init__(self):
        super().__init__("Invalid or ambiguous model tool decision")


def decision_request(
    settings: Settings, model: str, messages: list[dict[str, str]], tools: list[Function]
) -> ChatRequest:
    request = chat_request(settings, model, messages)
    headers = {**request.headers, "Accept": "application/json"}
    body = {**request.body, "stream": False}
    for key in ("max_tokens", "max_completion_tokens", "max_output_tokens"):
        if key in body:
            body[key] = min(1536, body[key])
    protocol = settings.llm_options.protocol
    if protocol == "messages":
        body["tools"] = [
            {"name": t.name, "description": t.description, "input_schema": t.parameters}
            for t in tools
        ]
        body["tool_choice"] = {"type": "auto", "disable_parallel_tool_use": True}
    else:
        body["tool_choice"] = "auto"
        body["parallel_tool_calls"] = False
        functions = [
            {"name": t.name, "description": t.description, "parameters": t.parameters}
            for t in tools
        ]
        if protocol == "responses":
            # Responses otherwise normalizes optional fields to required fields.
            body["tools"] = [{"type": "function", "strict": False, **fn} for fn in functions]
        else:
            body["tools"] = [{"type": "function", "function": fn} for fn in functions]
    return ChatRequest(request.url, headers, body)


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidToolDecision()
        result[key] = value
    return result


def _check(value: Any, depth: int = 0) -> None:
    if depth > 12:
        raise InvalidToolDecision()
    if isinstance(value, str):
        if "\x00" in value or not value.isprintable() and any(
            c not in "\r\n\t" and not c.isprintable() for c in value
        ):
            raise InvalidToolDecision()
    elif isinstance(value, float) and not math.isfinite(value):
        raise InvalidToolDecision()
    elif isinstance(value, (dict, list)):
        if len(value) > 128:
            raise InvalidToolDecision()
        if isinstance(value, dict):
            for key in value:
                _check(key, depth + 1)
        for entry in value.values() if isinstance(value, dict) else value:
            _check(entry, depth + 1)


def parse_arguments(raw: Any) -> dict:
    try:
        if isinstance(raw, str):
            if len(raw) > 8192:
                raise InvalidToolDecision()
            raw = json.loads(raw, object_pairs_hook=_object)
        if not isinstance(raw, dict) or len(json.dumps(raw, ensure_ascii=False)) > 8192:
            raise InvalidToolDecision()
        _check(raw)
    except (ValueError, RecursionError, TypeError):
        raise InvalidToolDecision() from None
    return raw


def _objects(items) -> list[dict]:
    if not isinstance(items, list) or any(not isinstance(i, dict) for i in items):
        raise InvalidToolDecision()
    return items


def read_decision(protocol: str, result: dict, offered: set[str]) -> StructuredToolPlan:
    """Accept only one complete, advertised call. Text and private reasoning are discarded."""
    if result.get("error") is not None:
        raise InvalidToolDecision()
    if protocol == "chat-completions":
        choices = _objects(result.get("choices"))
        if len(choices) != 1:
            raise InvalidToolDecision()
        choice = choices[0]
        message = choice.get("message")
        if not isinstance(message, dict) or message.get("function_call"):
            raise InvalidToolDecision()
        calls = _objects(message.get("tool_calls") or [])
        if not calls and choice.get("finish_reason") == "stop":
            return StructuredToolPlan(no_tool=True)
        if (len(calls) != 1 or calls[0].get("type") != "function"
                or choice.get("finish_reason") != "tool_calls"):
            raise InvalidToolDecision()
        fn = calls[0].get("function")
        if not isinstance(fn, dict):
            raise InvalidToolDecision()
        name, raw = fn.get("name"), fn.get("arguments")
    elif protocol == "responses":
        if result.get("status") != "completed" or result.get("incomplete_details"):
            raise InvalidToolDecision()
        output = _objects(result.get("output"))
        if any(block.get("type") not in {"function_call", "message", "reasoning"} for block in output):
            raise InvalidToolDecision()
        calls = [block for block in output if block.get("type") == "function_call"]
        if not calls and any(block.get("type") == "message" for block in output):
            return StructuredToolPlan(no_tool=True)
        if len(calls) != 1 or calls[0].get("status", "completed") != "completed":
            raise InvalidToolDecision()
        name, raw = calls[0].get("name"), calls[0].get("arguments")
    elif protocol == "messages":
        blocks = _objects(result.get("content"))
        calls = [block for block in blocks if block.get("type") == "tool_use"]
        if not calls and result.get("stop_reason") == "end_turn":
            return StructuredToolPlan(no_tool=True)
        if len(calls) != 1 or result.get("stop_reason") != "tool_use":
            raise InvalidToolDecision()
        name, raw = calls[0].get("name"), calls[0].get("input")
    else:
        raise InvalidToolDecision()
    if not isinstance(name, str) or name not in offered:
        raise InvalidToolDecision()
    if not isinstance(raw, dict if protocol == "messages" else str):
        raise InvalidToolDecision()
    return StructuredToolPlan(no_tool=False, tool_name=name, arguments=parse_arguments(raw))
