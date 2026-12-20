"""Independent synthetic examples for display grouping and span boundaries."""

from copy import deepcopy

import pytest

from app.services.body_index import analyze
from app.services.body_map import _group_fragments

ROOT = "银松家族"


def candidate(label, **extra):
    return dict(
        {
            "id": "house:" + label,
            "label": label,
            "kind": "house",
            "exact": False,
            "matched": True,
            "mentions": 1,
            "documents": 1,
            "evidence": [{"excerpt": label + "。", "title": "旧港札记"}],
        },
        **extra,
    )


def test_cloud_distinguishes_passages_without_discarding_nodes_or_inflating_counts():
    key = candidate(ROOT, exact=True)
    prose = candidate("水手好奇" + ROOT)
    variant = candidate("白帆·" + ROOT)
    rows = [variant, prose, key]
    before = deepcopy(rows)
    _group_fragments(rows, [], ROOT)
    assert prose.pop("context_only")
    assert prose.pop("context_for") == key["id"]
    assert rows == before


@pytest.mark.parametrize(
    "anchor",
    [
        candidate(ROOT, exact=True, matched=False),
        candidate(ROOT, exact=True, evidence=[]),
        candidate(ROOT, exact=True, evidence=[{"title": ROOT, "excerpt": "没有提及"}]),
        candidate(ROOT, exact=True, kind="topic"),
        candidate(ROOT),
        candidate("松家族", exact=True),
    ],
)
def test_no_shortening_without_a_supported_exact_target(anchor):
    prose = candidate("水手好奇" + ROOT)
    _group_fragments([anchor, prose], [], ROOT)
    assert "context_only" not in prose


@pytest.mark.parametrize("name", ["赤", "汐·", "旧港的", "东海的", "雾桥堡", "北境", "长汀·小舟"])
def test_do_not_hide_short_compound_or_geographic_names(name):
    entity = candidate(name + ROOT)
    _group_fragments([candidate(ROOT, exact=True), entity], [], ROOT)
    assert "context_only" not in entity


def test_heading_and_assertions_protect_even_single_occurrences():
    rare = candidate("长河" + ROOT)
    titled = candidate("海舟" + ROOT)
    titled["evidence"][0]["title"] = titled["label"] + " 〔手稿〕"
    repeated = candidate("潜舟" + ROOT, mentions=2)
    foreign = candidate("旧船" + ROOT, matched=False)
    cotext = candidate("水手好奇" + ROOT)
    data = [candidate(ROOT, exact=True), rare, titled, repeated, foreign, cotext]
    edges = [
        {"left": data[0]["id"], "right": rare["id"], "inferred": False},
        {"left": data[0]["id"], "right": cotext["id"], "inferred": True},
    ]
    _group_fragments(data, edges, ROOT)
    assert [node for node in data if node.get("context_only")] == [cotext]


def test_unfiltered_house_view_needs_corroboration_and_prefers_the_longest_match():
    rare = candidate("海角" + ROOT)
    longer = candidate("赤" + ROOT)
    base = candidate(ROOT)
    prose = candidate("街坊好奇" + longer["label"])
    rows = [prose, rare, longer, base]
    _group_fragments(rows, [], "")
    assert not any(n.get("context_only") for n in rows)
    base.update(mentions=4)
    longer.update(documents=2, mentions=2)
    _group_fragments(rows, [], "")
    assert prose["context_for"] == longer["id"] and prose["context_only"]
    assert not longer.get("context_only") and not base.get("context_only")


@pytest.mark.parametrize(
    "lead", ["假如", "如果", "调停", "得知", "最終", "曾臣服于", "聽說", "通往"]
)
def test_syntactic_prefix_stops_before_a_house(lead):
    body = "🌿 " + lead + ROOT + "。赤" + ROOT + "。"
    nodes, _, _ = analyze("日志", body)
    names = {n["label"]: n for n in nodes if n["kind"] == "house"}
    assert names.keys() == {ROOT, "赤" + ROOT}
    assert names[ROOT]["start_char"] == body.index(ROOT)
    assert names[ROOT]["mentions"] == 1


def test_titled_variant_can_preserve_a_rare_spelling_without_combining_documents():
    anchor = candidate(ROOT, exact=True)
    expanded = candidate("雾砂的" + ROOT)
    expanded["evidence"][0]["title"] = expanded["label"] + " 〔初版〕"
    rare = candidate("雾砂" + ROOT)
    rows = [rare, anchor, expanded]
    original = deepcopy(rows)
    _group_fragments(rows, [], ROOT)
    assert rows == original


@pytest.mark.parametrize(
    "invalid", ["other", "absent", "hidden", "wrong-kind", "no-span", "mistitled"]
)
def test_unattested_qualifier_does_not_validate_another_name(invalid):
    anchor = candidate(ROOT, exact=True)
    expanded = candidate("雾砂的" + ROOT)
    expanded["evidence"][0]["title"] = expanded["label"]
    rare = candidate("雾砂" + ROOT)
    if invalid == "other":
        expanded["label"] = "雾岸的" + ROOT
    elif invalid == "hidden":
        expanded["matched"] = False
    elif invalid == "wrong-kind":
        expanded["kind"] = "person"
    elif invalid == "no-span":
        expanded["evidence"][0]["excerpt"] = "无"
    elif invalid == "mistitled":
        expanded["evidence"][0]["title"] += "的亲友"
    items = [rare, anchor]
    if invalid != "absent":
        items.append(expanded)
    _group_fragments(items, [], ROOT)
    assert rare["context_for"] == anchor["id"]


@pytest.mark.parametrize(
    "part", ["春野·芦岸讲解", "夏枝·归海请求", "白鸥·云泽陈述", "青舟·江北講解", "云锦·白山陳述"]
)
def test_prose_still_belongs_in_passages_after_a_complete_persons_name(part):
    mention = candidate(part + ROOT)
    _group_fragments([mention, candidate(ROOT, exact=True)], [], ROOT)
    assert mention["context_for"] == "house:" + ROOT


@pytest.mark.parametrize("part", ["归", "歸", "欠", "此", "群"])
def test_one_character_grammar_never_overrules_independent_title_or_claim(part):
    rare = candidate(part + ROOT)
    _group_fragments([rare, candidate(ROOT, exact=True)], [], ROOT)
    assert rare["context_for"] == "house:" + ROOT
    titled = candidate(part + ROOT)
    titled["evidence"][0]["title"] = titled["label"]
    _group_fragments([titled, candidate(ROOT, exact=True)], [], ROOT)
    assert "context_only" not in titled
