"""Replay measured evidence through the app's local chat gateway."""

import asyncio
from collections import Counter
import json
import os
from pathlib import Path
import re
import string
import sys
from app.agent.runtime import AgentRuntime
from app.core.config import Settings, ChatOptions
from app.schemas import AgentExecutionState
from app.services.model_gateway import ModelGateway
from app.services.chat_protocols import ModelResponseError
from .datasets import fingerprint
from .pools import dataset


def normalize(answer):
    s = re.sub(r"\[\d+(?:\s*,\s*\d+)*\]", "", answer.lower())
    s = s.translate(str.maketrans("", "", string.punctuation))
    return " ".join(re.sub(r"\b(the|an|a)\b", "", s).split())


def runtime(port, model, limit=96):
    settings = Settings(
        _env_file=None,
        llm_chat_model=model,
        llm_base_url=f"http://127.0.0.1:{port}/v1",
        llm_api_key_required=False,
        llm_api_key="",
        openai_api_key="",
        deepseek_api_key="",
        llm_options=ChatOptions(temperature=0, max_output_tokens=limit),
    )
    if not settings.primary.loopback or settings.llm_api_key:
        raise ValueError("Only keyless loopback generation is supported")
    agent = AgentRuntime(None, None, model_gateway=ModelGateway(settings))
    agent.settings = settings
    return agent


async def generate(agent, prompt, citations, history=None):
    state = AgentExecutionState(message=prompt, citations=citations, history=history or [])
    async for _ in agent._generate_answer(state, agent.settings.llm_chat_model):
        pass
    return state.final_answer.strip()


async def answer(root, agent, name, mode):
    if name not in {"ragbench", "mtrag", "strat_shared", "hotpotqa", "musique", "multihoprag"}:
        raise ValueError("Unsupported generation dataset")
    folder = Path(os.environ["AGENTDEMO_RAG_RESULTS"])
    docs, tasks = dataset(name, root)
    rows = {r["id"]: r for r in json.loads((folder / f"{name}.json").read_bytes())["rows"]}
    if name == "mtrag":
        # Same number of answerable controls as explicitly unanswerable cases.
        pos = sorted(
            [t for t in tasks if t["answerability"] == "ANSWERABLE"],
            key=lambda t: fingerprint(t["id"]),
        )
        tasks = [t for t in tasks if not t["gold"]] + pos[:97]
    out = folder / f"{name}-{mode}.jsonl"
    if mode not in {"rag", "none", "gold"}:
        raise ValueError("Use rag, none or gold")
    with out.open("x", encoding="utf8") as f:
        for i, t in enumerate(tasks):
            row = rows[t["id"]]
            assert row["gold"] == t["gold"]
            c = row["citations"]
            ids = row["evidence"]
            if mode == "gold":
                ids = sorted(t["gold"], key=fingerprint)
                c = [{"title": f"{j:06d}", "content": docs[k]} for j, k in enumerate(ids)]
            if mode == "none":
                c, ids = [], []
            question = t["query"]
            history = [{"role": "user", "content": t["prev"]}] if t.get("prev") else []
            prompt = (
                question
                + "\nReturn only the shortest answer (a name, number, phrase, yes or no) followed by supporting source numbers like [1][2]. If evidence is insufficient, return only UNKNOWN."
            )
            if name in ("ragbench", "mtrag"):
                prompt = (
                    question
                    + "\nAnswer in one concise sentence with source numbers like [1]. If evidence is insufficient, return only UNKNOWN."
                )
            error = None
            try:
                reply = await generate(agent, prompt, c, history)
            except ModelResponseError as exc:
                if (os.getenv("AGENTDEMO_RAG_RECORD_LIMIT") != "1"
                        or "reached its token limit" not in str(exc)):
                    raise
                # A truncated reply is a failed turn, never a successful abstention.
                reply, error = "", "output_limit"
            cites = {int(x) for x in re.findall(r"\[(\d+)\]", reply)}
            expected = t.get("answer", "")
            result = {
                "id": t["id"],
                "group": t["group"],
                "response": reply,
                **({"error": error} if error else {}),
                "query": question,
                "positive": bool(t["gold"]),
                "unknown": normalize(reply) == "unknown",
                "cited_all": bool(cites)
                and all(1 <= x <= len(ids) for x in cites)
                and {ids[x - 1] for x in cites if 1 <= x <= len(ids)} == set(t["gold"]),
                "em": bool(expected) and normalize(str(expected)) == normalize(reply),
                "all": bool(t["gold"]) and set(t["gold"]) <= set(ids),
            }
            f.write(json.dumps(result, ensure_ascii=False) + "\n")
            f.flush()
            if (i + 1) % 20 == 0:
                print(name, mode, i + 1, flush=True)
    results = [json.loads(r) for r in out.read_bytes().splitlines()]
    assert len(results) == len(tasks)
    if failed := sum("error" in r for r in results):
        print(name, mode, "incomplete answers", failed)
    print(name, mode, Counter((r["positive"], r["all"], r["em"], r["unknown"]) for r in results))


async def main():
    agent = runtime(
        int(os.environ["AGENTDEMO_RAG_PORT"]), os.getenv("AGENTDEMO_RAG_MODEL", "qwen3-8b")
    )
    for option in sys.argv[1:]:
        await answer(Path(os.environ["AGENTDEMO_RAG_BENCH"]), agent, *option.split(":"))


if __name__ == "__main__":
    asyncio.run(main())
