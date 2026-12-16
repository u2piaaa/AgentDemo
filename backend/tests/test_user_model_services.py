"""Use only synthetic services and credentials. No outbound connections."""

import json
import os
from pathlib import Path

import httpx
import pytest

from app.core.config import ModelService, Settings
from app.services.model_gateway import ModelGateway
from app.services.retrieval_reranker import RetrievalReranker
from app.services.workspace_turn import model_catalog, targets

EXAMPLE = Path(__file__).resolve().parents[1] / ".env.example"


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch):
    for name in tuple(os.environ):
        if name.lower() in Settings.model_fields:
            monkeypatch.delenv(name)


@pytest.mark.parametrize("source", [None, EXAMPLE])
async def test_public_install_has_no_external_model_targets(source):
    def reject(request):
        pytest.fail("Unconfigured service made a request")

    settings = Settings(_env_file=source)
    catalog = model_catalog(settings)
    assert list(targets(settings)) == [catalog["default_id"]] == ["local"]
    assert not catalog["embedding_host"] and not catalog["rerank_host"]
    assert not catalog["incomplete_services"]
    for service in (settings.primary, settings.secondary, settings.embedding, settings.reranker):
        assert not any((service.url, service.model, service.key, service.enabled))
    async with httpx.AsyncClient(transport=httpx.MockTransport(reject)) as client:
        gateway = ModelGateway(settings, client)
        with pytest.raises(RuntimeError):
            await anext(gateway.stream_reply("requested", "question", []))
        with pytest.raises(RuntimeError):
            await gateway.embed_texts(["private text"])
        assert await RetrievalReranker(settings, client).rank("question", ["one", "two"]) is None


def test_legacy_roles_are_compatible_but_never_supply_partial_overrides():
    old = Settings(
        _env_file=None, llm_base_url="https://api.deepseek.com/", deepseek_api_key="old-primary",
        llm_chat_model="main", openai_api_key="old-shared", openai_chat_model="option",
        openai_base_url="https://old.example/v1", openai_embedding_model="vectors",
    )
    assert old.primary.enabled and old.llm_provider == "deepseek"
    assert old.secondary.enabled and old.embedding.enabled
    assert list(targets(old)) == ["default", "openai", "local"]
    changed = old.model_copy(update={"llm_base_url": "https://api.deepseek.com.evil.example"})
    assert not changed.primary.enabled and not changed.primary.key
    assert not old.model_copy(update={"llm_base_url": ""}).primary.enabled
    for role, prefix in (("secondary", "secondary_llm"), ("embedding", "embedding")):
        other = "embedding" if role == "secondary" else "secondary"
        for new in (
            {prefix + "_base_url": ""},
            {prefix + "_api_key": "new-only"},
            {prefix + "_base_url": "https://new.example/v1"},
            {prefix + "_base_url": "https://new.example/v1",
             prefix + ("_chat_model" if role == "secondary" else "_model"): "new"},
        ):
            edited = old.model_copy(update=new)
            assert getattr(edited, other) == getattr(old, other)
            assert not getattr(edited, role).enabled
            assert getattr(edited, role).key != "old-shared"


def test_only_fully_configured_services_are_offered_and_old_keys_do_not_enable_defaults():
    settings = Settings(
        _env_file=None, llm_api_key="primary", openai_api_key="legacy",
        deepseek_api_key="other", llm_extra_models=["another"],
        rag_rerank_mode="api", rag_rerank_url="https://list.example/rank",
        embedding_model="vector", embedding_api_key="dedicated",
        secondary_llm_api_key="second", secondary_llm_chat_model="other",
    )
    assert list(targets(settings)) == ["local"]
    assert not model_catalog(settings)["rerank_host"]
    assert not model_catalog(settings)["embedding_host"]
    assert model_catalog(settings)["incomplete_services"] == ["secondary", "embedding", "rerank"]
    second = settings.model_copy(update={"secondary_llm_base_url": "https://test.example/v1"})
    assert model_catalog(second)["default_id"] == "openai"


