"""Routes and fallbacks that should run without a DB or model in every checkout."""

from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services import graph_evidence, graph_recall
from app.services.graph_intent import recognize
from app.workspace_schemas import MemoryScope


@pytest.mark.parametrize(
    "question",
    [
        "你好",
        "北岸服务的负责人是谁？",
        "栖雪住过雾桥堡吗？",
        "云枝家族的驻地在哪里？",
        "Who maintains Northwind Service?",
        "栖雪所属家族的驻地是否在海边？",
        "栖雪所属家族的驻地在哪里？另外查一下佩剑。",
        "工单 SR-190 北岸服务依赖的组件由谁负责？",
        "请问栖雪所属家族的驻地以前在哪？",
        "两地有何不同？",
        "x" * 385,
    ],
)
async def test_simple_ambiguous_or_historical_questions_do_not_touch_the_graph(question):
    assert not graph_recall.may_expand(question)
    docs = []
    assert await graph_recall.augment(None, uuid4(), MemoryScope(), question, docs) is docs


@pytest.mark.parametrize(
    ("question", "start", "attribute"),
    [
        ("请问栖雪出身的家族的居城在哪里？", "person:栖雪", "驻地"),
        ("栖雪所属家族的族语是什么？", "person:栖雪", "族语"),
        ("谁负责北岸服务所依赖的服务？", "group:北岸服务", "负责人"),
        ("Who maintains Northwind Service's dependency?", "group:northwind service", "负责人"),
        (
            "Who is responsible for the module that Cloud Service depends on?",
            "group:cloud service",
            "负责人",
        ),
        ("What is the sigil of the house Mira Vesper comes from?", "person:mira vesper", "家徽"),
    ],
)
def test_normalized_keys_and_target_predicates(question, start, attribute):
    path = recognize(question)
    assert path.start == start and attribute in path.second


async def test_scope_owner_and_pair_size_are_checked_before_db_access():
    question = "北岸服务所依赖的服务由谁负责？"
    assert graph_recall.may_expand(question)
    for scope, owner, limit in [
        (MemoryScope(), None, 4),
        (MemoryScope(mode="none"), uuid4(), 4),
        (MemoryScope(mode="conversation"), uuid4(), 4),
        (MemoryScope(edition="first"), uuid4(), 4),
        (MemoryScope(), uuid4(), 1),
    ]:
        docs = []
        assert await graph_recall.augment(None, owner, scope, question, docs, limit=limit) is docs


def test_sources_must_be_distinct_valid_and_not_cross_editions():
    row = SimpleNamespace(document_id=uuid4(), spaces=None, title="卷一〔原著〕", tags=["人物"])
    assert not graph_evidence.compatible(row, row)
    second = SimpleNamespace(document_id=uuid4(), spaces=None, title="卷二〔剧版〕", tags=[])
    assert not graph_evidence.compatible(row, second)
    second.title = "卷二〔原著〕"
    assert graph_evidence.compatible(row, second)
    second.tags = [None]
    assert not graph_evidence.compatible(row, second)
