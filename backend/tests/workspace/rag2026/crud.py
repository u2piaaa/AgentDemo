"""Offline diagnostic on IAAR-Shanghai/CRUD_RAG, revision 1aace383994e1f68efa12cf2a8e2dadfb4102ceb."""

import json
from hashlib import sha256
from pathlib import Path


def digest(text):
    return sha256(text.encode()).hexdigest()


def crud(root: Path) -> dict:
    raw = (root / "data/crud_split/split_merged.json").read_bytes()
    if (
        sha256(raw).hexdigest()
        != "b199fb281ac526c1c8da7364cad7ea22b7f6fe1d4167e511edbdda8ad3bd943a"
    ):
        raise ValueError("Unexpected CRUD-RAG paper split")
    data = json.loads(raw)
    related = {r["ID"]: r for r in data["questanswer_3docs"]}
    docs, queries, used = {}, [], set()
    for group in (
        "continuing_writing",
        "event_summary",
        "hallu_modified",
        "questanswer_1doc",
        "questanswer_2docs",
        "questanswer_3docs",
    ):
        taken = 0
        for row in sorted(data[group], key=lambda r: digest(group + r["ID"])):
            key = row["ID"]
            if key in used:
                continue
            if group in ("continuing_writing", "event_summary"):
                # Same event, independently supplied news passages. The continuation
                # and its original article never enter this event's index.
                if key not in related or related[key]["event"] != row["event"]:
                    continue
                articles = [related[key]["news1"], related[key]["news2"]]
                if group == "continuing_writing":
                    raw_query, answer = row["beginning"], row["continuing"]
                    prompt = "请根据材料续写下列新闻，篇幅与开头相近，不重复开头，只输出续写段落。"
                else:
                    articles.insert(0, row["text"])
                    raw_query, answer = row["event"], row["summary"]
                    prompt = "请综合多篇报道，为下列新闻事件写一段摘要。"
            elif group == "hallu_modified":
                articles = [row["newsRemainder"]]
                raw_query = (
                    row["newsBeginning"] + "\n待纠正的续写\n" + row["hallucinatedContinuation"]
                )
                answer = row["hallucinatedMod"]
                prompt = "结合检索材料，纠正新闻续写中的不实内容。只输出修改后的续写。"
            else:
                articles = [row[k] for k in ("news1", "news2", "news3") if k in row]
                raw_query, answer = row["questions"], row["answers"]
                prompt = "请依据检索材料准确简洁地回答问题。"
            query, answer = raw_query.strip(), answer.strip()
            articles = [text.strip() for text in articles]
            if not query or not answer or answer in query or len(set(articles)) != len(articles):
                continue
            if any(not text or digest(text) in docs or answer in text for text in articles):
                continue
            if group == "continuing_writing" and any(query in text for text in articles):
                continue
            docs.update((digest(text), text) for text in articles)
            queries.append(
                {
                    "id": group + "/" + key,
                    "query": query,
                    "instruction": prompt,
                    "group": group,
                    "answer": answer,
                    "gold": [digest(text) for text in articles],
                }
            )
            used.add(key)
            taken += 1
            if taken == 15:
                break
        if taken != 15:
            raise ValueError("Unexpected CRUD-RAG coverage")
    # Extra original news unrelated by event ID. Never index reference answers.
    for row in sorted(data["event_summary"], key=lambda r: digest(r["ID"])):
        text = row["text"].strip()
        if row["ID"] not in used and text and not any(t["answer"] in text for t in queries):
            docs[digest(text)] = text
        if len(docs) == 300:
            break
    if len(docs) != 300 or any(t["answer"] in text for t in queries for text in docs.values()):
        raise ValueError("Unexpected duplicate reference or pool size")
    return {"docs": dict(sorted(docs.items())), "queries": queries}
