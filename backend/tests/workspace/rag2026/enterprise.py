"""Prepare the offline Jira + Confluence retrieval probe from EnterpriseRAG-Bench.

Use the five named assets of https://github.com/onyx-dot-app/EnterpriseRAG-Bench/releases/tag/v1.0.0.
The program validates local files, does not download, and never extracts ZIP paths.
"""

from collections import Counter, defaultdict
from hashlib import file_digest, sha256
import json
from pathlib import Path
from zipfile import ZipFile

FILES = {
    "questions.jsonl": "f9524b9157cd43aae36b99333a124738804306ea6d07f332d49faa6d3d147905",
    "confluence_slice_0001.zip": "a79320d9c11b58c904ddc444f4b5c374ea1d9e6e3075974bcaea294c2a7e2eb5",
    "confluence_slice_0002.zip": "ecb4e395f710f0eef8332b1e27182c00223da847945a010c10078b3e0c693024",
    "jira_slice_0001.zip": "71d6ca9c0482e091382085089750a730ca1cb8336ee1cc06e6f089772f0a9747",
    "jira_slice_0002.zip": "345e37bd3b6f473eba43115014ea6b7df3de6d1dcf72dfc2f39e1b93cfaa1a14",
}


def enterprise(folder: Path) -> dict:
    """Keep every labelled query whose declared sources are inside this pair."""
    for name, digest in FILES.items():
        with (folder / name).open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError(f"Unexpected EnterpriseRAG-Bench asset: {name}")
    sources = {}
    by_id = defaultdict(list)
    for name in FILES:
        if name.endswith(".zip"):
            with ZipFile(folder / name) as archive:
                for item in archive.namelist():
                    if item.endswith(".txt"):
                        if item in sources:
                            raise ValueError(f"Duplicate source path: {item}")
                        sources[item] = name
                        by_id[item.rsplit("/", 1)[-1].split("__")[0]].append(item)

    queries = []
    with (folder / "questions.jsonl").open(encoding="utf-8") as stream:
        for row in map(json.loads, stream):
            if not row["source_types"] or not set(row["source_types"]) <= {"confluence", "jira"}:
                continue
            # qst_0413 lists one ID twice. The two Jira slices each contain
            # a different file with that ID. Preserve both as distinct sources.
            matches = []
            for doc, count in Counter(row["expected_doc_ids"]).items():
                paths = [p for p in by_id[doc] if p.split("/")[0] in row["source_types"]]
                if len(paths) != count:
                    raise ValueError(f"Ambiguous or missing label: {doc}")
                matches.extend(paths)
            queries.append(
                {
                    "id": row["question_id"],
                    "query": row["question"],
                    "gold": sorted(matches),
                    "group": row["question_type"],
                }
            )
    gold = {doc for q in queries for doc in q["gold"]}
    if len(queries) != 130 or not all(q["gold"] for q in queries):
        raise ValueError("Unexpected EnterpriseRAG-Bench labels")
    extra = sorted(sources.keys() - gold, key=lambda doc: sha256(doc.encode()).digest())
    selected = gold | set(extra[: 256 - len(gold)])
    docs = {}
    for name in FILES:
        if name.endswith(".zip"):
            with ZipFile(folder / name) as archive:
                for item in selected:
                    if sources[item] == name:
                        docs[item] = archive.read(item).decode("utf-8")
    if len(docs) != 256 or not all(text.strip() for text in docs.values()):
        raise ValueError("Unexpected document pool")
    return {"docs": dict(sorted(docs.items())), "queries": queries}
