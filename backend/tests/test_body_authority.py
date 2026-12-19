"""Synthetic minimal pairs for article subjects and time-qualified offices."""

import pytest

from app.services.body_relations import extract_relations
from app.services.body_terms import extract_terms


def facts(text, title="地方纪事"):
    rows = extract_relations(title, text, extract_terms(title, text))
    result = {}
    for row in rows:
        quote = text[row["start"] : row["end"]]
        assert row["left"] in quote and row["right"] in quote
        result[row["left"], row["predicate"], row["right"]] = quote
    return result


@pytest.mark.parametrize("generic", ["家族族堡", "家族城堡", "家族家堡", "族堡", "家堡"])
def test_generic_castles_are_neither_places_nor_named_sources(generic):
    text = f"{generic}位于澄叶岛。"
    assert generic not in {row["label"] for row in extract_terms("", text)}
    assert not facts(text)


def test_town_description_does_not_create_a_branch_or_a_place_from_its_owner():
    text = "芦叶伯爵的小镇的灯杉家族（House Gleamspruce）是青沙地的一个贵族家族。"
    assert set(facts(text, "灯杉家族")) == {("灯杉家族", "地域关联", "青沙地")}
    named = "曲泉镇的灯杉家族是青沙郡的一个贵族家族。"
    assert set(facts(named, "曲泉镇的灯杉家族")) == {("曲泉镇的灯杉家族", "地域关联", "青沙郡")}
    seat = "灯杉家族的家族城堡是栖叶堡。"
    assert set(facts(seat)) == {("灯杉家族", "驻地", "栖叶堡")}


def test_infiltration_needs_a_motion_verb_before_the_place_boundary():
    text = "商队势力开始渗透入碧苇城。守卫逐渐渗透到碧苇城。入潮湾。入云峰。"
    terms = {row["label"]: row for row in extract_terms("", text) if row["kind"] == "place"}
    assert set(terms) == {"碧苇城", "入潮湾", "入云峰"}
    assert terms["碧苇城"]["count"] == 2
    assert terms["碧苇城"]["start"] == text.index("碧苇城")


def test_named_town_branch_does_not_turn_the_towns_lord_into_a_location():
    branch = "落梅镇的月冠家族"
    text = f"翠灯伯爵的{branch}是夜桥郡的一个贵族家族。"
    assert set(facts(text, branch)) == {(branch, "地域关联", "夜桥郡")}
    description = "小镇的月冠家族"
    text = f"{description}（House Moonveil）是夜桥郡的一个贵族家族。"
    assert set(facts(text, description)) == {("月冠家族", "地域关联", "夜桥郡")}


@pytest.mark.parametrize("verb", ["served as", "was the current", "was"])
def test_english_past_office_is_not_a_current_office(verb):
    text = f"Ira Halefield {verb} head of House Halefield."
    assert set(facts(text)) == {("Ira Halefield", "曾任族长", "House Halefield")}


@pytest.mark.parametrize(
    "verb,period,role",
    [
        ("is", "", "任职于"),
        ("was", "", "曾任职于"),
        ("is", " during the Ember War", "当时任职于"),
        ("was", " during the Ember War", "曾任职于"),
    ],
)
def test_head_of_an_english_guild_is_not_a_family_relationship(verb, period, role):
    text = f"Ira Halefield {verb} the head of the Lantern Guild{period}."
    assert facts(text) == {("Ira Halefield", role, "Lantern Guild"): text[:-1]}


def test_explicitly_dated_office_in_a_later_sentence_keeps_only_its_own_period():
    text = (
        "Elsewhere the bells rang. During the Ember War, Ira Halefield is the current head "
        "of House Halefield. Lysa Halefield is the current head of House Halefield."
    )
    rows = facts(text)
    assert set(rows) == {
        ("Ira Halefield", "时任族长", "House Halefield"),
        ("House Halefield", "现任族长", "Lysa Halefield"),
    }
    assert rows["Ira Halefield", "时任族长", "House Halefield"].startswith("During")
    assert "Ember War" not in rows["House Halefield", "现任族长", "Lysa Halefield"]


