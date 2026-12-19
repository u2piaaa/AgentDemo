"""Optional SQL-only comparison. Run from backend with python -m scripts.check_body_map.

Uses the browser suite's loopback test database guard. Seeds only the temporary
database, bypassing parsing and ingestion so that those costs do not affect
read timings. The synthetic labels, counts and edges have no semantic meaning.
"""

import asyncio
from datetime import datetime, timezone
import os
from statistics import median
import time
from unittest.mock import patch
from uuid import UUID

from alembic import command
from alembic.config import Config
from sqlalchemy import insert, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.models import (
    User,
    MemorySpace,
    LibraryItem,
    SpaceLink,
    KnowledgeDocument,
    BodyIndex,
    BodyTerm,
    BodyLink,
)
from app.services import body_index
from app.services.body_map import body_map
from scripts.check_workspace import BACKEND, scratch_database


OWNER, SPACE = UUID(int=8), UUID(int=9)
SCENARIOS = {
    "overview": {},
    "focus": dict(focus="region:r00"),
    "houses": dict(focus="region:r00", kind="house"),
    "query": dict(query="N03-000"),
    "tag": dict(focus="region:r05", tag="分册"),
    "rare": dict(focus="person:n10-02441"),
    "neighbor": dict(focus="region:r09", kind="person", neighbor="N10-02441"),
    "absent": dict(focus="person:missing"),
}


async def seed(db):
    n = 24_000
    when = datetime.now(timezone.utc)
    user = User(id=OWNER, username="chart", username_normalized="chart", password_hash="synthetic")
    db.add(user)
    await db.flush()
    db.add(
        MemorySpace(
            id=SPACE,
            user_id=OWNER,
            name="图谱试验",
            description="",
            color="plum",
            icon="spark",
            keywords=[],
        )
    )
    await db.flush()
    kinds = [
        "region",
        "house",
        "house",
        "house",
        "house",
        "house",
        "place",
        "event",
        "culture",
        "person",
        "person",
        "person",
        "group",
        "object",
    ]
    started = time.monotonic()
    for batch in range(0, n, 500):
        items, docs, links, idx, terms, hops = [], [], [], [], [], []
        for i in range(batch, batch + 500):
            it, doc = UUID(int=i + 100), UUID(int=i + 100000)
            tags = [
                ["全录", "分册"][i % 2],
                "资料",
                f"卷{i % 5}",
                f"部{i % 20}",
                f"年{i % 25}",
                f"层{i % 15}",
            ]
            items.append(
                dict(
                    id=it,
                    user_id=OWNER,
                    title="图谱试验" + str(i),
                    kind="document",
                    tags=tags,
                    version=1,
                )
            )
            links.append(dict(item_id=it, space_id=SPACE, decision="manual"))
            names = []
            c = 0
            for a, k in enumerate(kinds):
                # Include very common names and a long tail of rare ones.
                label = (
                    f"R{i % 19:02}"
                    if not a
                    else f"N{a:02}-{(i % [17, 161, 2600, 19800][(i + a) % 4]):05}"
                )
                names.append(label)
                ident = f"{k}:{label.lower()}"
                terms.append(
                    dict(
                        document_id=doc,
                        node=ident,
                        label=label,
                        kind=k,
                        mentions=1 + i % 5,
                        start_char=c,
                        end_char=c + len(label),
                    )
                )
                if a:
                    pred = {
                        1: "统治",
                        2: "地域关联",
                        6: "位于",
                        7: "发生于",
                        8: "起源于",
                        10: "抵达",
                    }.get(a)
                    if i % 7 not in [0, 1]:
                        pred = None
                    hops.append(
                        dict(
                            document_id=doc,
                            left_node=ident,
                            right_node="region:" + names[0].lower(),
                            predicate=pred or "同段出现",
                            start_char=0,
                            end_char=c + len(label),
                            inferred=pred is None,
                        )
                    )
                c += len(label) + 1
            body = " ".join(names) + "\n" + ("测试" + str(i) + "\n") * 60
            docs.append(
                dict(
                    id=doc,
                    user_id=OWNER,
                    item_id=it,
                    title="图谱试验" + str(i),
                    source_type="note",
                    status="indexed",
                    version=1,
                    library_text=body,
                    updated_at=when,
                )
            )
            idx.append(
                dict(
                    document_id=doc,
                    algorithm=body_index.ALGORITHM,
                    source_time=when,
                    redacted=False,
                )
            )
        for m, rows in (
            (LibraryItem, items),
            (SpaceLink, links),
            (KnowledgeDocument, docs),
            (BodyIndex, idx),
            (BodyTerm, terms),
            (BodyLink, hops),
        ):
            await db.execute(insert(m), rows)

    await db.commit()
    await db.execute(text("ANALYZE"))
    await db.commit()
    print(
        "Seed",
        n,
        n * len(kinds),
        n * (len(kinds) - 1),
        round(time.monotonic() - started, 1),
        flush=True,
    )


async def measure(db):
    reference = {}
    for mode in ("force_generic_plan", "force_custom_plan", "auto"):
        await db.execute(text(f"SET LOCAL plan_cache_mode = {mode}"))
        for name, params in SCENARIOS.items():
            times = []
            for _ in range(6 if mode == "auto" else 2):
                started = time.perf_counter()
                result = await body_map(db, OWNER, SPACE, **params)
                times.append(round(1000 * (time.perf_counter() - started)))
                if (name == "absent") == bool(result["nodes"]):
                    raise AssertionError(f"{name} unexpected node count")
                if name == "neighbor":
                    if [n["id"] for n in result["nodes"]] != ["region:r09", "person:n10-02441"]:
                        raise AssertionError("Rare neighbor outside the overview did not match")
                    if len(result["edges"]) != 1:
                        raise AssertionError("Missing connection")
                if reference.setdefault(name, result) != result:
                    raise AssertionError(f"{name} projection differs under {mode}")
            if (await db.scalar(text("SHOW plan_cache_mode"))) != mode:
                raise AssertionError(f"{mode} setting leaked")
            print(mode, name, "median ms", median(times), "samples", times, flush=True)


async def main():
    async with scratch_database() as url:
        with patch.dict(os.environ, DATABASE_URL=url):
            get_settings.cache_clear()
            try:
                if make_url(get_settings().database_url) != make_url(url):
                    raise RuntimeError("Migration database mismatch")
                config = Config()
                config.set_main_option("script_location", str(BACKEND / "migrations"))
                await asyncio.to_thread(command.upgrade, config, "head")
                engine = create_async_engine(url)
                try:
                    async with async_sessionmaker(engine, expire_on_commit=False)() as db:
                        await seed(db)
                        await measure(db)
                finally:
                    await engine.dispose()
            finally:
                get_settings.cache_clear()


if __name__ == "__main__":
    asyncio.run(main())
