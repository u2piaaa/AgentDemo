import pytest

from app.services.body_held_item import held_item, holding_stem
from app.services.body_relations import extract_relations
from app.services.body_terms import extract_terms


@pytest.mark.parametrize(
    ("verb", "phrase", "name", "role"),
    [
        ("手持", "佩剑芝雨在廊桥边候船", "芝雨", "曾手持"),
        ("手持", "著佩劍霧鈴於溪口守夜", "霧鈴", "曾手持"),
        ("手持", "着宝刀榆烟在秋谷留守", "榆烟", "曾手持"),
        ("手持", "巨剑荷光月影在码头等候", "荷光月影", "曾手持"),
        ("手持", "碧沙剑", "碧沙剑", "曾手持"),
        ("持有", "碧沙剑", "碧沙剑", "持有"),
        ("持有", "佩剑荷光已有三年", "荷光", "持有"),
        ("佩戴", "澜月吊坠十多年", "澜月吊坠", "持有"),
        ("挥舞", "宝刀榆烟", "榆烟", "持有"),
    ],
)
def test_typed_name_is_a_literal_span(verb, phrase, name, role):
    known = {"荷光": "object", name: "object", "秋谷": "place"}
    assert held_item(verb, phrase, known) == (role, name)
    assert name in phrase


def test_complete_name_wins_over_a_shorter_known_prefix():
    known = {"荷光": "object", "荷光在野": "object"}
    assert held_item("手持", "佩剑荷光在野", known) == ("曾手持", "荷光在野")
    assert held_item("手持", "佩剑荷光在野在灯塔前等候", known) == ("曾手持", "荷光在野")
    assert held_item("手持", "佩剑荷光在野归来", known) is None
    assert held_item("手持", "荷光归来", known) is None
    assert held_item("手持", "荷光" + "在" * 100, known) is None


@pytest.mark.parametrize(
    ("verb", "phrase"),
    [
        ("手持", "佩剑"),
        ("手持", "佩剑在石桥旁站岗"),
        ("手持", "佩剑荷光在"),
        ("手持", "佩剑荷光时"),
        ("手持", "佩剑荷光于此"),
        ("手持", "佩剑荷光的仿制品"),
        ("手持", "佩剑荷光在门外的雕像"),
        ("持有", "佩剑荷光或其他武器"),
        ("持有", "佩剑荷光与宝刀榆烟"),
        ("手持", "佩剑荷光在门外未曾出现"),
        ("手持", "佩剑荷光照月在码头等候"),
        ("手持", "佩剑荷光走下石阶"),
        ("持有", "佩剑荷光十年计划"),
        ("持有", "佩剑荷光转交他人"),
        ("手持", "佩剑荷光在门前赠给卫兵"),
        ("未手持", "佩剑荷光"),
        ("使用", "佩剑荷光"),
        ("赠予", "佩剑荷光"),
    ],
)
def test_no_incomplete_or_ambiguous_target(verb, phrase):
    assert held_item(verb, phrase, {"荷光": "object", "榆烟": "object"}) is None


@pytest.mark.parametrize("kind", ["person", "place", "topic", "group", None])
def test_no_retyping_a_homonym_or_unknown_name(kind):
    known = {"荷光": kind} if kind else {}
    assert held_item("手持", "佩剑荷光在码头等候", known) is None
    assert held_item("持有", "佩剑荷光", known) is None


@pytest.mark.parametrize("duration", ["三年", "七日", "半个月", "多年", "長達數月", "近兩年之久"])
def test_time_limit_is_not_an_item_name(duration):
    assert holding_stem("手持", "佩剑芝雨" + duration) == "佩剑芝雨"
    assert holding_stem("持有", "佩劍" + duration) == ""
    assert holding_stem("稱為", "佩劍" + duration) == "佩劍" + duration


def test_no_time_split_inside_a_name():
    assert holding_stem("持有", "千年流霞剑") == "千年流霞剑"
    assert holding_stem("佩戴", "七月石") == "七月石"
    assert holding_stem("手持", "佩剑双月") == "佩剑双月"
    assert held_item("持有", "流霞剑", {}) == ("持有", "流霞剑")


@pytest.mark.parametrize(
    ("clause", "expected_name", "expected_role"),
    [
        ("手持佩剑芝雨在廊桥边候船", "芝雨", "曾手持"),
        ("手持著佩劍霧鈴於溪口守夜", "霧鈴", "曾手持"),
        ("持有佩剑芝雨长达十余年", "芝雨", "持有"),
        ("曾手持族剑落霁七日", "落霁", "曾手持"),
        ("手持佩剑落霁时", "落霁", None),
        ("持有玻霞权杖", "玻霞权杖", "持有"),
        ("的佩剑是霜桥", "霜桥", "持有"),
        ("手持一柄佩剑在门前等候", None, None),
        ("手持佩剑芝雨的复制品在门前等候", "芝雨", None),
        ("未曾手持佩剑芝雨在门前等候", "芝雨", None),
    ],
)
def test_term_and_relation_share_the_literal_span(clause, expected_name, expected_role):
    actor = "芙蓉·汀木"
    body = f"🌳\n{actor}{clause}。"
    terms = extract_terms("", body)
    items = [term for term in terms if term["kind"] == "object"]
    assert [term["label"] for term in items] == ([expected_name] if expected_name else [])
    for term in items:
        assert body[term["start"] : term["end"]] == expected_name
    claims = extract_relations("", body, terms)
    expected = [(actor, expected_role, expected_name)] if expected_role else []
    assert [(r["left"], r["predicate"], r["right"]) for r in claims] == expected
    for row in claims:
        assert body[row["start"] : row["end"]] == actor + clause
