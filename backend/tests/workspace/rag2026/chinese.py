"""Sampling C-MTEB dev retrieval tasks from locally supplied original parquet files."""

from collections import defaultdict
from io import BytesIO
from pathlib import Path

from .datasets import checked, fingerprint


# C-MTEB/{Ecom,Du,T2}Retrieval/data and corresponding -qrels/data, dev.
# Entries identify query, relevance judgements and passage files in that order.
FILES = {
    "ecom": (
        (
            "queries",
            "46d6d2b2f0ad8826",
            "ddf99eba426a21182755979e5c8f3b0afe93808096437779a7ab2d6a316df686",
        ),
        (
            "dev",
            "42566aaf5580f662",
            "189c199c2a3c615f8ec476549039e00f8e49f18905ede786d4003237d71d2933",
        ),
        (
            "corpus",
            "7f0e87850b5c9454",
            "ad50bc86e74f45ac57ad5b2f475e564a6baef4b286d0af803ac673e26ba0e059",
        ),
    ),
    "du": (
        (
            "queries",
            "7c7edb40be6b560c",
            "62ac55e764bffd4ffceb0aa51e7a536a0e5932f23c8606566906db6a9efb4b94",
        ),
        (
            "dev",
            "d3c385852a7c0c9d",
            "c87e7c16f535a98b29ee0ebf6977639c793e3bd149c04634a1810273cfd3c3e5",
        ),
        (
            "corpus",
            "19b9e924cb33e4d5",
            "d4b4eb51b63549ef0851a15fc63c2a61b703dce95e3727b535a08f7ba1d14424",
        ),
    ),
    "t2": (
        (
            "queries",
            "930bf3b805a80dd9",
            "47a5866f1e668700420f44b200f9808c9e799208a46da147dfe380b40fb406ec",
        ),
        (
            "dev",
            "92ed0416056ff7e1",
            "a283ce5c8bd739e7f5524107586eb21e68d7736172524b79eb5bd844c4b78c00",
        ),
        (
            "corpus",
            "8afe7b7a7eca49e3",
            "d4a207a9277eb1cf31f68ab6a7236cbf3e8fbf9493e0e2b577a34660929fcd17",
        ),
    ),
}


def chinese_pool(root: Path, name: str):
    """Keep all labelled positives for the same deterministic 150-query sample."""
    import pyarrow.parquet as pq

    def rows(spec):
        kind, suffix, digest = spec
        data = checked(root / f"{kind}-00000-of-00001-{suffix}.parquet", digest)
        for batch in pq.ParquetFile(BytesIO(data)).iter_batches(batch_size=4096):
            yield from batch.to_pylist()

    query_file, qrels_file, corpus_file = FILES[name]
    questions = {row["id"]: row["text"] for row in rows(query_file)}
    labels = defaultdict(set)
    for row in rows(qrels_file):
        if row["score"] > 0:
            labels[row["qid"]].add(row["pid"])

    tasks = [
        {"id": qid, "query": questions[qid], "gold": sorted(labels[qid]), "group": name}
        for qid in sorted(labels, key=fingerprint)[:150]
    ]
    keep = {pid for task in tasks for pid in task["gold"]}
    docs = {row["id"]: row["text"] for row in rows(corpus_file) if row["text"].strip()}
    assert keep <= docs.keys() and len(keep) <= 1200
    keep.update(sorted(docs.keys() - keep, key=fingerprint)[: 1200 - len(keep)])
    assert len(keep) == 1200 and all(task["query"].strip() for task in tasks)
    return {pid: docs[pid] for pid in sorted(keep)}, tasks
