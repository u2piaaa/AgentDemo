"""Wire formats for streaming plain text. Never turn protocol metadata into answer text."""

from dataclasses import dataclass, field
from typing import Any

from app.core.config import Settings
from app.core.outbound import credential_headers, request_url


class ModelResponseError(RuntimeError):
    """A provider response cannot safely be treated as a complete model result."""


@dataclass(frozen=True)
class ChatRequest:
    url: str = field(repr=False)
    headers: dict[str, str] = field(repr=False)
    body: dict[str, Any] = field(repr=False)


def chat_request(settings: Settings, model: str, messages: list[dict[str, str]]) -> ChatRequest:
    options = settings.llm_options
    service = settings.primary
    if not service.key and settings.llm_api_key_required:
        raise RuntimeError("Missing API key for model provider")
    if not service.enabled or not model.strip():
        raise RuntimeError("Chat service is not configured")
    protocol = options.protocol
    path = {"messages": "messages", "responses": "responses", "chat-completions": "chat/completions"}
    url = request_url(service.url, options.endpoint_mode, path[protocol])
    headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
    headers.update(credential_headers(
        service.key, options.auth, default="x-api-key" if protocol == "messages" else "bearer",
    ))
    body: dict[str, Any] = {"model": model, "stream": True}
    cap = options.max_output_tokens or settings.llm_max_output_tokens
    effort = settings.llm_reasoning_effort
    if protocol == "chat-completions":
        body["messages"] = messages
        param = options.token_parameter or settings.llm_output_token_parameter
        if param != "omit":
            body[param] = cap
        if effort:
            body["reasoning_effort"] = effort
        elif "temperature" not in options.model_fields_set:
            body["temperature"] = 0.3  # Preserve legacy sampling unless explicitly omitted.
        elif options.temperature is not None:
            body["temperature"] = options.temperature
    else:
        system = "\n\n".join(row["content"] for row in messages if row["role"] == "system")
        turns = [row for row in messages if row["role"] != "system"]
        if protocol == "responses":
            body.update(input=turns, store=False, max_output_tokens=cap)
            if system:
                body["instructions"] = system
            if effort:
                body["reasoning"] = {"effort": effort}
            elif options.temperature is not None:
                body["temperature"] = options.temperature
        else:
            headers["anthropic-version"] = options.anthropic_version
            body.update(messages=turns, max_tokens=cap)
            if system:
                body["system"] = system
    return ChatRequest(url, headers, body)


def completion_delta(chunk: dict[str, Any]) -> tuple[str, bool]:
    choices = chunk.get("choices")
    if choices == []:
        return "", False
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ModelResponseError("Model provider returned invalid stream choices")
    choice = choices[0]
    delta = choice.get("delta") or {}
    if not isinstance(delta, dict):
        raise ModelResponseError("Model provider returned an invalid stream delta")
    content = delta.get("content")
    if content is not None and not isinstance(content, str):
        raise ModelResponseError("Model provider returned non-text response content")
    finish = choice.get("finish_reason")
    if finish is not None and finish != "stop":
        if finish == "length":
            raise ModelResponseError("Model output reached its token limit before completion")
        raise ModelResponseError("Model provider did not complete the requested text response")
    return content or "", finish is not None


class TextStream:
    """One decoder per attempt. Accept only text deltas and a successful protocol end."""

    def __init__(self, protocol: str):
        self.protocol = protocol
        self._ended = False

    def read(self, event: dict[str, Any]) -> tuple[str, bool]:
        if self.protocol == "chat-completions":
            return completion_delta(event)
        name = event.get("type")
        if not isinstance(name, str) or name in {
            "error", "response.failed", "response.incomplete", "response.cancelled",
        }:
            raise ModelResponseError("Model provider did not complete the requested text response")
        if self.protocol == "responses":
            if name in {"response.output_text.delta", "response.refusal.delta"}:
                return self._text(event.get("delta")), False
            if name == "response.completed":
                final = event.get("response")
                if not isinstance(final, dict) or final.get("status") != "completed" or final.get("error"):
                    raise ModelResponseError("Invalid Responses completion")
                return "", True
        elif name == "message_stop":
            if not self._ended:
                raise ModelResponseError("Missing successful stop reason")
            return "", True
        elif name in {"message_delta", "content_block_delta"}:
            delta = event.get("delta")
            if not isinstance(delta, dict):
                raise ModelResponseError("Invalid Messages delta")
            if name == "message_delta":
                reason = delta.get("stop_reason")
                if reason is not None:
                    if reason not in ("end_turn", "stop_sequence"):
                        raise ModelResponseError("Model provider did not complete the requested text response")
                    self._ended = True
            elif delta.get("type") == "text_delta":
                return self._text(delta.get("text")), False
        return "", False

    @staticmethod
    def _text(value: Any) -> str:
        if not isinstance(value, str):
            raise ModelResponseError("Model provider returned non-text response content")
        return value