@pytest.mark.parametrize(
    ("body", "subject", "role", "target", "evidence"),
    [
        ("历史上，黎雾·灯杉担任灯杉家族的族长。", "黎雾·灯杉", "曾任族长", "灯杉家族", "历史上"),
        ("黎雾·灯杉曾担任灯杉家族族长。", "黎雾·灯杉", "曾任族长", "灯杉家族", "曾担任"),
        ("历史上的黎雾·灯杉是灯杉家族的家主。", "黎雾·灯杉", "曾任族长", "灯杉家族", "历史上的"),
        ("此前，黎雾·灯杉是灯杉家族的族长。", "黎雾·灯杉", "曾任族长", "灯杉家族", "此前"),
        ("黎雾·灯杉此前担任灯杉家族族长。", "黎雾·灯杉", "曾任族长", "灯杉家族", "此前"),
        ("竹镜郡由灯杉家族统治，直到战败。", "灯杉家族", "曾统治", "竹镜郡", "直到战败"),
        ("竹镜郡曾由灯杉家族统治。", "灯杉家族", "曾统治", "竹镜郡", "曾由"),
        ("灯杉家族曾统治竹镜郡。", "灯杉家族", "曾统治", "竹镜郡", "曾统治"),
        (
            "House Gleamspruce ruled the Windy Isles.",
            "House Gleamspruce",
            "曾统治",
            "Windy Isles",
            "ruled",
        ),
        (
            "The Windy Isles were ruled by House Gleamspruce.",
            "House Gleamspruce",
            "曾统治",
            "Windy Isles",
            "were ruled",
        ),
        (
            "During the Ember War, Lysa Halefield is the head of House Halefield.",
            "Lysa Halefield",
            "时任族长",
            "House Halefield",
            "During the Ember War",
        ),
        (
            "Lysa Halefield is the head of House Halefield during the Ember War.",
            "Lysa Halefield",
            "时任族长",
            "House Halefield",
            "during the Ember War",
        ),
        (
            "Lord Ira Halefield is the head of House Halefield, Lord of Mist Hall, and Warden of the East during the Ember War.",
            "Ira Halefield",
            "时任族长",
            "House Halefield",
            "during the Ember War",
        ),
    ],
)
def test_history_has_its_own_direction_and_visible_evidence(body, subject, role, target, evidence):
    for terms in ([], extract_terms("纪事", body)):
        [row] = extract_relations("纪事", body, terms)
        assert (row["left"], row["predicate"], row["right"]) == (subject, role, target)
        assert evidence in body[row["start"] : row["end"]]


@pytest.mark.parametrize(
    "record",
    [
        "黎雾·灯杉（Ira Halefield）是历史上的一位灯杉城公爵和灯杉家族族长",
        "黎雾·灯杉（Ira Halefield），是历史上的一位灯杉城公爵、灯杉家族族长",
        "黎雾·灯杉（又名青蕊）是历史上的一位灯杉城公爵兼灯杉家族家主",
        "黎雾·灯杉（别名）是历史上的一位灯杉城公爵与灯杉家族族长",
        "黎雾·灯杉此前曾是灯杉城领主和灯杉家族族长",
        "黎雾·灯杉是历史上的一位灯杉家族族长",
    ],
)
def test_historical_biography_keeps_the_qualifier_out_of_the_person_and_place(record):
    text = f"🌱卷首。{record}。"
    for terms in ([], extract_terms("编年", text)):
        [row] = extract_relations("编年", text, terms)
        assert (row["left"], row["predicate"], row["right"]) == (
            "黎雾·灯杉",
            "曾任族长",
            "灯杉家族",
        )
        assert (row["left_kind"], row["right_kind"]) == ("person", "house")
        assert text[row["start"] : row["end"]] == record


@pytest.mark.parametrize(
    ("record", "role", "target", "kind"),
    [
        (
            "During the Ember War, Ira Halefield is the head of the Lantern Guild",
            "当时任职于",
            "Lantern Guild",
            "group",
        ),
        (
            "During the war, Ira Halefield is the head of House Halefield",
            "时任族长",
            "House Halefield",
            "house",
        ),
        (
            "Ira Halefield is the head of House Halefield during the 1780s",
            "时任族长",
            "House Halefield",
            "house",
        ),
        (
            "During the first reign of Queen Lira Mistpine, Ira Halefield is the head of the Lantern Guild",
            "当时任职于",
            "Lantern Guild",
            "group",
        ),
        (
            "During the Ember War, Ira Halefield was the head of House Halefield",
            "曾任族长",
            "House Halefield",
            "house",
        ),
        (
            "Ira Halefield is the former head of House Halefield during the Ember War",
            "曾任族长",
            "House Halefield",
            "house",
        ),
        (
            "During the Ember War, Ira Halefield is the former head of the Lantern Guild",
            "曾任职于",
            "Lantern Guild",
            "group",
        ),
        (
            "Historically, Ira Halefield is the head of House Halefield during the Ember War",
            "曾任族长",
            "House Halefield",
            "house",
        ),
    ],
)
def test_during_marks_a_period_but_does_not_override_an_explicit_past(record, role, target, kind):
    text = f"By the quay. {record}."
    for terms in ([], extract_terms("Ledger", text)):
        [row] = extract_relations("Ledger", text, terms)
        assert (row["left"], row["predicate"], row["right"]) == ("Ira Halefield", role, target)
        assert (row["left_kind"], row["right_kind"]) == ("person", kind)
        assert text[row["start"] : row["end"]] == record


