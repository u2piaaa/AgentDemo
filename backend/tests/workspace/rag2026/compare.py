"""Paired comparison of complete, locally retained benchmark directories.

The output contains counts, not source text, prompts, excerpts or generated replies.
Pass only trusted local test output paths. No network or database access.
"""

import argparse
import json
from math import isfinite
from pathlib import Path
from statistics import mean


TASKS = (
    "ecom", "t2", "du", "zh", "enterprise", "mtrag", "strat_local", "strat_shared",
    "hotpotqa", "musique", "multihoprag", "crud", "rgb", "ragbench",
)
GENERATED = ("strat_shared", "hotpotqa", "musique", "multihoprag", "mtrag", "ragbench")


def keyed(rows):
    index = {r["id"]: r for r in rows}
    if not rows or len(rows) != len(index):
        raise ValueError("Empty input or duplicate sample IDs")
    return index


def pair(before, after, fields=("group",)):
    left, right = keyed(before), keyed(after)
    if left.keys() != right.keys():
        raise ValueError("Different question sets")
    pairs = [(r, right[k]) for k, r in left.items()]
    if any(a[f] != b[f] for a, b in pairs for f in fields):
        raise ValueError("Different questions, labels or groups")
    return pairs


def counts(rows, check):
    values = [(int(check(a)), int(check(b))) for a, b in rows]
    return {
        "before": sum(a for a, _ in values),
        "after": sum(b for _, b in values),
        "gained": sum(a < b for a, b in values),
        "lost": sum(a > b for a, b in values),
    }


def context_scores(rows):
    # Match the ID-based Ragas measures: repeated chunks from one document
    # only count once, and precision and recall are macro-averaged by question.
    pairs = [(set(r["evidence"]), set(r["gold"])) for r in rows]
    return {
        "precision": mean(len(e & g) / len(e) if e else 0.0 for e, g in pairs),
        "recall": mean(len(e & g) / len(g) for e, g in pairs),
    }


def read(path, name):
    file = path / name
    if file.suffix == ".jsonl":
        return [json.loads(s) for s in file.read_bytes().splitlines()]
    return json.loads(file.read_bytes())


def compare(before: Path, after: Path):
    def load(name):
        return read(before, name), read(after, name)

    result = {}
    for name in TASKS:
        a, b = load(name + ".json")
        if a["documents"] != b["documents"] or a["chunks"] != b["chunks"]:
            raise ValueError(f"Different pool sizes for {name}")
        pairs = pair(a["rows"], b["rows"], ("group", "gold"))
        pos = [(x, y) for x, y in pairs if x["gold"]]
        result[name] = {
            "total": len(pairs),
            "positive": len(pos),
            "hit3": counts(pos, lambda r: bool(set(r["evidence"][:3]) & set(r["gold"]))),
            "all4": counts(pos, lambda r: set(r["gold"]) <= set(r["evidence"][:4])),
            "median_ms": [a["median_ms"], b["median_ms"]],
            "p95_ms": [a["p95_ms"], b["p95_ms"]],
        }
    for mode in ("none", "gold"):
        controls = load(f"strat_shared-{mode}.jsonl")
        for rows, check in zip(load("strat_shared-rag.jsonl"), controls, strict=True):
            pair(rows, check, ("group", "query", "positive"))
        result["strat_shared"][mode + "_exact"] = counts(pair(*controls), lambda r: r["em"])
    for n in GENERATED:
        pairs = pair(*load(n + "-rag.jsonl"), ("group", "query", "positive"))
        if n == "mtrag":
            if len(pairs) != 194 or sum(bool(x["positive"]) for x, _ in pairs) != 97:
                raise ValueError("Expected the balanced MTRAG subset")
        else:
            pair(read(before, n + ".json")["rows"], [a for a, _ in pairs])
        pos = [(x, y) for x, y in pairs if x["positive"]]
        neg = [(x, y) for x, y in pairs if not x["positive"]]
        if n not in ("mtrag", "ragbench"):
            result[n]["exact"] = counts(pos, lambda r: r["em"])
            result[n]["cited_exact"] = counts(pos, lambda r: r["em"] and r["cited_all"])
        result[n]["answerable"] = len(pos)
        result[n]["abstain_on_positive"] = counts(pos, lambda r: r["unknown"])
        if neg:
            result[n]["unanswerable"] = len(neg)
            result[n]["abstain_on_negative"] = counts(neg, lambda r: r["unknown"])
    for n in ("rgb-chat.json", "rgb-rag.jsonl", "crud-rag.jsonl"):
        pairs = pair(*load(n))
        pool = n.split("-")[0] + ".json"
        pair(read(before, pool)["rows"], [a for a, _ in pairs])
        data = {}
        for group in sorted({x["group"] for x, _ in pairs}):
            rows = [(x, y) for x, y in pairs if x["group"] == group]
            if n.startswith("rgb"):
                data[group] = counts(rows, lambda r: r["score"])
                if group != "counterfactual":
                    data[group]["warning_phrase"] = counts(
                        rows, lambda r: "事实性错误" in r["response"]
                    )
            else:
                data[group] = [mean(r["score"] for r in side) for side in zip(*rows, strict=True)]
        result[n] = data
    memory = pair(*load("memory.json"), ("group", "gold", "users", "pairs"))
    pos = [(x, y) for x, y in memory if x["gold"]]
    result["memory"] = {
        "positive": len(pos),
        "capture_receipts": [sum(r["captured"] for r in side) for side in zip(*memory, strict=True)],
        "auto_session": counts(pos, lambda r: bool(set(r["gold"]) & set(r["auto"]))),
        "saved_sessions": counts(pos, lambda r: set(r["gold"]) <= set(r["saved"])),
    }
    for records, responses in zip(load("memory.json"), load("memory-rag.jsonl"), strict=True):
        pair(records, responses)
    contexts = [context_scores(data["rows"]) for data in load("ragbench.json")]
    result["context"] = {k: [v[k] for v in contexts] for k in ("precision", "recall")}
    judges = load("ragas.jsonl")
    for folder, judge in zip((before, after), judges, strict=True):
        expected = {r["id"] for r in read(folder, "ragbench-rag.jsonl") if not r["unknown"]}
        if keyed(judge).keys() != expected:
            raise ValueError("Incomplete Ragas evaluation")
    common = keyed(judges[0]).keys() & keyed(judges[1]).keys()
    result["ragas"] = {"judged": list(map(len, judges)), "paired": len(common)}
    for metric in ("faith", "relevance"):
        if not common or any(not isfinite(r[metric]) for rows in judges for r in rows):
            raise ValueError("Non-finite or unpaired Ragas scores")
        for paired in (False, True):
            result["ragas"][metric + ("_paired" if paired else "")] = [
                mean(r[metric] for r in rows if not paired or r["id"] in common)
                for rows in judges
            ]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.before, args.after), ensure_ascii=False, indent=2))
