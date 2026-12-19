"""Visibility rules for the derived body index, exercised without a database."""

import pytest

from app.services.body_index import analyze, safe_text
from app.services.memory_extract import sensitive

VISIBLE = "雨羽家族与霜杉家族联姻。"
HIDDEN = "旧月家族与青叶家族联姻。"


@pytest.mark.parametrize(
    ("opening", "closing"),
    [
        ("```text", "```"),
        ("    ``` python", "  ````  "),
        ("~~~/demo", "~~~"),
        ("   ~~~~", "~~~~~\t"),
    ],
)
@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_fences_mask_the_entire_block_without_shifting_visible_unicode_offsets(
    opening, closing, newline
):
    text = newline.join(["🗺️ 目录", opening, "🐚 示例", HIDDEN, "", closing, VISIBLE])
    safe, redacted = safe_text(text)
    assert redacted
    assert len(safe) == len(text)
    assert safe.index(VISIBLE) == text.index(VISIBLE)
    assert "旧月" not in safe and "青叶" not in safe and "示例" not in safe
    terms, links, filtered = analyze("游记", text)
    assert filtered
    assert all("旧月" not in row["label"] and "青叶" not in row["label"] for row in terms)
    explicit = [r for r in links if not r["inferred"]]
    assert [r["predicate"] for r in explicit] == ["联姻"]
    edge = explicit[0]
    assert text[edge["start_char"] : edge["end_char"]] == VISIBLE.rstrip("。")


@pytest.mark.parametrize("middle", ["", "```", "~~~", "````text", "```` and more"])
def test_only_an_actual_closing_fence_releases_content(middle):
    text = f"````text\n{middle}\n{HIDDEN}"
    assert analyze("示例", text) == ([], [], True)


def test_hidden_paragraph_does_not_join_adjacent_lines_or_expose_their_contents():
    text = f"雨羽家族。\n密码：{HIDDEN}\n霜杉家族。"
    terms, links, filtered = analyze("目录", text)
    assert filtered
    assert {item["label"] for item in terms} == {"雨羽家族", "霜杉家族"}
    assert links == []
    assert safe_text(VISIBLE) == (VISIBLE, False)


@pytest.mark.parametrize(
    ("value", "private"),
    [
        ("轻舟 < 枝叶", False),
        ("> 轻舟 <", False),
        ("纸上<>草木", True),
        ("纸上<轻舟<枝叶>草木", True),
        ("纸上<轻舟\n枝叶>草木", True),
        ("<" * 16000, False),
        ("<" * 16000 + ">", True),
    ],
    ids=["open", "reversed", "empty", "nested", "newline", "many-open", "many-closed"],
)
def test_angle_brackets_keep_the_same_boolean_sensitive_policy(value, private):
    assert sensitive(value) is private


@pytest.mark.parametrize(
    ("opening", "prefix", "closing"),
    [
        ("> ~~~text", "> ", "> ~~~"),
        ("> > ```text", "> > ", "> > ```"),
        ("- ```text", "   ", "   ```"),
        ("1. ~~~text", "   ", "   ~~~"),
        ("> * ```text", ">    ", ">   ```"),
    ],
)
def test_quoted_and_list_examples_do_not_become_entities(opening, prefix, closing):
    text = f"{opening}\n{prefix}{HIDDEN}\n{closing}\n{VISIBLE}"
    safe, filtered = safe_text(text)
    assert filtered and HIDDEN not in safe and VISIBLE in safe
    assert len(safe) == len(text)
    nodes, edges, _ = analyze("游记", text)
    assert {n["label"] for n in nodes} == {"雨羽家族", "霜杉家族"}
    assert [e["predicate"] for e in edges] == ["联姻"]


def test_quoted_fence_does_not_close_a_top_level_example():
    text = f"~~~\n> ~~~\n{HIDDEN}\n~~~\n{VISIBLE}"
    safe, filtered = safe_text(text)
    assert filtered and HIDDEN not in safe and VISIBLE in safe