@pytest.mark.parametrize("url", [
    "http://untrusted.example/v1", "https://test.example?key=a", "https://test.example/#fragment",
    "https://user:pass@test.example", "https://a:100000", "https://[", "https://test.example:0",
    "http://127.0.0.1.evil.example", "https://some\\path", " file:///a",
])
def test_unsuitable_endpoints_are_inactive(url):
    assert not ModelService(url, "chat", "value").enabled


async def test_per_role_requests_use_only_the_intended_credentials_and_route():
    settings = Settings(
        _env_file=None, llm_base_url="https://chat.example/secret-path",
        llm_api_key="first-token", llm_chat_model="chat", llm_extra_models=["reason"],
        secondary_llm_base_url="https://chat.example/second", secondary_llm_api_key="second-token",
        secondary_llm_chat_model="chat", embedding_base_url="https://vectors.example/v1",
        embedding_model="encode", embedding_api_key="third-token", embedding_dimensions=2,
        rag_rerank_mode="api", rag_rerank_model="sort", rag_rerank_api_key="fourth-token",
        rag_rerank_url="https://sort.example/v2/rerank", local_llm_models=["my-local"],
        openai_api_key="legacy-token", deepseek_api_key="unused-token",
    )
    catalog = model_catalog(settings)
    assert [m["name"] for m in catalog["models"]] == [
        "chat", "reason", "chat", "my-local", "本地摘录",
    ]
    assert catalog["embedding_host"] == "vectors.example"
    assert catalog["rerank_host"] == "sort.example"
    assert "secret-path" not in json.dumps(catalog)
    assert "-token" not in json.dumps(catalog) + repr(settings) + repr(targets(settings))
    assert "-token" not in settings.model_dump_json()
    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append((str(request.url), request.headers.get("authorization"), body["model"]))
        if request.url.host == "vectors.example":
            return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.1, 0.2]}]})
        if request.url.host == "sort.example":
            return httpx.Response(200, json={"results": [
                {"index": 1, "relevance_score": 0.9}, {"index": 0, "relevance_score": 0.1},
            ]})
        return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: [DONE]\n\n')

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        for key, target in targets(settings).items():
            if key != "local":
                gateway = ModelGateway(target.settings, client)
                assert [t async for t in gateway.stream_reply(target.name, "question", [])] == ["ok"]
        assert await ModelGateway(settings, client).embed_texts(["source"]) == [[0.1, 0.2]]
        assert await RetrievalReranker(settings, client).rank("q", ["a", "b"]) == [(1, 0.9), (0, 0.1)]
    assert calls == [
        ("https://chat.example/secret-path/chat/completions", "Bearer first-token", "chat"),
        ("https://chat.example/secret-path/chat/completions", "Bearer first-token", "reason"),
        ("https://chat.example/second/chat/completions", "Bearer second-token", "chat"),
        ("http://127.0.0.1:8080/v1/chat/completions", None, "my-local"),
        ("https://vectors.example/v1/embeddings", "Bearer third-token", "encode"),
        ("https://sort.example/v2/rerank", "Bearer fourth-token", "sort"),
    ]


def test_explicit_loopback_services_work_without_keys_and_ignore_legacy_secrets():
    settings = Settings(
        _env_file=EXAMPLE, secondary_llm_base_url="http://localhost:8912/v1",
        secondary_llm_chat_model="second", embedding_base_url="http://[::1]:8910/v1",
        embedding_model="vector", rag_rerank_url="http://127.0.0.1:8911/rerank",
        rag_rerank_mode="api", rag_rerank_model="sort", openai_api_key="unused",
    )
    assert targets(settings)["openai"].settings.primary.enabled
    for service in (settings.secondary, settings.embedding, settings.reranker):
        assert service.enabled and service.loopback and not service.key
