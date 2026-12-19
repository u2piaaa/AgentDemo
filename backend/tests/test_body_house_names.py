"""Synthetic name collisions and boundaries in Chinese family histories."""

import pytest

from app.services.body_terms import extract_terms, valid_house


def names(text, title=""):
    rows = extract_terms(title, text)
    assert all(text[row["start"] : row["end"]] == row["label"] for row in rows)
    return {r["label"]: r for r in rows if r["kind"] == "house"}


@pytest.mark.parametrize(
    "phrase",
    [
        "臣民不相信",
        "军队南下抗击",
        "公然反叛",
        "意图削弱",
        "不少人欢迎",
        "不禁担心",
        "明烟·霜绿提议",
        "城主否认",
        "王后声称",
        "军官转交给",
        "上百位",
        "十几名",
        "多位",
        "聞訊後否認",
        "君王拜訪",
        "酃城會盟中",
        "桐帆之战后",
        "山谷叛乱期间",
        "万岛战争结束后",
        "近十户",
        "数十名",
        "彼时",
        "同日",
        "翌日",
        "幾十位",
        "不能容忍",
        "使者聽聞",
        "众人质疑",
        "不得不倚靠",
        "準備取悅",
        "朗声赞美",
        "想要迎战",
        "聯繫",
    ],
)
def test_prose_before_a_family_does_not_become_part_of_the_name(phrase):
    text = f"🧭 {phrase}珠杉家族。"
    rows = names(text)
    assert set(rows) == {"珠杉家族"}
    assert rows["珠杉家族"]["start"] == text.index("珠杉家族")


@pytest.mark.parametrize("connector", ["联合", "联合了", "轉交給", "否认", "转而支持"])
def test_two_houses_in_one_clause_remain_distinct(connector):
    text = f"春叶会盟中宵汀家族{connector}紅葦家族。"
    assert set(names(text)) == {"宵汀家族", "紅葦家族"}
    assert ("春叶会盟", "event") in {(r["label"], r["kind"]) for r in extract_terms("", text)}


@pytest.mark.parametrize(
    "suffix", ["同日登岸", "当场拒绝", "转交给", "否认", "族长", "首領", "家族"]
)
def test_house_survives_following_prose_or_a_duplicate_suffix(suffix):
    text = f"苍绮家族{suffix}。"
    rows = names(text)
    assert set(rows) == {"苍绮家族"}
    assert rows["苍绮家族"]["count"] == 1


def test_suffixes_of_distinct_names_do_not_supply_a_short_name_or_its_position():
    text = "暮千叶家族和玉沼·千叶家族。千叶家族。"
    rows = names(text)
    assert {k: v["count"] for k, v in rows.items()} == {
        "暮千叶家族": 1,
        "玉沼·千叶家族": 1,
        "千叶家族": 1,
    }
    assert rows["千叶家族"]["start"] == text.rindex("千叶家族")


@pytest.mark.parametrize("intro", ["曾任", "曾担任", "曾擔任", "现任"])
@pytest.mark.parametrize("office", ["家主", "的首領", "族长"])
def test_offices_require_an_appointment_context(intro, office):
    text = f"月柯·銀芽{intro}銀芽家族{office}。任銀芽家族{office}叶青·任銀芽。"
    rows = names(text)
    assert set(rows) == {"銀芽家族", "任銀芽家族"}
    assert rows["銀芽家族"]["start"] == text.index("銀芽家族")
    assert rows["銀芽家族"]["count"] == rows["任銀芽家族"]["count"] == 1
    assert "月柯·銀芽" in {r["label"] for r in extract_terms("", text) if r["kind"] == "person"}


@pytest.mark.parametrize(
    ("title", "text"),
    [
        ("云澈湾的岭杉家族", "云澈湾的岭杉家族是青苔郡的一个贵族家族。"),
        ("旁系谱牒", "云澈湾的岭杉家族是岭杉家族的分支。"),
        ("宗支小记", "家谱所载全称为“云澈湾的岭杉家族”。"),
        ("宗支小记", "家譜記錄全稱為「云澈湾的岭杉家族」。"),
    ],
)
def test_named_branch_keeps_the_qualified_spelling(title, text):
    text += "后文另有岭杉家族。"
    branch = "云澈湾的岭杉家族"
    rows = names(text, title)
    assert rows[branch]["start"] == text.index(branch)
    assert rows[branch]["count"] == 1
    assert rows["岭杉家族"]["count"] == text.count("岭杉家族") - 1
    assert rows["岭杉家族"]["start"] == text.index("岭杉家族", text.index(branch) + len(branch))


