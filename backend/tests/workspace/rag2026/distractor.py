"""Local distractor evaluation. Inputs are hashed independently of zip metadata."""

from hashlib import sha256
import json
from pathlib import Path

# https://datasets-server.huggingface.co/rows?dataset=hotpotqa%2Fhotpot_qa&config=distractor&split=validation&offset=0&length=100
# Snapshot hotpotqa/hotpot_qa@1908d6afbbead072334abe2965f91bd2709910ab
HOTPOT_ROWS = "dae4c7d9455eba570d59187b29139052ccbc3e87097095a13bad1020e05b1bbd"


def _add(data, row, group, passages):
    pool, gold = [], []
    for i, (title, content, supporting) in enumerate(passages):
        key = f"{row['id']}/{i}"
        data["docs"][key] = f"{title}\n\n{content}"
        pool.append(key)
        if supporting:
            gold.append(key)
    data["queries"].append(
        {
            "id": row["id"],
            "query": row["question"],
            "group": group,
            "answer": row["answer"],
            "pool": pool,
            "gold": gold,
        }
    )


def hotpot(folder: Path) -> dict:
    records = json.loads((folder / "hotpot.json").read_bytes())["rows"]
    rows = [record["row"] for record in records if not record["truncated_cells"]]
    if sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest() != HOTPOT_ROWS:
        raise ValueError("Unexpected HotpotQA rows")
    output = {"docs": {}, "queries": []}
    for row in rows:
        ctx = row["context"]
        if len(ctx["title"]) != 10:  # One two-passage item has no distractors.
            continue
        targets = set(row["supporting_facts"]["title"])
        if len(targets) != 2 or not targets <= set(ctx["title"]):
            raise ValueError("Missing HotpotQA support")
        _add(
            output,
            row,
            row["type"],
            [
                (title, "".join(sentences), title in targets)
                for title, sentences in zip(ctx["title"], ctx["sentences"], strict=True)
            ],
        )
    return output


# Each 750,000-byte range comes from dgslibisey/MuSiQue
# c8f4f8c9465fb69d31a8eae894c3fd509c4ca321, musique_ans_v1.0_dev.jsonl.
MUSIQUE = {
    0: "fe8a8d3640223555785adf7c1fc874cb298a48581b497fefc0e97865a5329e3d",
    18000000: "49e96523f5ff94e7b73e06dc99c0958d0c806900d6655614c2118718eb00acae",
    24000000: "001855006f4c78f53961fb1de0a2b4f3dcb40c2f427daa697beba43e8a56992f",
}


def musique(folder: Path) -> dict:
    output = {"docs": {}, "queries": []}
    for hops, (start, digest) in enumerate(MUSIQUE.items(), 2):
        path = folder / "musique_ans_v1.0_dev.jsonl"
        part = folder / f"{path.name}.{start}"
        with (part if part.exists() else path).open("rb") as stream:
            if not part.exists():
                stream.seek(start)
            sample = stream.read(750000)
        if sha256(sample).hexdigest() != digest:
            raise ValueError(f"Unexpected MuSiQue range starting at {start}")
        # Exclude fragments touching either byte boundary.
        rows = [
            row
            for row in map(json.loads, sample.splitlines()[1:-1])
            if row["answerable"]
            and len(row["paragraphs"]) == 20
            and len(row["question_decomposition"]) == hops
            and sum(p["is_supporting"] for p in row["paragraphs"]) == hops
        ]
        if len(rows) < 30:
            raise ValueError("Insufficient MuSiQue examples")
        for row in sorted(rows, key=lambda q: sha256(q["id"].encode()).digest())[:30]:
            _add(
                output,
                row,
                f"{hops}hop",
                [(p["title"], p["paragraph_text"], p["is_supporting"]) for p in row["paragraphs"]],
            )
    return output
