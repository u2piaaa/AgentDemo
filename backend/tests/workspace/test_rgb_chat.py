"""Optional RGB end-to-end chat test. Real loopback model, fixture authentication."""

import json
import os
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import select

from app.core.config import ChatOptions, get_settings
from app.models import Message
from app.services import local_encoder
from rag2026.cn_answers import clean, judge
from rag2026.datasets import fingerprint
from rag2026.pools import dataset
from test_runtime import CHAT, sse


@pytest.mark.integration
@pytest.mark.skipif(
    not (os.getenv("AGENTDEMO_RAG_BENCH") and os.getenv("AGENTDEMO_RAG_PORT")),
    reason="requires explicit public RGB data and a loopback model",
)
async def test_rgb_chat(ws, monkeypatch):
    settings = get_settings()
    port = int(os.environ["AGENTDEMO_RAG_PORT"])
    monkeypatch.setattr(settings, "llm_base_url", f"http://127.0.0.1:{port}/v1")
    monkeypatch.setattr(settings, "llm_api_key_required", False)
    monkeypatch.setattr(settings, "llm_chat_model", "qwen3-8b")
    monkeypatch.setattr(settings, "llm_options", ChatOptions(temperature=0, max_output_tokens=96))
    assert settings.primary.loopback and not settings.llm_api_key and local_encoder.available()
    docs, tasks = dataset("rgb", Path(os.environ["AGENTDEMO_RAG_BENCH"]))
    rows = []
    for n, task in enumerate(tasks):
        space = await ws.client.post("spaces", json={"name": f"RGB {n}"})
        space_id = space.json()["id"]
        keys = {}
        for i, key in enumerate(sorted(task["pool"], key=fingerprint)):
            item = await ws.client.post(
                "items",
                json={
                    "title": f"{i:06d}",
                    "content": docs[key],
                    "space_ids": [space_id],
                },
            )
            assert item.status_code == 201 and item.json()["local_index"]
            keys[item.json()["document_id"]] = key

        events, done = sse(
            await ws.client.post(
                CHAT + "stream",
                json={
                    "message": task["instruction"] + "\n" + task["query"],
                    "workspace": {
                        "model_ids": ["default"],
                        "tools_enabled": False,
                        "scope": {"mode": "spaces", "space_ids": [space_id]},
                    },
                },
            )
        )
        reply = "".join(data["text"] for kind, data in events if kind == "token")
        assert reply.strip() and not done["tool_calls"]
        assert done["model_route"]["model_name"] == "qwen3-8b"
        async with ws.sessions() as db:
            saved = await db.scalar(
                select(Message).where(
                    Message.conversation_id == UUID(done["conversation_id"]),
                    Message.role == "assistant",
                )
            )
            assert saved.content == reply
        evidence = [keys[c["document_id"]] for c in done["citations"]]
        rows.append(
            {
                "id": task["id"],
                "group": task["group"],
                "score": judge(task, reply),
                "evidence": evidence,
                "response": reply,
                "refusal_prefix": clean(reply).startswith("信息不足"),
            }
        )
        if len(rows) % 10 == 0:
            print("Chat", len(rows), flush=True)
    assert len(rows) == 100
    for group in sorted({r["group"] for r in rows}):
        print(group, sum(r["score"] for r in rows if r["group"] == group))
    if folder := os.getenv("AGENTDEMO_RAG_RESULTS"):
        with (Path(folder) / "rgb-chat.json").open("x", encoding="utf-8") as f:
            json.dump(rows, f)
