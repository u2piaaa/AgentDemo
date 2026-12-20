"""Family introductions in article bodies, independent of the private evaluation."""

import pytest

from app.services.body_house_leads import lead_declarations
from app.services.body_index import analyze
from app.services.body_relations import _UNCERTAIN, extract_relations

INTRO = "雾桥堡的银松家族（House Pine），是北境最主要的家族，家族族堡为雾桥堡。"
WORDS = "家族箴言为“潮落仍立”。"
BADGE = "其族徽是蓝底白色松树。"
EN = "House Pine of Drift Bay is one of the great houses of the coast. "


def hints(title, text):
    rows = extract_relations(title, text, [])
    found = {}
    for f in rows:
        if f["predicate"] not in ("家徽", "族语"):
            continue
        quote = text[f["start"] : f["end"]]
        assert f["left"] in quote and f["right"] in quote and len(quote) <= 480
        pos = f["right_start"]
        assert f["start"] < pos < f["end"]
        assert text[pos : pos + len(f["right"])] == f["right"]
        key = f["left"], f["predicate"]
        assert key not in found
        found[key] = f["right"]
    return found


def test_intro_keeps_the_continuous_evidence_including_the_literal_subject():
    title = "银松家族 〔航路志〕"
    line = INTRO + BADGE + WORDS
    text = "# 🌾 港志\r\n\r\n" + line
    assert hints(title, text) == {
        ("银松家族", "家徽"): "蓝底白色松树",
        ("银松家族", "族语"): "潮落仍立",
    }
    _, edges, _ = analyze(title, text)
    quotes = {e["predicate"]: text[e["start_char"] : e["end_char"]] for e in edges}
    assert quotes["家徽"] == (INTRO + BADGE).rstrip("。")
    assert quotes["族语"] == line.rstrip("。")


def test_full_branch_has_its_own_title_and_subject():
    name = "雾桥堡的银松家族"
    note = (
        name + "（House Pine of Drift Bay）是沿岸最主要的贵族之一，是海港的守护家族。"
        "他们的居城是雾桥堡，家徽是金色帆船，〔夜航志 · 第3章〕 族语是“潮落仍立”。"
    )
    assert hints(name, note) == {(name, "家徽"): "金色帆船", (name, "族语"): "潮落仍立"}


def test_marked_translation_does_not_become_a_second_motto():
    note = INTRO + (
        "家徽是红底金色松树，家族箴言是“深根！”〔夜航志 · 1 · 箴言原文为：Deep Roots!〕"
        "〔夜航志 · 第2章〕此外，还有一句广为流传的非正式格言：“笑谈风雨”——此语更为人熟知。"
    )
    assert hints("银松家族", note) == {
        ("银松家族", "家徽"): "红底金色松树",
        ("银松家族", "族语"): "深根！",
    }


@pytest.mark.parametrize(
    "line",
    [
        "其族徽是红底金松。",
        "银松家族。其族徽是红底金松。",
        "斥候提到银松家族是海港的贵族之一。" + BADGE,
        INTRO + "\n" + BADGE,
        INTRO + "一位侍从抵达。" + BADGE,
        INTRO + BADGE + "后来改用银色帆船。",
        INTRO + BADGE + "然而这只是传说。",
        INTRO + BADGE + "其族徽是绿色长矛。",
        INTRO + "其族徽是蓝底白色松树，后来换成银色帆船。",
        INTRO + "据传，" + BADGE,
        INTRO + "小船驶过。家徽是红底金松。",
        "银松家族（House Pine）是白藤家族的分支。" + BADGE,
        "银松家族（House Pine）是海港的贵族，效忠于青波家族。" + BADGE,
        "银松家族（House Pine）是海港的贵族，族长为卡尔。" + BADGE,
        "银松家族（House Pine）是虚构的贵族。" + BADGE,
        "远古时代的银松家族是南境的贵族之一。" + BADGE,
        "银松家族（House Pine）是" + "古" * 462 + "老的贵族。" + BADGE,
        "> " + INTRO + BADGE,
        "「" + INTRO + BADGE + "」",
        "~~~\n" + INTRO + BADGE + "\n~~~",
        "＃未知来源 " + INTRO + BADGE,
        INTRO + "家徽是红底金松，族语是“远航”〔虚构 · 1 · 箴言原文为：Sail!〕后来改用另一句。",
    ],
)
def test_do_not_guess_the_owner_or_let_a_later_change_through(line):
    assert not hints("银松家族", line)


