"""Check the contract between textual declarations, node spans and relationship edges."""

import pytest

from app.services import body_index


def declaration(text, **edits):
    return {
        "left": "银松家族",
        "left_kind": "house",
        "predicate": "家徽",
        "right": "银松",
        "right_kind": "object",
        "right_start": text.rindex("银松"),
        "start": text.index("银松家族"),
        "end": text.index("。"),
        **edits,
    }


def test_exact_value_span_wins_over_substring_in_the_subject(monkeypatch):
    text = "🌙\r\n银松家族的家徽是银松。海槐家族与白藤家族联姻。"
    row = declaration(text)
    monkeypatch.setattr(body_index, "extract_relations", lambda *_: [row])
    nodes, links, blocked = body_index.analyze("旧港", text)
    assert not blocked
    emblem = next(n for n in nodes if n["node"] == "object:银松")
    assert emblem["start_char"] == text.rindex("银松")
    assert text[emblem["start_char"] : emblem["end_char"]] == "银松"
    related = [e for e in links if emblem["node"] in (e["left_node"], e["right_node"])]
    assert len(related) == 1
    assert related[0]["left_node"] == "house:银松家族"
    assert related[0]["predicate"] == "家徽" and not related[0]["inferred"]


@pytest.mark.parametrize(
    "edits",
    [
        {"right_start": None},
        {"right_start": True},
        {"right_start": -1},
        {"right_start": 0},
        {"right_start": 1},
        {"right_start": 10},
        {"right_kind": "person"},
        {"predicate": "族语"},
        {"left_kind": "person"},
        {"end": 8},
    ],
)
def test_bad_value_offsets_and_types_fail_closed(monkeypatch, edits):
    text = "银松家族的家徽是银松。"
    row = declaration(text, **edits)
    monkeypatch.setattr(body_index, "extract_relations", lambda *_: [row])
    _, links, _ = body_index.analyze("港志", text)
    assert not [e for e in links if not e["inferred"]]


def test_original_script_and_motto_punctuation_survive_indexing():
    text = (
        "🌙\r\n银松家族的家徽是蓝底白色松树。\r\n"
        "银松家族的族语是“潮落仍立”。\n"
        'House Mist\'s words are "Never Yield."'
    )
    nodes, edges, _ = body_index.analyze("港志", text)
    labels = {n["node"]: n for n in nodes}
    for key, predicate in [
        ("object:蓝底白色松树", "家徽"),
        ("culture:潮落仍立", "族语"),
        ("culture:never yield.", "族语"),
    ]:
        node = labels[key]
        edge = next(e for e in edges if e["right_node"] == key)
        assert edge["predicate"] == predicate and not edge["inferred"]
        assert edge["start_char"] < node["start_char"] < node["end_char"] <= edge["end_char"]
        assert text[node["start_char"] : node["end_char"]] == node["label"]
        quote = text[edge["start_char"] : edge["end_char"]]
        assert labels[edge["left_node"]]["label"] in quote and node["label"] in quote
    assert labels["culture:never yield."]["label"] == "Never Yield."
