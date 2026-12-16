"""Opt-in passage retrieval probe, NOT the official extractive QA task.

Supply the published CMRC 2018 development JSON and TEST_DATABASE_URL locally.
No dataset, model, external provider credentials or benchmark state are fetched.
"""

from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median, quantiles
from time import perf_counter

import pytest

from app.schemas import KnowledgeDocumentCreate
from app.services import local_encoder, memory_recall
from app.services.rag import RagService
from app.workspace_schemas import MemoryScope

pytestmark = pytest.mark.integration
DATA = os.getenv("AGENTDEMO_CMRC_FILE")
# https://github.com/ymcui/cmrc2018/blob/c0eb1b6ba219847457e6af3180da722bbeb656af/data/cmrc2018_dev.json
SHA256 = "5cfe4414c28a8ecbb51670f78c0dc7d1049f286c2d5769b52f1f94bcc0752cf1"


class ObservedSearch(RagService):
    """Read the ranking from the same invocation, including its SQL tie breaks."""

    async def _search_by_keywords(self, *args, **kwargs):
        self.lexical = await super()._search_by_keywords(*args, **kwargs)
        return self.lexical

    async def _search_by_local_vector(self, *args, **kwargs):
        self.dense = await super()._search_by_local_vector(*args, **kwargs)
        return self.dense


@pytest.mark.skipif(not DATA, reason="opt-in CMRC 2018 retrieval benchmark")
async def test_public_chinese_passage_retrieval(ws):
    data = Path(DATA).read_bytes()
    assert sha256(data).hexdigest() == SHA256
    contexts = json.loads(data)
    assert len(contexts) == 848 and local_encoder.available()
    scope = MemoryScope(mode="universal")
    ranks = {name: [] for name in ("lexical", "dense", "combined", "supported")}
    timings = []
    start = perf_counter()
    async with ws.sessions() as db:
        rag = ObservedSearch(db, ws.owner, scope=scope, offline=True)
        for i, context in enumerate(contexts):
            # Numeric placeholders keep the original article titles and
            # dataset's question/answer annotations out of the index.
            doc = await rag.index_text(
                KnowledgeDocumentCreate(title=f"{i:04d}", content=context["context_text"]),
                commit=False,
            )
            assert doc.metadata_["local_chunks"] == doc.metadata_["chunk_count"]
            if (i + 1) % 200 == 0:
                print("Indexed", i + 1, flush=True)
        await db.flush()
        print("Index seconds", round(perf_counter() - start, 2), flush=True)

        for i, context in enumerate(contexts):
            for item in context["qas"]:
                query = item["query_text"]
                then = perf_counter()
                hits = await rag.search(query, limit=4)
                supported = await memory_recall.supporting_documents(
                    db, ws.owner, scope, query, hits, []
                )
                timings.append(1000 * (perf_counter() - then))
                for key, results in zip(
                    ranks, (rag.lexical, rag.dense, hits, supported), strict=True
                ):
                    rank = next(
                        (j for j, h in enumerate(results[:3], 1) if h.title == f"{i:04d}"), 0
                    )
                    ranks[key].append(rank)
            if (i + 1) % 100 == 0 or i + 1 == len(contexts):
                print(
                    "Queries",
                    len(timings),
                    "R@1 / R@3",
                    {k: (r.count(1), sum(bool(x) for x in r)) for k, r in ranks.items()},
                    flush=True,
                )
        # Nothing in this run needs to survive the test.
        await db.rollback()

    assert len(timings) == 3219
    print(
        "Search ms (median,p95)", round(median(timings), 1), round(quantiles(timings, n=100)[94], 1)
    )
    for key, measured in ranks.items():
        print(key, "MRR@3", round(sum(1 / x for x in measured if x) / len(timings), 4))
    # Compare per-question ranks across independent, randomly keyed imports.
    print("Rank fingerprint", sha256(json.dumps(ranks, sort_keys=True).encode()).hexdigest())
    assert ranks["supported"].count(1) > ranks["lexical"].count(1)
