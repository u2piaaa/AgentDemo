"""Named battles and river crossings retain their original, independent spans."""

import pytest

from app.services.body_index import analyze
from app.services.body_terms import extract_terms


def terms(text, title=""):
    rows = extract_terms(title, text)
    for row in rows:
        assert text[row["start"] : row["end"]] == row["label"]
    return {row["label"]: row for row in rows}


def test_opening_keeps_both_named_battles_and_the_actual_river():
    text = (
        "白杉河之战（Battle of the White Pine）〔远航志 · 第7章〕〔三港志 · 第58章〕 "
        "是白帆之战的初期战役也是青舟家族的第一场战役。这场战役发生在青芦郡的石渡河区域。"
    )
    nodes, _, _ = analyze("白杉河之战", text)
    keys = {n["node"] for n in nodes}
    assert {
        "event:白杉河之战",
        "event:白帆之战",
        "house:青舟家族",
        "region:青芦郡",
        "place:石渡河",
    } <= keys
    assert "event:初期战役" not in keys


@pytest.mark.parametrize(
    "description",
    [
        "初期战役",
        "晚期战役",
        "小规模战役",
        "大规模叛乱",
        "地方叛乱",
        "收尾之战",
        "早期戰役",
        "小規模戰役",
    ],
)
def test_bare_stage_and_scale_are_not_event_names(description):
    rows = terms(f"浅水湾之战是银柳战争的{description}。")
    assert {"浅水湾之战", "银柳战争"} <= rows.keys()
    assert description not in rows


def test_named_ordinal_quoted_and_explicit_title_are_retained():
    text = "第一次数叶湾战争。霜谷初期战役。春溪之战。那次小湾战役。得名“收尾之战”。"
    rows = terms(text)
    assert {key for key, row in rows.items() if row["kind"] == "event"} == {
        "第一次数叶湾战争",
        "霜谷初期战役",
        "春溪之战",
        "小湾战役",
        "收尾之战",
    }
    assert terms("收尾之战是一场战役。", "收尾之战")["收尾之战"]["kind"] == "event"


@pytest.mark.parametrize(
    "area,river,context",
    [
        ("青芦郡", "白杉河", "于{area}{river}的一个渡口打响。"),
        ("星帆州", "银春河", "在{area}{river}的一处渡口爆发。"),
        ("小荷行省", "白杉河", "在{area}{river}区域。"),
        ("雲嶺郡", "白杉河", "於{area}{river}的一個渡口打響。"),
        ("青芦郡", "石渡河", "在{area}的{river}区域。"),
        ("青芦郡", "石渡河", "在{area}的{river}流域。"),
    ],
)
def test_regional_and_river_names_at_a_crossing_are_separate_locations(area, river, context):
    title = river + "之战"
    intro = "🧭\r\n" + title + "是薄帆战争的一场战役。它发生于130 AC，"
    body = intro + context.format(area=area, river=river)
    rows = terms(body, title)
    assert title in rows and area + river not in rows
    assert rows[area]["kind"] == "region" and rows[river]["kind"] == "place"
    assert rows[river]["start"] == body.index(river, len(intro))
    assert rows[river]["count"] == 1


def test_repeat_counts_use_only_the_standalone_locations():
    text = "落叶河之战。此战发生在落叶郡落叶河区域。后来在落叶郡的落叶河流域。"
    rows = terms(text)
    assert rows["落叶河"]["count"] == 2
    assert rows["落叶河"]["start"] == text.index("落叶河", len("落叶河之战"))
    assert rows["落叶郡"]["count"] == 2


def test_a_district_inside_the_battle_name_is_not_itself_a_separate_location():
    text = "星流郡之战在星流郡的白杉河区域发生。"
    rows = terms(text, "星流郡之战")
    assert rows["星流郡"]["count"] == 1
    assert rows["星流郡"]["start"] == text.rindex("星流郡")
    assert rows["白杉河"]["kind"] == "place"


@pytest.mark.parametrize(
    "title,body,full",
    [
        ("", "青芦郡白杉河是当地的古河名。", "青芦郡白杉河"),
        ("", "在青芦郡白杉河。", "青芦郡白杉河"),
        ("", "青芦郡白杉河战役是一场较早的战役。", "青芦郡白杉河战役"),
        ("青芦郡白杉河", "在青芦郡白杉河的一个渡口。", "青芦郡白杉河"),
        ("雲嶺郡白杉河", "在雲嶺郡白杉河的一个渡口。", "雲嶺郡白杉河"),
        ("", "在光卫省夜葵郡白杉河的渡口。", "光卫省夜葵郡白杉河"),
        ("", "于青芦郡以外白杉河的一个渡口打响。", "青芦郡以外白杉河"),
        ("", "在青芦郡外白杉河的渡口。", "青芦郡外白杉河"),
        ("", "在浮星州白河的一个渡口。", "浮星州白河"),
    ],
)
def test_ambiguous_or_named_compounds_stay_intact(title, body, full):
    rows = terms(body, title)
    assert full in rows
    assert not {"青芦郡", "白杉河", "浮星州", "白河"} & rows.keys()
