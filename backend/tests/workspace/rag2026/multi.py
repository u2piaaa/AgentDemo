"""MultiHop-RAG. Use yixuantt/MultiHopRAG@71ac0d0bd1f951d2d6b70311f7d2ae404e1ffa82."""

from hashlib import sha256
import json
from pathlib import Path


def multihoprag(folder: Path) -> dict:
    qa = (folder / "MultiHopRAG.json").read_bytes()
    corpus = (folder / "corpus.json").read_bytes()
    if sha256(qa).hexdigest() != "03cfb4926461f868684903aadc8024447bdda5bb3f6804741424cce338515bff":
        raise ValueError("Unexpected MultiHop-RAG questions")
    if (
        sha256(corpus).hexdigest()
        != "20b61b5ab84de84a927420c5d265b7ec8d859ae49980699958a787ade9e4d28f"
    ):
        raise ValueError("Unexpected MultiHop-RAG corpus")
    articles = json.loads(corpus)
    index = {d["url"]: str(i) for i, d in enumerate(articles)}
    questions = json.loads(qa)
    queries = []
    for group in ("inference_query", "comparison_query", "temporal_query", "null_query"):
        options = [(i, q) for i, q in enumerate(questions) if q["question_type"] == group]
        options.sort(key=lambda item: sha256(item[1]["query"].encode()).digest())
        for i, row in options[: 10 if group == "null_query" else 30]:
            queries.append(
                {
                    "id": str(i),
                    "query": row["query"],
                    "answer": row["answer"],
                    "group": group,
                    "gold": sorted({index[e["url"]] for e in row["evidence_list"]}),
                }
            )
    gold = {d for q in queries for d in q["gold"]}
    extra = [url for url, i in index.items() if i not in gold]
    extra.sort(key=lambda url: sha256(url.encode()).digest())
    selected = gold | {index[url] for url in extra[: 160 - len(gold)]}
    docs = {}
    for i, row in enumerate(articles):
        if str(i) in selected:
            docs[str(i)] = "\n".join(
                str(row[key])
                for key in ("title", "source", "author", "published_at", "body")
                if row[key]
            )
    if len(docs) != 160 or len(queries) != 100:
        raise ValueError("Unexpected MultiHop-RAG pool")
    return {"docs": docs, "queries": queries}
