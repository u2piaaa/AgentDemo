import json

import httpx
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.services.model_gateway import ModelGateway, ModelResponseError
from app.services.retrieval_reranker import RetrievalReranker
from app.services.workspace_turn import endpoint_signature, model_catalog, route_groups, targets


def config(**extra):
    return Settings(_env_file=None, **{
        "llm_base_url": "https://first.example/v1",
        "llm_chat_model": "first", "llm_api_key": "secret-1",
        "llm_options": {"protocol": "responses", "auth": "api-key", "max_output_tokens": 201},
        "secondary_llm_base_url": "https://second.example/custom/",
        "secondary_llm_chat_model": "second", "secondary_llm_api_key": "secret-2",
        "secondary_llm_extra_models": ["alt"],
        "secondary_llm_options": {"protocol": "messages", "endpoint_mode": "full"},
        "local_llm_models": ["local"],
        "chat_services": [{
            "id": "remote", "models": ["a", "b"], "api_key": "secret-3",
            "base_url": "https://third.example/v1",
            "options": {"temperature": None, "token_parameter": "omit"},
        }], **extra,
    })


def sse(*events):
    return "".join("data: " + json.dumps(x) + "\n\n" for x in events)


def response_text():
    return sse(
        {"type": "response.created"},
        {"type": "response.reasoning_text.delta", "delta": "hidden"},
        {"type": "response.output_text.delta", "delta": "A"},
        {"type": "response.output_text.done", "text": "A"},
        {"type": "response.completed", "response": {"status": "completed"}},
    )


def message_text():
    return sse(
        {"type": "ping"},
        {"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "hidden"}},
        {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "B"}},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}},
        {"type": "message_stop"},
    )


async def test_configurable_services_do_not_share_keys_settings_or_auto_routes():
    cfg = config()
    catalog = model_catalog(cfg)
    routes = targets(cfg)
    assert "secret-" not in repr(cfg) + cfg.model_dump_json() + json.dumps(catalog) + repr(routes)
    assert "/custom" not in json.dumps(catalog)
    assert [r["name"] for r in catalog["models"]] == ["first", "second", "alt", "a", "b", "local", "本地摘录"]
    assert [[routes[k].name for k in g] for g in route_groups(routes)] == [["second", "alt"], ["a", "b"]]
    seen = []

    def handler(req):
        body = json.loads(req.content)
        seen.append(body["model"])
        assert "secret-" not in str(body)
        assert body["stream"] and req.headers["accept"] == "text/event-stream"
        keys = {k: v for k, v in req.headers.items() if k in {"api-key", "x-api-key", "authorization"}}
        if req.url.host == "first.example":
            assert req.url.path == "/v1/responses"
            assert keys == {"api-key": "secret-1"}
            assert body["instructions"] and body["input"][-1]["role"] == "user"
            assert body["store"] is False and body["max_output_tokens"] == 201
            assert "temperature" not in body
            return httpx.Response(200, text=response_text())
        if req.url.host == "second.example":
            assert req.url.path == "/custom/"
            assert keys == {"x-api-key": "secret-2"}
            assert req.headers["anthropic-version"] == "2026-10-21"
            assert body["system"] and all(m["role"] != "system" for m in body["messages"])
            assert body["max_tokens"] == 4096 and "temperature" not in body
            return httpx.Response(200, text=message_text())
        if req.url.host == "127.0.0.1":
            assert not keys and body["temperature"] == 0.3
        else:
            assert req.url.host == "third.example" and req.url.path == "/v1/chat/completions"
            assert keys == {"authorization": "Bearer secret-3"}
            assert "temperature" not in body and "max_tokens" not in body
        return httpx.Response(200, text=sse({"choices": [{"delta": {"content": "C"}, "finish_reason": "stop"}]}))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        replies = []
        for route in routes.values():
            if route.key != "local":
                gateway = ModelGateway(route.settings, client)
                replies.extend([s async for s in gateway.stream_reply(route.name, "question", [])])
    assert replies == ["A", "B", "B", "C", "C", "C"]
    assert seen == ["first", "second", "alt", "a", "b", "local"]


