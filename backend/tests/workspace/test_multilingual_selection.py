"""Integration test of the existing authenticated, local handoff endpoint."""

import pytest

from app.services import multilingual
from app.services.model_gateway import ModelGateway


@pytest.mark.integration
async def test_local_model_sees_only_the_selected_version_and_keeps_original_text(ws, monkeypatch):
    client = ws.client
    owner = ws.uid
    original = "Travel in the summer. " * 48 + "The winter service stops at Birch Bluff."
    item = (await client.post("items", json={"title": "Travel", "content": original})).json()["id"]
    await client.post(
        f"items/{item}/versions", json={"content": "This is a replacement.", "expected_version": 1}
    )
    await client.post("items", json={"title": "Other", "content": "Unselected text. " * 60})
    params = {"query": "冬季列车停在哪？", "item_ids": [item], "edition": "first"}
    calls = []

    async def offline(*args, **kwargs):
        pytest.fail("No remote embedding or language model")

    def score(query, texts, deadline):
        assert query == params["query"]
        assert all(t in original or t.replace(" ", "") in original.replace(" ", "") for t in texts)
        calls.append(len(texts))
        return [0.9 if "Birch Bluff" in text else 0.65 for text in texts]

    monkeypatch.setattr(ModelGateway, "embed_texts", offline)
    monkeypatch.setattr(ModelGateway, "stream_reply", offline)
    monkeypatch.setattr(multilingual, "available", lambda: True)
    monkeypatch.setattr(multilingual, "run", score)
    first = (await client.post("passages", json=params)).json()[0]
    assert len(calls) == 1 and first["matching"] == "multilingual"
    assert first["version"] == 1 and not first["opening"] and first["passage"] > 1
    assert first["content"] in original and "Birch Bluff" in first["content"]
    ws.uid = ws.other
    assert (await client.post("passages", json=params)).status_code == 404
    ws.uid = owner
    second = (await client.post("passages", json=dict(params, edition="current"))).json()[0]
    assert second["version"] == 2 and "replacement" in second["content"]
    codes = (await client.post("passages", json=dict(params, query="冬季列车服务 QZ-703"))).json()[
        0
    ]
    assert codes["opening"] and "matching" not in codes and len(calls) == 1


@pytest.mark.integration
async def test_same_document_tail_returns_original_excerpt_and_keeps_new_material(ws, monkeypatch):
    shared = "iver checked the original dispatch form.".ljust(118) + "\n\n"
    first = "Routine checks were completed. " * 22 + "The designated dr" + shared
    last = "The next delivery was cancelled because of snow. " * 4
    original = first + last.strip()
    client = ws.client
    item = (await client.post("items", json={"title": "Dispatch", "content": original})).json()
    calls = []

    def score(query, texts, deadline):
        calls.append(texts)
        return [
            0.96 if text.startswith("iver ") else 0.9 if "cancelled" in text else 0.69
            for text in texts
        ]

    monkeypatch.setattr(multilingual, "available", lambda: True)
    monkeypatch.setattr(multilingual, "run", score)
    params = {"query": "第二次配送为什么取消？", "item_ids": [item["id"]]}
    response = await client.post("passages", json=params)
    assert response.status_code == 200
    [hit] = response.json()
    assert hit["matching"] == "multilingual"
    assert hit["passage"] == 2 and hit["content"] == shared + last.strip()
    assert len(calls) == 1 and calls[0][-1] == last.strip()
