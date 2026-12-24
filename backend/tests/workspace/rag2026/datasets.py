"""Local, version-checked inputs for the 2026 RAG probes. No download on import."""

from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import re


def checked(path: Path, expected: str) -> bytes:
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"Unexpected benchmark file {path.name}")
    return data


def fingerprint(text: str) -> str:
    return sha256(text.encode()).hexdigest()


def strat_pools(root: Path, shared: bool):
    # Only the validation parquet has consistent two-document annotations.
    import pyarrow.parquet as pq
    from io import BytesIO

    data = checked(
        root / "validation-00000-of-00001.parquet",
        "12f076dde579f1deefeb44783927589da807efd538fde73ca1a46e5f029ab1db",
    )
    docs, queries = {}, []
    for row in pq.read_table(BytesIO(data)).to_pylist():
        pool = row["doc_pool"]
        subset = {
            fingerprint(d["text"]): d["text"]
            for d in pool
            if d["source"] != "__pad__" and d["text"] != "__no_content__"
        }
        gold = [fingerprint(pool[i]["text"]) for i in row["gold_doc_indices"]]
        assert len(set(gold)) == 2 and set(gold) <= subset.keys()
        task = {
            "id": row["id"],
            "query": row["query"],
            "gold": gold,
            "group": row["metadata"]["question_type"],
            "answer": row["reference_answer"],
        }
        if shared:
            docs.update(subset)
            queries.append(task)
        else:
            yield subset, [task]
    if shared:
        yield docs, queries


def law_articles(text: str) -> dict[str, str]:
    # A passage can contain physical newlines as well as escaped line breaks.
    parts = re.split(r"(?m)^(\d+)\t", text)
    docs = {}
    for doc_id, body in zip(parts[1::2], parts[2::2], strict=True):
        assert doc_id not in docs
        docs[doc_id] = body.replace("\\n", "\n").strip()
    return docs


def law_pool(root: Path):
    def questions(name, digest):
        rows = checked(root / name, digest).decode().splitlines()
        return {
            k: v.split("<最新问题>", 1)[1].strip()
            for k, v in (line.split("\t", 1) for line in rows)
        }

    current = questions(
        "law_current_question_query.tsv",
        "2a7d4949f0dbdb993bd455519fa826e72b5f2fd49475679c5e3f610d85f18ace",
    )
    prefix = questions(
        "law_prefix_question_query.tsv",
        "7bba4d0fab287c907b18de241a0e88f8b1b0afdd9d4a94edb9a5837cb322a734",
    )
    docs = law_articles(
        checked(
            root / "law_subset.tsv",
            "4f47e3219dbd6aeed76d5aa36ac8de60b1333f956e78b0e53428a92e0449eeee",
        ).decode()
    )
    labels = checked(
        root / "law_dev.tsv",
        "10c22717b509ec2779bd41a658f14987c64a0eb3c2a6a94ad605981f06c46717",
    )
    gold = defaultdict(set)
    for line in labels.decode().splitlines():
        qid, _, did, score = line.split("\t")
        if int(score) > 0:
            gold[qid].add(did)

    assert len(docs) == 17229 and len(gold) == 4733
    tasks = []
    for qid in sorted(gold, key=fingerprint)[:500]:
        task = {
            "id": qid,
            "query": current[qid],
            "gold": sorted(gold[qid]),
            "group": "first" if prefix[qid] == current[qid] else "followup",
            "expanded": prefix[qid],
        }
        assert current[qid] and prefix[qid].endswith(current[qid])
        tasks.append(task)
    keep = {did for t in tasks for did in t["gold"]}
    keep.update(sorted(docs.keys() - keep, key=fingerprint)[: 2500 - len(keep)])
    return {did: docs[did] for did in sorted(keep)}, tasks


def ragbench_pool(root: Path):
    from io import BytesIO
    import pyarrow.parquet as pq

    data = checked(
        root / "delucionqa.parquet",
        "6d20b87a323a5b1435b8b37ceb18ff90a0eb5b99358bf0c80397b222ac902bda",
    )
    docs, tasks = {}, {}
    for row in pq.read_table(BytesIO(data)).to_pylist():
        # Two model responses to each question share a document set. Only
        # use their relevance labels, never their answers or judge scores.
        keys = [fingerprint(s) for s in row["documents"]]
        docs.update(zip(keys, row["documents"], strict=True))
        task = tasks.setdefault(
            row["id"],
            {
                "id": row["id"],
                "query": row["question"],
                "group": "delucionqa",
                "gold": [],
            },
        )
        assert task["query"] == row["question"]
        relevant = {keys[int(k[0])] for k in row["all_relevant_sentence_keys"]}
        task["gold"] = sorted(relevant.union(task["gold"]))
    assert all(t["gold"] for t in tasks.values())
    return docs, list(tasks.values())
