"""LongMemEval-S shortened candidate pools, one history per question.

Use longmemeval_s_cleaned.json from xiaowu0162/longmemeval-cleaned
at 98d7416c24c778c2fee6e6f3006e7a073259d48f.
"""

from hashlib import sha256
import json
from pathlib import Path


# First five complete records of each target type beginning at byte offsets
# 0, 36M (abstention), 60M, 170M, 207.5M and 272.5M in the pinned file.
IDS = [
    "e47becba",
    "118b2229",
    "51a45a95",
    "58bf7951",
    "1e043500",
    "15745da0_abs",
    "bc8a6e93_abs",
    "19b5f2b3_abs",
    "29f2956b_abs",
    "f4f1d8a4_abs",
    "gpt4_194be4b3",
    "a9f6b44c",
    "d851d5ba",
    "5a7937c8",
    "gpt4_ab202e7f",
    "gpt4_2487a7cb",
    "gpt4_76048e76",
    "gpt4_2312f94c",
    "0bb5a684",
    "08f4fc43",
    "9ea5eabc",
    "07741c44",
    "a1eacc2a",
    "184da446",
    "031748ae",
    "16c90bf4",
    "c8f1aeed",
    "eaca4986",
    "c7cf7dfd",
    "e48988bc",
]
DIGEST = "2754d8a43330699001172ab763c9b7ba6e8ad430497ab1c237f7ac3fa6a2ae19"


def longmemeval(folder: Path) -> dict:
    path = folder / "longmemeval_s_cleaned.json"
    records = {
        r["question_id"]: r for r in json.loads(path.read_bytes()) if r["question_id"] in IDS
    }
    rows = [records[qid] for qid in IDS]
    if sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest() != DIGEST:
        raise ValueError("Unexpected LongMemEval-S rows")
    docs, queries, sessions = {}, [], {}
    for row in rows:
        qid = row["question_id"]
        abstain = qid.endswith("_abs")
        # An _abs record still lists a near-match session. Keep it as a
        # distractor, without crediting it as positive retrieval evidence.
        targets = set(row["answer_session_ids"])
        history = list(
            zip(
                row["haystack_session_ids"],
                row["haystack_dates"],
                row["haystack_sessions"],
                strict=True,
            )
        )
        # Some histories repeat filler IDs. Use each at most once.
        first = {}
        for i, (sid, _, _) in enumerate(history):
            first.setdefault(sid, i)
        if not targets <= first.keys():
            raise ValueError(f"Missing sessions for {qid}")
        other = sorted(
            first.keys() - targets, key=lambda sid: sha256(f"{qid}/{sid}".encode()).digest()
        )
        keep = [first[sid] for sid in targets | set(other[:4])]
        pool, gold = [], []
        for idx in sorted(keep, key=lambda i: (history[i][1], i)):
            sid, date, raw = history[idx]
            key = f"{qid}/{idx}"
            turns = [{"role": t["role"], "content": t["content"]} for t in raw]
            sessions[key] = {"date": date, "turns": turns}
            docs[key] = date + "\n" + "\n".join(t["role"] + ": " + t["content"] for t in turns)
            pool.append(key)
            if not abstain and sid in targets:
                gold.append(key)
        queries.append(
            {
                "id": qid,
                "query": row["question"],
                "question_date": row["question_date"],
                "answer": str(row["answer"]),
                "answerability": "UNANSWERABLE" if abstain else "ANSWERABLE",
                "group": "abstention" if abstain else row["question_type"],
                "gold": gold,
                "pool": pool,
            }
        )
    return {"docs": docs, "queries": queries, "sessions": sessions}
