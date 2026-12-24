"""Replay automatic facts alone, then facts plus explicitly saved exchanges."""

import asyncio
import json
import os
from pathlib import Path

from .longmem import longmemeval
from .answers import generate, normalize, runtime


async def main():
    root = Path(os.environ["AGENTDEMO_RAG_BENCH"])
    results = Path(os.environ["AGENTDEMO_RAG_RESULTS"])
    data = longmemeval(root / "multihop/source")
    evidence = {r["id"]: r for r in json.loads((results / "memory.json").read_bytes())}
    agent = runtime(int(os.environ["AGENTDEMO_RAG_PORT"]), "qwen3-8b")
    with (results / "memory-rag.jsonl").open("x", encoding="utf8") as out:
        for task in data["queries"]:
            row = evidence[task["id"]]
            prompt = (
                f"Today is {task['question_date']}. {task['query']}\n"
                "Answer briefly using only the supplied conversation evidence. "
                "Return only UNKNOWN if the information is missing."
            )
            result = {"id": task["id"], "group": task["group"]}
            for mode, evidence_list in (
                ("auto", row["facts"]),
                ("archive", row["facts"] + row["citations"]),
            ):
                reply = await generate(agent, prompt, evidence_list)
                result[mode] = reply
                result[mode + "_unknown"] = normalize(reply) == "unknown"
            out.write(json.dumps(result, ensure_ascii=False) + "\n")
            out.flush()
            print(task["id"], result["auto_unknown"], result["archive_unknown"], flush=True)


if __name__ == "__main__":
    asyncio.run(main())
