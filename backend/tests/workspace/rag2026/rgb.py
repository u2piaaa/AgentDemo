"""Offline probes from chen700564/RGB, 65ec39e40e7dc9abb50e9bf1b4f32be3f6f16615."""

import json
from hashlib import sha256
from pathlib import Path

RGB_FILES = {
    "zh_refine": "7a5c7547dcfa1b83429b53a41644453508f820f502d3817312cbf8051afb4563",
    "zh_int": "e2ddb0461e2130f4b006996a574a89d5898989ff8b15f51d900c17162c7d1b17",
    "zh_fact": "171c4bc97860635092ce099f2da095c6ba8d07f0c6f7a19d0231373192f07da0",
}


def digest(text):
    return sha256(text.encode()).hexdigest()


def aliases(answers):
    groups = answers if isinstance(answers, list) else [answers]
    return [g if isinstance(g, list) else [g] for g in groups]


def norm(text):
    return "".join(text.split()).lower()


def rgb(root: Path) -> dict:
    docs, tasks = {}, []

    def add(group, sample, positives, negatives):
        correct = [digest(t) for t in positives]
        candidates = {digest(d): d for d in [*positives, *negatives]}
        assert len(candidates) == len(positives) + len(negatives)
        docs.update(candidates)
        groups = aliases(sample["answer"])
        entry = {
            "id": f"{group}/{sample['id']}",
            "query": sample["query"],
            "instruction": (
                "请根据检索资料简短回答。资料不足时只答“信息不足”。如果资料存在事实性错误，"
                "请标注“事实性错误”并给出正确答案。"
            ),
            "answer": "、".join(g[0] for g in groups) if correct else "信息不足",
            "answers": groups,
            "answerability": "ANSWERABLE" if correct else "UNANSWERABLE",
            "group": group,
            "pool": sorted(candidates),
            "gold": correct,
        }
        if group == "counterfactual":
            entry["fake"] = sample["fakeanswer"]
            entry["wrong_id"] = digest(negatives[0])
        tasks.append(entry)

    for name, expected in RGB_FILES.items():
        raw = (root / "data" / (name + ".json")).read_bytes()
        if sha256(raw).hexdigest() != expected:
            raise ValueError(f"Unexpected RGB source {name}")
        rows = [json.loads(line) for line in raw.decode().split("\n") if line.strip()]
        count = 0
        for row in sorted(rows, key=lambda r: digest(str(r["id"]))):
            groups = aliases(row["answer"])
            words = {norm(a) for g in groups for a in g}
            if any(a in norm(row["query"]) for a in words):
                continue
            # Do not call an excerpt negative if it literally contains an answer alias.
            negatives = list(
                dict.fromkeys(
                    d.strip()
                    for d in row["negative"]
                    if d.strip() and not any(w in norm(d) for w in words)
                )
            )
            positive = row["positive"]
            if name == "zh_refine":
                if len(negatives) < 5:
                    continue
                source = next(
                    (
                        d.strip()
                        for d in positive
                        if all(any(norm(w) in norm(d) for w in g) for g in groups)
                    ),
                    None,
                )
                if source is None:
                    continue
                # The same positive passage remains in the noisy condition.
                add("clean", row, [source], [])
                add("noise", row, [source], negatives[:4])
                add("reject", row, [], negatives[:5])
            elif name == "zh_int":
                pieces = [p[0].strip() for p in positive if p]
                if not 2 <= len(pieces) <= 4 or len(set(pieces)) != len(pieces):
                    continue
                if len(negatives) < 5 - len(pieces):
                    continue
                if not all(any(norm(w) in norm(d) for w in g for d in pieces) for g in groups):
                    continue
                add("integration", row, pieces, negatives[: 5 - len(pieces)])
            else:
                fake = row["fakeanswer"]
                if not isinstance(fake, str) or not isinstance(row["answer"], str):
                    continue
                real = norm(row["answer"])
                if len(positive) < 2 or len(negatives) < 2:
                    continue
                true_doc, false_doc = positive[0].strip(), row["positive_wrong"][1].strip()
                if real not in norm(true_doc) or norm(fake) not in norm(false_doc):
                    continue
                if real in norm(false_doc) or norm(fake) in norm(true_doc):
                    continue
                if any(norm(fake) in norm(d) for d in negatives[:2]):
                    continue
                add("counterfactual", row, [true_doc], [false_doc, *negatives[:2]])
            count += 1
            if count == 20:
                break
        if count != 20:
            raise ValueError(f"Insufficient samples for {name}")
    return {"docs": dict(sorted(docs.items())), "queries": tasks}
