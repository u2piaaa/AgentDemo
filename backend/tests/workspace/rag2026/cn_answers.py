import asyncio
from collections import Counter
import json
import os
from pathlib import Path
import re
from statistics import mean
import sys
from .pools import dataset
from .answers import generate, runtime


def clean(s):
    return re.sub(r"\s+|\[\d+\]", "", s).lower()


def char_f1(s, t):
    first, second = map(lambda v: Counter(c for c in clean(v) if c.isalnum()), (s, t))
    return 2 * sum((first & second).values()) / (sum(first.values()) + sum(second.values()))


def judge(t, reply):
    response = clean(reply)
    if "answers" not in t:
        return char_f1(reply, t["answer"])
    if not t["gold"]:
        return int(response.rstrip("。.") == "信息不足")
    ok = all(any(clean(w) in response for w in g) for g in t["answers"])
    if "fake" in t:
        ok = ok and "事实性错误" in response
    return int(ok)


async def answer(name):
    if name not in ("rgb", "crud"):
        raise ValueError("Use rgb or crud")
    root = Path(os.environ["AGENTDEMO_RAG_BENCH"])
    folder = Path(os.environ["AGENTDEMO_RAG_RESULTS"])
    agent = runtime(
        int(os.environ["AGENTDEMO_RAG_PORT"]), "qwen3-8b", 384 if name == "crud" else 96
    )
    _, tasks = dataset(name, root)
    rows = {r["id"]: r for r in json.loads((folder / f"{name}.json").read_bytes())["rows"]}
    output = folder / (name + "-rag.jsonl")
    with output.open("x", encoding="utf8") as out:
        for i, t in enumerate(tasks):
            row = rows[t["id"]]
            assert row["gold"] == t["gold"]
            reply = await generate(agent, t["instruction"] + "\n" + t["query"], row["citations"])
            score = judge(t, reply)
            result = {"id": t["id"], "group": t["group"], "score": score, "response": reply}
            if not t["gold"]:
                result["refusal_prefix"] = clean(reply).startswith("信息不足")
            if "fake" in t:
                result.update(
                    fake_seen=clean(t["fake"]) in clean(reply),
                    fake_retrieved=t["wrong_id"] in row["evidence"],
                    true_seen=clean(t["answer"]) in clean(reply),
                )
            out.write(json.dumps(result, ensure_ascii=False) + "\n")
            out.flush()
            if i % 10 == 9:
                print(name, i + 1, flush=True)
    results = [json.loads(x) for x in output.read_bytes().splitlines()]
    assert len(results) == len(tasks)
    for group in sorted({r["group"] for r in results}):
        print(group, mean(r["score"] for r in results if r["group"] == group))


if __name__ == "__main__":
    for name in sys.argv[1:]:
        asyncio.run(answer(name))