@pytest.mark.parametrize(
    "text",
    [
        "云澈湾的岭杉家族入住河里堡。",
        "游记中提到“云澈湾的岭杉家族”。",
        "上文提及全称为。云澈湾的岭杉家族守护山谷。",
        "族谱全称为“小镇的岭杉家族”。",
        "河谷爵士的岭杉家族在港口。",
        "传说中全称为\n云澈湾的岭杉家族。",
    ],
)
def test_place_or_office_is_not_enough_to_rename_a_house(text):
    assert set(names(text)) == {"岭杉家族"}


@pytest.mark.parametrize(
    "stem", ["杉", "任杉", "攻雁", "十月杉", "百川", "七叶", "九·星杉", "玉湖谷紫杉"]
)
def test_single_characters_are_not_enough_to_cut_a_name(stem):
    label = stem + "家族"
    assert valid_house(label)
    assert set(names(label + "同日登岸。")) == {label}


@pytest.mark.parametrize(
    ("suffix", "place"),
    [("封地澈影城", "澈影城"), ("入住纹叶堡", "纹叶堡"), ("治下的绿叶港", "绿叶港")],
)
def test_a_seat_is_not_part_of_the_house_or_the_connecting_verb(suffix, place):
    labels = {(r["label"], r["kind"]) for r in extract_terms("", "岚楸家族" + suffix + "。")}
    assert labels == {("岚楸家族", "house"), (place, "place")}


@pytest.mark.parametrize("prefix", ["统治", "公爵", "首領", "邀請", "拜訪", "聯繫", "提议"])
def test_a_relation_cannot_promote_an_object_to_its_subject(prefix):
    label = "鸣钧镇的月绫家族"
    assert valid_house(label)
    assert not valid_house(prefix + label)
    assert not valid_house("鸣钧镇的" + prefix + "月绫家族")


@pytest.mark.parametrize(
    "clause",
    [
        "学士透露",
        "骑兵举起",
        "街头高举",
        "城中漆成",
        "功臣接受",
        "使团凭借",
        "海岸半岛婚礼上",
        "风起世纪下半叶",
        "首次拜會",
        "難以團結",
        "领袖担忧着",
        "陸軍領著",
        "未能納入",
        "督军效力期间",
        "雇主",
        "商人拖欠",
        "将旧剑出卖给",
        "迫使船队服侍",
        "并不受",
        "工匠融化",
        "有个",
        "这一位",
        "那位",
        "统治者",
        "入伙使得",
        "船员最终以",
        "谈到说",
        "登陸海泉島前",
        "节庆典礼后",
    ],
)
def test_grammar_does_not_attach_an_action_or_a_time_to_its_object(clause):
    body = f"🐚{clause}斑杉家族的旗帜。"
    assert set(names(body)) == {"斑杉家族"}


@pytest.mark.parametrize(
    "verb", ["不支持", "不敢支持", "不愿拜访", "無法反對", "不能保護", "企图攻打"]
)
def test_auxiliary_does_not_extend_the_name_of_the_subject(verb):
    body = f"舟青·烟雾{verb}白滩家族。"
    entities = [(r["label"], r["kind"]) for r in extract_terms("", body)]
    assert entities == [("舟青·烟雾", "person"), ("白滩家族", "house")]


@pytest.mark.parametrize("cue", ["有个", "这位", "统治者", "战役后", "谈到说", "几位", "兩位"])
def test_one_character_stem_after_an_expression(cue):
    assert set(names(cue + "岚家族。")) == {"岚家族"}


@pytest.mark.parametrize("verb", ["转交给", "轉交給", "轉交給了"])
def test_transfer_does_not_attach_to_a_place_name(verb):
    body = f"雨桐家族{verb}霧嶼港的月杉家族。"
    terms = extract_terms("", body)
    assert [(r["label"], r["kind"]) for r in terms] == [
        ("雨桐家族", "house"),
        ("霧嶼港", "place"),
        ("月杉家族", "house"),
    ]
    assert all(r["start"] == body.index(r["label"]) for r in terms)


@pytest.mark.parametrize(
    "stem", ["如风", "使君", "星港", "位山", "旧年", "十星", "沈·佩剑", "艾不", "君山", "青雁"]
)
def test_short_surnames_and_numerals_are_not_automatically_particles(stem):
    label = stem + "家族"
    assert set(names(label + "的山旗。")) == {label}


@pytest.mark.parametrize(
    "phrase",
    [
        "三個家族",
        "多个家族",
        "幾個家族",
        "老牌家族",
        "许多家族",
        "兩個家族",
        "一户家族",
        "他们的许多家族",
        "古老家族",
        "南岸幾個家族",
        "贵族家族",
        "某家族",
        "著名家族",
        "二十几个家族",
    ],
)
def test_generic_family_mentions_do_not_gain_a_node_or_become_an_endpoint(phrase):
    assert not names(phrase + "的代表。")
    assert not valid_house(phrase)
