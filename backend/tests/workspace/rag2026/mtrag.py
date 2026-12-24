"""MTRAG-UN (SemEval 2026 Task 8), pooled passage retrieval diagnostic.

IBM/mt-rag-benchmark (Apache-2.0 repository), mtragun-human/ at REV.
Use generation_tasks/reference.jsonl plus retrieval_tasks/qrels/{cloud,govt,fiqa,clapnq}.tsv.
Keep only the five basenames in the input directory. Does not call external services.
"""

from collections import defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path


REV = "e0970de1b1207c2a9506adf238e6e1a22037e38a"
DIGESTS = {
    "reference.jsonl": "68053f709c928570718fd2c88455eccf974746f5bfa2206d7fd39b969acb21d4",
    "cloud.tsv": "4c9e5903b0c1a702ade78f3f3bb826712614d31095f40c91121a214de6d248bf",
    "govt.tsv": "59903b16cbd28bd62910b1cde7dc325320a989f02f50c150c7a4ef3e96bdc691",
    "fiqa.tsv": "8a224221b72f4b93b5c068be5f7cfff668d50ecf6ec4971ef22f2f183ef54c21",
    "clapnq.tsv": "880a583ceaaea10f55eafa02f1a3964a12d48ec06fe396861277dedd2c5c892c",
}


def prepare(root: Path) -> dict:
    def lines(name: str):
        data = (root / name).read_bytes()
        if sha256(data).hexdigest() != DIGESTS[name]:
            raise ValueError(f"Unexpected MTRAG-UN file {name} (revision {REV})")
        return data.decode("utf-8").split("\n")

    gold = defaultdict(list)
    for name in DIGESTS:
        if name.endswith(".tsv"):
            for row in csv.DictReader(lines(name), delimiter="\t"):
                if int(row["score"]) > 0:
                    gold[row["query-id"]].append(row["corpus-id"])

    docs = {}
    queries = []
    for line in lines("reference.jsonl"):
        if not line.strip():
            continue
        task = json.loads(line)
        # All reference passages share one pool, including distractors from
        # underspecified tasks. Never add target replies or dialogue to the index.
        for passage in task["contexts"]:
            pid = passage["document_id"]
            text = passage["text"]
            if not text.strip() or docs.setdefault(pid, text) != text:
                raise ValueError(f"Missing or conflicting passage: {pid}")

        qid = task["task_id"]
        (label,) = task["answerability"]
        if label == "UNDERSPECIFIED":
            continue
        ids = gold.get(qid, [])
        if (label == "UNANSWERABLE") != (not ids) or set(ids) != {
            passage["document_id"] for passage in task["contexts"]
        }:
            raise ValueError(f"Unmatched answerability/qrels: {qid}")

        turns = [m["text"] for m in task["input"] if m["speaker"] == "user"]
        queries.append(
            {
                "id": qid,
                "query": turns[-1],
                "prev": turns[-2] if len(turns) > 1 else "",
                "gold": ids,
                "group": task["Collection"],
                "answerability": label,
                "turn_type": task["Multi-Turn"][0],
            }
        )
    if {q["id"] for q in queries if q["gold"]} != set(gold):
        raise ValueError("Missing MTRAG-UN queries")
    # Distinct passage IDs can carry identical text in IBM Cloud. Score
    # each distinct piece of evidence once and keep its smallest ID.
    canonical = {}
    for pid in sorted(docs):
        canonical.setdefault(docs[pid], pid)
    for query in queries:
        query["gold"] = sorted({canonical[docs[pid]] for pid in query["gold"]})
    return {"docs": {pid: docs[pid] for pid in canonical.values()}, "queries": queries}
