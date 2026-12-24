"""Offline Ragas 0.4.4 probe for measured RAGBench answers and citations."""

import asyncio
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
from statistics import mean
import httpx

# Disable Ragas telemetry before importing its metrics.
os.environ["RAGAS_DO_NOT_TRACK"] = "true"

from ragas import SingleTurnSample  # noqa: E402
from ragas.embeddings.base import BaseRagasEmbedding
from ragas.llms.base import InstructorBaseRagasLLM
from ragas.metrics._context_precision import IDBasedContextPrecision
from ragas.metrics._context_recall import IDBasedContextRecall
from ragas.metrics.collections import AnswerRelevancy, Faithfulness
from app.services import local_encoder


class LocalEncoder(BaseRagasEmbedding):
    def embed_text(self, text, **kwargs):
        return local_encoder._load(local_encoder.directory()).run([text])[0]

    async def aembed_text(self, text, **kwargs):
        return self.embed_text(text)


class LocalJudge(InstructorBaseRagasLLM):
    def generate(self, prompt, response_model):
        schema = response_model.model_json_schema()
        body = {
            "model": "qwen3-8b",
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "max_tokens": 800,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": response_model.__name__, "schema": schema},
            },
        }
        port = int(os.environ["AGENTDEMO_RAG_PORT"])
        with httpx.Client(trust_env=False, follow_redirects=False, timeout=90) as client:
            reply = client.post(f"http://127.0.0.1:{port}/v1/chat/completions", json=body)
            reply.raise_for_status()
            result = reply.json()["choices"][0]["message"]["content"]
        return response_model.model_validate_json(result)

    async def agenerate(self, prompt, response_model):
        return await asyncio.to_thread(self.generate, prompt, response_model)


async def main():
    folder = Path(os.environ["AGENTDEMO_RAG_RESULTS"])
    evidence = json.loads((folder / "ragbench.json").read_bytes())["rows"]
    precision, recall = IDBasedContextPrecision(), IDBasedContextRecall()
    id_scores = []
    for row in evidence:
        sample = SingleTurnSample(
            retrieved_context_ids=row["evidence"], reference_context_ids=row["gold"]
        )
        id_scores.append(
            (await precision.single_turn_ascore(sample), await recall.single_turn_ascore(sample))
        )
    for name, metric in zip(("precision", "recall"), zip(*id_scores), strict=True):
        valid = [v for v in metric if math.isfinite(v)]
        print(name, len(valid), mean(valid), flush=True)
    answer = {
        r["id"]: r
        for r in map(json.loads, (folder / "ragbench-rag.jsonl").read_bytes().splitlines())
    }
    assert len(answer) == len(evidence)
    llm = LocalJudge()
    faith = Faithfulness(llm=llm)
    rel = AnswerRelevancy(llm=llm, embeddings=LocalEncoder(), strictness=1)
    rows = [r for r in evidence if not answer[r["id"]]["unknown"]]
    print("non-abstentions", len(rows))
    test = sorted(rows, key=lambda row: sha256(row["id"].encode()).hexdigest())
    out = folder / "ragas.jsonl"
    if out.exists():
        raise FileExistsError(out)
    for row in test:
        qa = answer[row["id"]]
        response = re.sub(r"\[\d+\]", "", qa["response"]).strip()
        ctx = [c["content"] for c in row["citations"]]
        f = await faith.ascore(user_input=qa["query"], response=response, retrieved_contexts=ctx)
        a = await rel.ascore(user_input=qa["query"], response=response)
        print(row["id"], f.value, a.value, flush=True)
        with out.open("a", encoding="utf8") as file:
            file.write(
                json.dumps(dict(id=row["id"], faith=float(f.value), relevance=float(a.value)))
                + "\n"
            )
    scores = [json.loads(x) for x in out.read_bytes().splitlines()]
    for k in ("faith", "relevance"):
        valid = [r[k] for r in scores if math.isfinite(r[k])]
        print(k, len(valid), mean(valid))


if __name__ == "__main__":
    asyncio.run(main())