@pytest.mark.parametrize("protocol,event", [
    ("responses", {"type": "response.failed", "response": {"error": "private-body"}}),
    ("responses", {"type": "response.incomplete"}),
    ("responses", {"type": "response.completed", "response": {"status": "failed"}}),
    ("responses", {"type": "response.output_text.delta", "delta": 3}),
    ("messages", {"type": "message_stop"}),
    ("messages", {"type": "message_delta", "delta": {"stop_reason": "tool_use"}}),
    ("messages", {"type": "message_delta", "delta": {"stop_reason": "max_tokens"}}),
    ("messages", {"type": "error", "error": {"message": "private-body"}}),
])
async def test_malformed_or_incomplete_streams_never_succeed(protocol, event):
    cfg = config(llm_options={"protocol": protocol})
    def handler(request):
        return httpx.Response(200, text=sse(event) + "data: [DONE]\n\n")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ModelResponseError) as exc:
            await anext(ModelGateway(cfg, client).stream_reply("one", "test", []))
        assert "private-body" not in str(exc.value)


async def test_custom_embedding_and_cohere_contracts_use_exact_urls_and_credentials():
    cfg = config(
        embedding_base_url="https://service.example/vectors/", embedding_endpoint_mode="full",
        embedding_api_key="vector-key", embedding_auth="x-api-key", embedding_model="mini",
        embedding_dimensions=2, embedding_send_dimensions=True,
        rag_rerank_mode="api", rag_rerank_url="https://service.example/rank",
        rag_rerank_model="sort", rag_rerank_auth="api-key", rag_rerank_api_key="sort-key",
        rag_rerank_protocol="cohere",
    )
    def handler(request):
        body = json.loads(request.content)
        assert "authorization" not in request.headers
        if request.url.path == "/vectors/":
            assert request.headers["x-api-key"] == "vector-key"
            assert body == {"model": "mini", "dimensions": 2, "input": ["a"]}
            return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1, 0]}]})
        assert request.url.path == "/rank" and request.headers["api-key"] == "sort-key"
        assert "return_documents" not in body
        return httpx.Response(200, json={"results": [
            {"index": 0, "relevance_score": 0.2}, {"index": 1, "relevance_score": 0.6},
        ]})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        assert await ModelGateway(cfg, client).embed_texts(["a"]) == [[1, 0]]
        assert await RetrievalReranker(cfg, client).rank("q", ["a", "b"]) == [(1, 0.6), (0, 0.2)]
    with pytest.raises(ValidationError):
        config(llm_options={"auth": "Host"})
    assert not cfg.model_copy(update={"embedding_dimensions": 3072}).embedding.enabled
    assert "embedding" in model_catalog(cfg.model_copy(update={"embedding_dimensions": 3072}))["incomplete_services"]
    assert endpoint_signature(targets(config())["default"]) != endpoint_signature(
        targets(config(llm_options={"protocol": "messages"}))["default"]
    )


@pytest.mark.parametrize("embedding", [True, False])
async def test_explicit_redirect_policy_even_for_supplied_clients(embedding):
    cfg = config(
        embedding_base_url="https://first.example/v1", embedding_api_key="secret-4",
        embedding_model="mini", embedding_auth="x-api-key",
    )
    count = 0
    def handler(request):
        nonlocal count
        count += 1
        return httpx.Response(307, headers={"Location": "https://elsewhere.example/api"})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=True) as client:
        with pytest.raises(httpx.HTTPStatusError):
            gateway = ModelGateway(cfg, client)
            if embedding:
                await gateway.embed_texts(["test"])
            else:
                await anext(gateway.stream_reply("one", "test", []))
    assert count == 1