def test_a_different_officeholder_does_not_inherit_the_historical_qualifier():
    prior = "黎雾·灯杉是历史上的一位灯杉城公爵和灯杉家族族长"
    other = "安荷·星杉是星杉家族的现任族长"
    assert facts(f"{prior}，{other}。") == {
        ("黎雾·灯杉", "曾任族长", "灯杉家族"): prior,
        ("星杉家族", "现任族长", "安荷·星杉"): other,
    }


@pytest.mark.parametrize(
    "body",
    [
        "历史上，黎雾·灯杉不是灯杉家族的族长。",
        "据传黎雾·灯杉是历史上的一位灯杉城公爵、灯杉家族族长。",
        "黎雾·灯杉是历史上的一位灯杉城公爵、灯杉家族族长的侄女。",
        "黎雾·灯杉是历史上的一位灯杉城公爵。灯杉家族族长在港口。",
        "Ira Halefield might be the head of House Halefield during the Ember War.",
        "During the Ember War, Ira Halefield is not the head of House Halefield.",
        "During the Ember War, the head of House Halefield met Ira Halefield.",
        "During the Ember War, Ira Halefield is the head of House Halefield, but only in a dream.",
        "During a debate about leadership, Ira Halefield is the head of House Halefield.",
    ],
)
def test_no_headship_from_hearsay_negation_or_simple_proximity(body):
    assert not facts(body)


@pytest.mark.parametrize(
    "text",
    [
        "Ira Halefield is the head of House Halefield. Others fought during the Ember War.",
        "Ira Halefield is the head of House Halefield, Lysa Halefield fought during the Ember War.",
        "During the Ember War, Lysa Halefield retired, Ira Halefield is the head of House Halefield.",
    ],
)
def test_unrelated_past_does_not_change_an_office(text):
    rows = facts(text)
    assert set(rows) == {("House Halefield", "族长", "Ira Halefield")}
    assert "Ember War" not in next(iter(rows.values()))


def test_defeat_of_another_subject_and_prior_history_are_not_current_rule():
    text = "历史上，玉槐家族统治月风郡。灯杉家族统治竹镜郡，玉槐家族战败。"
    rows = facts(text)
    assert set(rows) == {("玉槐家族", "曾统治", "月风郡"), ("灯杉家族", "统治", "竹镜郡")}


def test_an_oversized_history_qualifier_never_falls_back_to_an_undated_role():
    title = "Windbreak Manor Hill"
    names = " ".join([title] * 2)
    text = (
        f"Ira Halefield is the head of House Halefield, Lord of {names}, "
        f"Protector of {names}, and Warden of {names} during the Ember War."
    )
    assert len(text) > 200 and not facts(text)


def test_a_long_unparsed_period_affects_only_the_immediately_following_office():
    later = "Ira Halefield is the head of House Halefield"
    text = (
        f"During {'the long summer ' * 30}, Lysa Mistpine is the head of House Mistpine, {later}."
    )
    assert facts(text) == {("House Halefield", "族长", "Ira Halefield"): later}


def test_past_voice_retains_the_full_span_and_no_other_translation():
    text = "过去，岩雨郡曾由榆冠家族统治。"
    assert facts(text) == {("榆冠家族", "曾统治", "岩雨郡"): text[:-1]}
    assert not facts("历史上，岩雨郡的统治者众多。")
    assert not facts("During the Ember War, the council discussed the head of House Halefield.")
    assert not facts("榆冠家族（Lantern Guild）是一个古老家族。", "榆冠家族")