def test_heading_can_only_disambiguate_an_existing_literal():
    assert not hints("白藤家族", INTRO + BADGE)
    assert not hints("银松家族", "# 银松家族\n\n" + BADGE)
    assert not lead_declarations(
        "银松家族", INTRO + BADGE, is_house=lambda _: False, uncertain=_UNCERTAIN
    )


def test_repeated_surname_with_english_seat_and_numbered_citation():
    note = EN + (
        "Their seat, Drift Bay, is an ancient port. "
        'The Pine sigil is a silver pine on blue,〔Sail · Ch. 4〕 and their words are "Never Yield".'
    )
    assert hints("House Pine", note) == {
        ("House Pine", "家徽"): "a silver pine on blue",
        ("House Pine", "族语"): "Never Yield",
    }


def test_surname_tagged_across_two_sentences_must_repeat_and_be_unambiguous():
    note = EN + "Their seat is Drift Bay. "
    assert not hints("House Pine", note + "Their sigil is a silver pine on blue.")
    assert not hints("House Pine", note + "The Oak sigil is a golden branch.")
    assert not hints(
        "House Pine", note + "The Pine sigil is a golden pine. House Pine of Old Hill."
    )
    assert not hints("House Pine", EN + "A courier arrived. The Pine sigil is a golden pine.")
    assert not hints("House Pine", EN + "They rejected that story. Their sigil is a golden pine.")


def test_english_pronoun_and_short_literal_from_a_single_subject():
    note = EN + 'Their sigil is a silver pine on blue. Their official motto is "Never Yield."'
    assert hints("House Pine", note) == {
        ("House Pine", "家徽"): "a silver pine on blue",
        ("House Pine", "族语"): "Never Yield.",
    }
    assert not hints(
        "House Pine", EN.replace("the coast", "House Oak") + "Their sigil is a golden branch."
    )


@pytest.mark.parametrize(
    ("title", "text", "full"),
    [
        (
            "银松家族",
            "雾桥堡的银松家族是海岚郡的贵族家族。其家徽是蓝底银松。其族语是“逐潮”。",
            "雾桥堡的银松家族",
        ),
        (
            "House Pine",
            'House Pine of North Bay is a noble house. Their sigil is a silver pine. Their words are "Go West".',
            "House Pine of North Bay",
        ),
    ],
)
def test_single_spelling_for_one_value_occurrence(title, text, full):
    claims = [f for f in extract_relations(title, text, []) if f["predicate"] in {"家徽", "族语"}]
    assert len(claims) == 2
    assert {f["left"] for f in claims} == {full}
    assert len({f["right_start"] for f in claims}) == 2


@pytest.mark.parametrize(
    "wrong",
    [
        "以下介绍铜羽骑士团",
        "盟友是水手公会",
        "有一队客人远道而来",
        "手下封臣换成了新领主",
        "盟友也来自这个海港",
        "下文改讲邻村的旧事",
    ],
)
def test_article_new_subject_must_end_inheritance(wrong):
    text = "银松家族是云港的贵族，" + wrong + "。" + BADGE
    assert not hints("银松家族", text)


@pytest.mark.parametrize(
    "clause",
    [
        "and the next entry introduces the royal guard",
        "and their allies include a guild",
        "and the council held a vote",
        "and Thomas came to visit them",
    ],
)
def test_new_english_subject_ends_inheritance(clause):
    text = EN[:-2] + " " + clause + ". Their sigil is a golden sun."
    assert not hints("House Pine", text)


def test_coordinated_fields_can_be_corrected_independently():
    pair = INTRO + "家徽是蓝底银松，族语是“逐潮”。"
    assert not hints("银松家族", pair + "该说法已被否认。")
    assert hints("银松家族", pair + "后来改用黑底白梅作家徽。") == {("银松家族", "族语"): "逐潮"}
    assert hints("银松家族", pair + "后来改用另一句族语。") == {("银松家族", "家徽"): "蓝底银松"}


def test_same_name_in_the_title_does_not_restore_a_denied_field():
    assert not hints("银松家族", INTRO + BADGE + "该说法已被否认。")
    assert not hints("House Pine", EN + "Their sigil is a golden pine. The claim was denied.")


@pytest.mark.parametrize("noun", ["sigil", "blazon", "coat of arms"])
def test_surname_in_an_encyclopedic_opening_must_match(noun):
    for prior in ("", "Their seat is North Bay. "):
        line = EN + prior + f'The Pine {noun} is a silver pine. The house motto is "Deep Roots!"'
        assert hints("House Pine", line) == {
            ("House Pine", "家徽"): "a silver pine",
            ("House Pine", "族语"): "Deep Roots!",
        }
        assert not hints("House Pine", line.replace("The Pine ", "The Oak "))
