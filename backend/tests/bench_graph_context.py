"""Opt-in scale check. Run pytest tests/bench_graph_context.py -s in an empty test DB.

The normal integration fixture rolls back all inserted rows. Database statistics
and free pages may remain. Never run the benchmark on a working profile.
"""

import asyncio
import os
from statistics import median
from time import perf_counter

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from test_graph_recall_db import A, B, Q, add, session as session, space, user
from test_graph_references import A as REF, B as TARGET, Q as ASK, TITLE, direct

from app.services import body_index, graph_context
from app.workspace_schemas import MemoryScope

pytestmark = pytest.mark.integration


async def execute(db, sql, **params):
    return await db.execute(text(sql), params)


async def seed(db, owner, room):
    await execute(
        db,
        """
      create temporary table fill on commit drop as
      select n,gen_random_uuid() as item_id,gen_random_uuid() as doc_id,
             '合成资料 ' || n as name, repeat('资料内容。', 100) as body
      from generate_series(1,19996) n
    """,
    )
    await execute(
        db,
        """
      insert into library_items(id,user_id,created_at,updated_at,kind,title,tags,version)
      select item_id,:owner,now(),now(),'document',name,'[]',1 from fill
    """,
        owner=owner,
    )
    await execute(
        db,
        """
      insert into space_links(item_id,space_id,decision,created_at,updated_at)
      select item_id,:room,'manual',now(),now() from fill
    """,
        room=room,
    )
    await execute(
        db,
        """
      insert into knowledge_documents(id,user_id,item_id,created_at,updated_at,title,
                                     source_type,status,metadata,version,library_text)
      select doc_id,:owner,item_id,now(),now(),name,'note','indexed','{}',1,repeat(body,4) from fill
    """,
        owner=owner,
    )
    await execute(
        db,
        """
      insert into knowledge_chunks(id,created_at,updated_at,document_id,chunk_index,content,metadata)
      select gen_random_uuid(),now(),now(),doc_id,i,body,
             jsonb_build_object('start_char', i*500, 'end_char', (i+1)*500)
      from fill cross join generate_series(0,3) i
    """,
    )
    await execute(
        db,
        """
      insert into body_indexes(document_id,source_time,algorithm,redacted)
      select doc_id,now(),:algorithm,false from fill
    """,
        algorithm=body_index.ALGORITHM,
    )
    await execute(
        db,
        """
      insert into body_links(document_id,left_node,right_node,predicate,inferred,start_char,end_char)
      select doc_id,'person:' || n || '-' || i,'house:' || n || '-' || i,
             case when i<4 then '出身于' else '同段出现' end,i>=4,0,8
      from fill cross join generate_series(1,6) i
    """,
    )
    for name in (
        "library_items",
        "space_links",
        "knowledge_documents",
        "knowledge_chunks",
        "body_indexes",
        "body_links",
    ):
        await execute(db, "ANALYZE " + name)


async def measure(db, owner, scope, query, candidates, expected):
    times = []
    for attempt in range(28):
        start = perf_counter()
        results = await graph_context.supplement(
            db,
            owner,
            scope,
            query,
            candidates,
            snapshot={"graph_recall": True},
            deadline=asyncio.get_running_loop().time() + 12,
        )
        elapsed = (perf_counter() - start) * 1000
        assert [r.evidence["graph_step"] for r in results] == [1, 2]
        assert [r.content for r in results] == expected
        if attempt >= 3:
            times.append(elapsed)
    print(f"{scope.mode} {query} median {median(times):.2f} ms, p95 {sorted(times)[23]:.2f} ms")


async def test_ready_index_lookup(session):
    url = make_url(os.environ["TEST_DATABASE_URL"])
    assert url.host in {"127.0.0.1", "::1"} and not url.query
    assert (
        url.database == "graph_test"
        and (await execute(session, "select current_database()")).scalar() == "graph_test"
    )
    assert (await execute(session, "select count(*) from users")).scalar() == 0

    owner = await user(session)
    room = await space(session, owner)
    for piece in (A, B):
        await add(session, owner, piece, spaces=[room])
    origin = await add(session, owner, REF, spaces=[room])
    await add(session, owner, TARGET, spaces=[room], title=TITLE)
    await body_index.build_batch(session, owner, room)
    hits = [await direct(session, owner, origin)]
    await seed(session, owner, room)
    for table, count in (
        ("knowledge_documents", 20_000),
        ("knowledge_chunks", 79_988),
        ("body_links", 119_978),
    ):
        assert (await execute(session, "select count(*) from " + table)).scalar() == count
    for scope in (MemoryScope(mode="spaces", space_ids=[room]), MemoryScope()):
        await measure(session, owner, scope, Q, [], [A, B])
        await measure(session, owner, scope, ASK, hits, [REF, TARGET])
