"""Literal family insignia and words with recoverable, original evidence."""

import pytest

from app.services.body_relations import extract_relations
from app.services.body_terms import extract_terms


def fields(text, title="", terms=None):
    return [
        row
        for row in extract_relations(title, text, terms or [])
        if row["predicate"] in {"家徽", "族语"}
    ]


@pytest.mark.parametrize(
    "sentence,house,emblem,words",
    [
        ("涟松家族的家徽是蓝底银松。其族语是“守潮不退”。", "涟松家族", "蓝底银松", "守潮不退"),
        (
            "白河堡的涟松家族（House Mist）是青雾郡的一支贵族家族。其族徽是蓝底银松，〔短注〕族语是“永不退却”。",
            "白河堡的涟松家族",
            "蓝底银松",
            "永不退却",
        ),
        (
            "漣松家族（House Mist）是青霧郡的主要家族，家徽是藍底銀松，家族箴言是「潮落亦前行」。",
            "漣松家族",
            "藍底銀松",
            "潮落亦前行",
        ),
        (
            "涟松家族是一个古老的贵族家族。他们的族徽是银松。家族箴言为“守潮，守信”。",
            "涟松家族",
            "银松",
            "守潮，守信",
        ),
        (
            "漣松家族是青霧郡的貴族家族。其族徽是藍底銀松。家族箴言為『風雨無阻』。",
            "漣松家族",
            "藍底銀松",
            "風雨無阻",
        ),
        (
            'House Mist’s heraldry consists of a silver pine on blue, and their house words are "Never Yield."',
            "House Mist",
            "a silver pine on blue",
            "Never Yield.",
        ),
        (
            "House Mist's sigil shows a silver pine. Their official motto is “No Tide May Break Us.”",
            "House Mist",
            "a silver pine",
            "No Tide May Break Us.",
        ),
        (
            'House Mist is a noble house. Their sigil is a silver pine on a blue field. Their words are "Keep the Tide".',
            "House Mist",
            "a silver pine on a blue field",
            "Keep the Tide",
        ),
        (
            'House Mist is a noble house in the North. Their sigil is a silver pine. Their official motto is "Stand Firm."',
            "House Mist",
            "a silver pine",
            "Stand Firm.",
        ),
    ],
)
def test_current_fields_bind_one_house_and_preserve_literal_positions(
    sentence, house, emblem, words
):
    before = "📜 卷首\r\n  "
    text = before + sentence
    for hints in ([], extract_terms("", text)):
        rows = fields(text, terms=hints)
        assert [(r["predicate"], r["right_kind"], r["right"]) for r in rows] == [
            ("家徽", "object", emblem),
            ("族语", "culture", words),
        ]
        for row in rows:
            assert row["left"] == house and row["left_kind"] == "house"
            start, end, value = row["start"], row["end"], row["right_start"]
            assert start == len(before) and start < value < end <= start + 480
            assert text[value : value + len(row["right"])] == row["right"]
            assert house in text[start:end] and row["right"] in text[start:end]
            if row["predicate"] == "族语":
                assert text[end - 1] in '"”」』'


@pytest.mark.parametrize(
    "text,expected",
    [
        ("银松家族的家徽是蓝底白色松树。", "蓝底白色松树"),
        ("银松家族的族语是“潮落仍立”。", "潮落仍立"),
        ('House Mist\'s words are "Never Yield."', "Never Yield."),
        ("House Mist's motto is Keep the Tide.", "Keep the Tide"),
        ("涟松家族的族语为守潮前行。", "守潮前行"),
        ("银松家族的家徽是银松。", "银松"),
    ],
)
def test_single_field_starts_at_value_not_in_the_house_name(text, expected):
    (row,) = fields(text)
    assert row["right"] == expected
    assert row["right_start"] == text.rindex(expected)


@pytest.mark.parametrize(
    "text",
    [
        "其家徽为银松。",
        "他们的族语是“踏浪”。",
        "Their sigil is a silver pine.",
        "涟松家族与灰鸥家族结盟。其族徽是蓝底银松。",
        "涟松家族是灰鸥家族的旁支。其家徽是蓝底银松。",
        "涟松家族是灰鸥家族在青雾郡的贵族家族。其族徽是蓝底银松。",
        "涟松家族的家徽为蓝底银松。该家族后来改用白羽。",
        "涟松家族的家徽是蓝底银松。后来改成红日。",
        "涟松家族的家徽是银松或绿水。",
        "涟松家族的家徽是蓝色的。",
        "涟松家族的家徽是银松已被淘汰。",
        "涟松家族的家徽是银松。此后改为金色海鸥。",
        "涟松家族的家徽是蓝底银松但已废弃。",
        "涟松家族的家徽是蓝底银松。其族徽为红日。",
        "涟松家族的族语是“灰鸥家族向涟松家族宣战”。",
        "涟松家族的族语是“https://invalid.test/”。",
        "涟松家族的族语尚未公布。",
        "涟松家族是青雾郡的贵族家族。灰鸥·木桥抵达港口。其族徽是蓝底银松。",
        "涟松家族是青雾郡的贵族家族。\n其族徽是蓝底银松。",
        "涟松家族是青雾郡的贵族家族。〔另一家族〕其族徽是蓝底银松。",
        "臣民相信涟松家族的家徽是蓝底银松。",
        "涟松家族的家徽不是蓝底银松。",
        "涟松家族的家徽曾是银松，后来改为银月。",
        "涟松家族的家徽是蓝底银松，后来改为银月。",
        "涟松家族的家徽是银松，与灰鸥家族共用。",
        "涟松家族的家徽是银松，另有一说。",
        "涟松家族的家徽是“蓝底银松”。",
        "涟松家族的族语并非“守潮不退”。",
        "涟松家族的族语是“守潮不退」。",
        "“涟松家族的家徽是银松。涟松家族的族语为『守潮』。”",
        "据传，涟松家族的族语是“守潮不退”。",
        "涟松家族的族语是“守潮不退”，他却否认了。",
        "涟松家族的族语是“守潮不退”吗？",
        "> 涟松家族的家徽是银松。",
        "# 涟松家族的家徽是银松。",
        "~~~\n涟松家族的家徽是银松。\n~~~",
        "House Mist and House Elm share a sigil. Their sigil is a silver pine.",
        "House Mist is sworn to House Elm. Their words are “Hold Fast”.",
        "House Mist is a noble house. A rider returns. Their sigil is a silver pine.",
        "House Mist is a noble house.\r\nTheir official motto is “Never Yield.”",
        "House Mist's former sigil is a silver pine.",
        "House Mist's sigil was a silver pine.",
        "House Mist's sigil is a silver pine, shared with House Elm.",
        "House Mist's sigil is a silver pine, but was changed to a golden moon.",
        "House Mist's words are allegedly “Never Yield.”",
        "House Mist's words are not “Never Yield.”",
        "House Mist's motto is “Never Yield.” according to a witness.",
        "House Mist's sigil is unknown.",
        "House Mist is a noble house of House Elm. Their motto is Keep the Tide.",
        "House Mist's motto is None Known.",
        "House Mist's motto is Nothing Known.",
        "House Mist's sigil is a silver pine or a green moon.",
        "House Mist's sigil is a silver pine sometimes.",
        "House Mist's sigil is a red mark that shows its allegiance.",
        "House Mist's motto is “Unknown”.",
        "House Mist's sigil is a silver pine worn by the duke.",
        "House Mist's sigil is a silver pine. It was later replaced.",
        "House Mist's sigil is a silver pine. Their sigil is a golden rose.",
        "“House Mist's sigil is a silver pine.”",
    ],
)
def test_titles_hints_and_ambiguous_associations_are_not_evidence(text):
    for title in ("House Mist", "涟松家族"):
        assert not fields(text, title, [{"label": title, "kind": "house"}])
        assert not fields(text, title, extract_terms(title, text))


def test_duplicate_or_long_input_cannot_infer_omitted_subjects():
    first = "涟松家族的家徽是蓝底银松。"
    rows = fields(first * 500)
    assert len(rows) == 1 and rows[0]["start"] == 0
    text = "涟松家族是青雾郡的贵族家族。" + " " * 480 + "其家徽是蓝底银松。"
    assert not fields(text)
    assert not fields("山" * 100_000 + first)
    assert not fields("House Mist's words are “" + "W" * 150 + "”.")
    assert not fields(first, "初稿")
    assert not fields("涟松家族是青雾郡的贵族家族。\0其家徽是蓝底银松。")


def test_motto_period_and_possessives_are_inside_the_quote():
    text = 'House Mist’s words are "Keep the Mariner’s Watch." Their sigil is a silver pine.'
    rows = fields(text)
    assert [r["right"] for r in rows] == ["Keep the Mariner’s Watch.", "a silver pine"]
    assert text[rows[0]["end"] - 1] == '"'
    assert rows[1]["start"] == 0
    assert text[rows[1]["right_start"] : rows[1]["end"]] == "a silver pine"


def test_literal_declarations_respect_the_existing_total_fact_limit():
    declarations = [
        f"House Mist{chr(97 + i // 26)}{chr(97 + i % 26)}'s sigil is a silver pine."
        for i in range(50)
    ]
    text = "涟松家族联合灰鸥家族。" + " ".join(declarations)
    rows = extract_relations("", text, [])
    assert len(rows) == 40
    assert rows[0]["predicate"] == "联合"
    assert [r["left"] for r in rows[1:]] == [s.partition("'")[0] for s in declarations[:39]]


def test_an_earlier_branch_claim_is_not_a_new_owner_or_a_cross_paragraph_link():
    text = "云河堡的涟松家族的家徽是蓝底白桦。\n白枫堡的涟松家族的家徽是银松。其族语是“守潮”。"
    rows = fields(text)
    assert [(r["left"], r["right"]) for r in rows] == [
        ("云河堡的涟松家族", "蓝底白桦"),
        ("白枫堡的涟松家族", "银松"),
        ("白枫堡的涟松家族", "守潮"),
    ]
    assert rows[-1]["start"] == text.index("白枫堡")


@pytest.mark.parametrize("name", ["纹章", "紋章", "家族徽章", "家族纹章", "家族紋章"])
def test_synonyms_still_need_a_literal_visual_description(name):
    text = f"银松家族的{name}是黑底红色三棵松树。"
    (row,) = fields(text)
    assert (row["left"], row["predicate"], row["right"]) == ("银松家族", "家徽", "黑底红色三棵松树")
    assert not fields(f"银松家族的{name}据说是黑底红色三棵松树。")


@pytest.mark.parametrize(
    "image",
    [
        "a red pine on white, over blue",
        "a red pine on white, surrounded by a green base and chief",
        "a silver pine on a blue field, surrounded by a golden border",
        "a red pine, casting silver shadows on black",
        "a silver bird, breathing blue flames on white",
    ],
)
def test_shield_position_descriptions_are_part_of_the_literal(image):
    for tail in (".", ', and their house words are "Keep Watch."'):
        text = f"House Mist's sigil is {image}{tail}"
        row, *rest = fields(text)
        assert row["right"] == image == text[row["right_start"] : row["end"]]
        assert [r["right"] for r in rest] == ([] if tail == "." else ["Keep Watch."])


@pytest.mark.parametrize(
    "sentence,words",
    [
        (
            'House Mist\'s sigil is a silver pine on blue and their house words are "By Tide."',
            "By Tide.",
        ),
        (
            'House Mist is a noble house. Their sigil is a silver pine on blue and their words are "By Tide."',
            "By Tide.",
        ),
        (
            'House Mist\'s heraldry consists of a silver pine on blue, and their house words are "Low Tide!", which are rarely mentioned.',
            "Low Tide!",
        ),
        (
            'House Mist\'s sigil is a silver pine on blue, and their house words are "By Tide." The head of House Mist lives in the hills.',
            "By Tide.",
        ),
        (
            "House Mist's sigil is a silver pine on blue, and their house words are “By Tide.” House Elm lives inland.",
            "By Tide.",
        ),
        (
            'House Mist\'s sigil is a silver pine on blue, and their words are "By Tide."〔航路 · Ch. 2〕 The head of House Mist lives inland.',
            "By Tide.",
        ),
    ],
)
def test_english_clauses_keep_their_verbatim_endpoints(sentence, words):
    rows = fields(sentence)
    assert [r["right"] for r in rows] == ["a silver pine on blue", words]
    for row in rows:
        assert row["start"] == 0
        assert row["right_start"] == sentence.index(row["right"])
        assert row["end"] == row["right_start"] + len(row["right"]) + (row["predicate"] == "族语")


@pytest.mark.parametrize(
    "prefix",
    [
        "The rulers’ halls were gone. The kings' roads remain.\r\n",
        "A note about the kings' roads. ",
        "〔港湾纪事 · Ch. 1〕",
        "A previous event.〔港湾纪事 · Ch. 1〕 ",
    ],
)
def test_possessives_and_chapter_numbers_do_not_consume_the_next_statement(prefix):
    text = prefix + "House Mist's sigil is a red pine〔港湾纪事 · Ch. 3〕."
    (row,) = fields(text)
    assert row["start"] == len(prefix)
    assert text[row["right_start"] : row["end"]] == "a red pine"


@pytest.mark.parametrize("note", ["〔港湾纪事 · 第2章〕", "〔港湾纪事 · Ch. 1〕"])
def test_numbered_citations_are_inert_between_fields(note):
    text = f"银松家族的族徽是蓝底银松，{note}家族箴言为“潮落仍立”{note}。"
    image, words = fields(text)
    assert image["right"] == "蓝底银松" and words["right"] == "潮落仍立"
    assert text[words["start"] : words["end"]] == text.removesuffix(note + "。")
    assert text[words["right_start"] : words["end"]] == "潮落仍立”"


@pytest.mark.parametrize(
    "text",
    [
        "House Mist's sigil is a red pine, over blue waters ruled by another family.",
        "House Mist's sigil is a red pine, surrounded by the warriors of House Elm.",
        "House Mist's sigil is a red pine, casting silver shadows on the queen.",
        "House Mist's sigil is a silver bird, breathing blue flames on white until a redesign.",
        "House Mist's sigil is a silver bird, carrying a message from the duke.",
        "House Mist's sigil is a silver bird, breathing blue flames on white, according to a rival.",
        "House Mist's sigil is a red pine, surrounded by a green base and chief, but recently changed.",
        'House Mist\'s sigil is a silver pine and their words may be "Hold Fast."',
        'House Mist\'s words are "Hold Fast!", which are disputed.',
        'House Mist\'s words are "Hold Fast." according to their rivals.',
        'House Mist\'s words are "Hold Fast." It was later replaced.',
        'House Mist\'s words are "Hold Fast." The claim was later denied.',
        "'The kings' roads are broad. House Mist's sigil is a red pine.'",
        "‘The rulers’ supply wagons were late. House Mist's sigil is a red pine.’",
        "〔城中传闻 · 第3章〕银松家族的纹章是黑底红色三棵松树。",
        'He said, "House Mist\'s sigil is a red pine." The head of House Mist agreed.',
        "'House Mist's sigil is a red pine. House Elm's sigil is a green pine.'",
        "银松家族的家徽是蓝底松树，〔这是伪称〕族语是“潮落仍立”。",
        "〔港湾纪事 · Ch. 1. House Mist's sigil is a green pine. End.〕",
        "〔说明。银松家族的纹章是黑底三棵松树。〕",
        "“旁人写道。〔字典 · Ch. 1〕银松家族的纹章是黑底三棵松树。”",
    ],
)
def test_compound_descriptions_require_limited_connectors_and_no_nested_claims(text):
    assert not fields(text)


@pytest.mark.parametrize(
    "claim,notice",
    [
        ("秋峪家族的家徽是白底青叶。", "该说法已被否认。"),
        ("秋峪家族的族语是“乘风”。", "后来证实这是误传。"),
        ("秋峪家族的家徽是白底青叶。", "但这一说法是谣言。"),
        ("秋峪家族的家徽是白底青叶。其族语为“乘风”。", "此说法不实。"),
        ("秋峪家族的家徽是白底青叶，族语为“乘风”。", "後來證實這是謠言。"),
        ("House Blueglen's sigil is a red leaf.", " This claim is false."),
        (
            'House Blueglen\'s words are "Sail." Their sigil is a red leaf.',
            " The claim was denied.",
        ),
        (
            'House Blueglen\'s sigil is a red leaf. Their words are "Sail."',
            " However, that was a rumor.",
        ),
    ],
)
def test_a_disputed_statement_cannot_confirm_any_of_its_fields(claim, notice):
    assert not fields(claim + notice)


@pytest.mark.parametrize(
    "claim,notice,kept",
    [
        ("斜雨家族的家徽是蓝底银叶。其族语为“乘风”。", "后来改用红底白兰作家徽。", "族语"),
        ("斜雨家族的家徽是蓝底银叶。其族语为“乘风”。", "他们的家徽已经改为紫色帆船。", "族语"),
        ("斜雨家族的族语为“乘风”。其家徽是蓝底银叶。", "其族语改为“归舟”。", "家徽"),
        ("斜雨家族的家徽是蓝底银叶，族语是“乘风”。", "其家徽并非蓝底银叶。", "族语"),
        ("斜雨家族的家徽是蓝底银叶。", "其族语已被废弃。", "家徽"),
        ("斜雨家族的族语是“乘风”。", "其家徽后来改用银船。", "族语"),
        (
            'House Blueglen\'s words are "Sail." Their sigil is a red leaf.',
            " They later changed their motto.",
            "家徽",
        ),
        (
            'House Blueglen\'s sigil is a red leaf. Their words are "Sail."',
            " Their sigil was later replaced.",
            "族语",
        ),
        (
            'House Blueglen\'s sigil is a red leaf, and their words are "Sail."',
            " This motto is disputed.",
            "家徽",
        ),
        ("House Blueglen's sigil is a red leaf.", " Their official motto was changed.", "家徽"),
        ("斜雨家族的家徽是蓝底银叶。其族语为“乘风”。", "其家徽后来改用银船，族语依旧。", "族语"),
        (
            'House Blueglen\'s words are "Sail." Their sigil is a red leaf.',
            " The motto was disputed, but their sigil remains.",
            "家徽",
        ),
    ],
)
def test_an_explicit_correction_withdraws_only_the_named_field(claim, notice, kept):
    text = "📜 序。\r\n" + claim + notice
    (row,) = fields(text)
    assert row["predicate"] == kept
    assert row["start"] == len("📜 序。\r\n")
    assert row["end"] <= text.index(notice)
    assert text[row["right_start"] : row["right_start"] + len(row["right"])] == row["right"]


@pytest.mark.parametrize(
    "notice",
    [
        "翌日另有纪事。该说法已被否认。",
        "翡蓝家族的家徽改为银杉。",
        "\n该说法已被否认。",
        "其族长换了徽章上的绳结。",
    ],
)
def test_other_subjects_and_paragraphs_do_not_retract_a_fact(notice):
    assert fields("斜雨家族的家徽是蓝底银叶。" + notice)[0]["right"] == "蓝底银叶"


@pytest.mark.parametrize(
    "notice",
    [
        "更为重要的是城防。",
        "非常多的船只来访。",
        "他们否认了入侵的消息。",
        "不是每个领主都会出席。",
    ],
)
def test_a_different_topic_is_not_a_correction(notice):
    assert fields("斜雨家族的家徽是蓝底银叶。" + notice)[0]["right"] == "蓝底银叶"


@pytest.mark.parametrize(
    "notice", ["They changed course.", "They denied the ambush.", "It was not their only victory."]
)
def test_an_unrelated_english_action_preserves_the_emblem(notice):
    assert fields("House Blueglen's sigil is a red leaf. " + notice)[0]["right"] == "a red leaf"


@pytest.mark.parametrize(
    "sentence,house,role,literal",
    [
        (
            "The sigil of House Pine is a white tower, with a fire on the top.",
            "House Pine",
            "家徽",
            "a white tower, with a fire on the top",
        ),
        (
            "The heraldry of House Wrens consists of a silver arch.",
            "House Wrens",
            "家徽",
            "a silver arch",
        ),
        ('The words of House Pine are "Hold the Shore."', "House Pine", "族语", "Hold the Shore."),
        (
            "The motto of House Pine of Grayfall is “Rise Again!”",
            "House Pine of Grayfall",
            "族语",
            "Rise Again!",
        ),
        ("House Pine's blazon is a silver gate.", "House Pine", "家徽", "a silver gate"),
        (
            "House Pine's sigil depicts a running fox, red on green.",
            "House Pine",
            "家徽",
            "a running fox, red on green",
        ),
        (
            "House Pine's heraldry shows a silver mast, outlined against a green disc on a red field.",
            "House Pine",
            "家徽",
            "a silver mast, outlined against a green disc on a red field",
        ),
        (
            "House Pine’s blazon is a soaring tern, outlined against a white moon on a blue field.",
            "House Pine",
            "家徽",
            "a soaring tern, outlined against a white moon on a blue field",
        ),
        ("银松家族的箴言为：守望海岸。", "银松家族", "族语", "守望海岸"),
        ("銀松家族的族語則是：「守望海岸」。", "銀松家族", "族语", "守望海岸"),
        ("银松家族的家族族徽是白底青松。", "银松家族", "家徽", "白底青松"),
        ("銀松家族是貴族家族。家族的紋章是白底青松。", "銀松家族", "家徽", "白底青松"),
        ("银松家族是贵族家族。他们族徽是白底青松。", "银松家族", "家徽", "白底青松"),
    ],
)
def test_named_current_declarations_preserve_both_literal_spans(sentence, house, role, literal):
    before = "⚓ 序。\r\n  "
    text = before + sentence
    (row,) = fields(text)
    assert (row["left"], row["predicate"], row["right"]) == (house, role, literal)
    assert row["start"] == len(before)
    assert row["right_start"] == text.rindex(literal)
    end = row["right_start"] + len(literal)
    assert text[end : row["end"]] in ("", '"', "”", "」")
    assert house in text[row["start"] : row["right_start"]]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("银松家族的纹章是蓝底银松；箴言为：乘风而行。", ["蓝底银松", "乘风而行"]),
        ("银松家族的家族族徽是蓝底银松; 家族箴言则是“乘风而行”。", ["蓝底银松", "乘风而行"]),
        ("銀松家族的紋章是藍底銀松；族語則為「乘風而行」。", ["藍底銀松", "乘風而行"]),
        (
            "The sigil of House Pine is a white tower; their house motto is “Stand Firm.”",
            ["a white tower", "Stand Firm."],
        ),
        (
            'The blazon of House Pine is a red fern, and their house words are "No Retreat."',
            ["a red fern", "No Retreat."],
        ),
    ],
)
def test_related_clauses_do_not_require_repeating_the_owner(text, expected):
    rows = fields(text)
    assert [r["right"] for r in rows] == expected
    assert all(r["start"] == 0 and r["right_start"] == text.rindex(r["right"]) for r in rows)
    assert text[: rows[0]["end"]].endswith(expected[0])


@pytest.mark.parametrize(
    "suffix", ["他们的箴言未在书中提及过", "家族箴言书中并未提及", "其族語未於書中提及過"]
)
def test_explicit_absence_of_words_does_not_dispute_a_sigil(suffix):
    clause = "银松家族的家徽是蓝色松树"
    text = clause + "，" + suffix + "。"
    (row,) = fields(text)
    assert row["right"] == "蓝色松树" and text[: row["end"]] == clause
    assert not fields(text + "该家族的家徽已被否认。")


@pytest.mark.parametrize(
    "text",
    [
        "The former sigil of House Pine is a silver fern.",
        "The sigil of House Pine and House Mist is a silver fern.",
        "The sigil of House Pine was a silver fern.",
        "The sigil of House Pine is a silver fern. Their blazon was later replaced.",
        'The words of House Pine were "Keep Watch".',
        'The motto of House Pine are "Hold On".',
        'The words of House Pine is "Red River".',
        'It was said that the words of House Pine are "Keep Watch".',
        'The words of House Pine are "Keep Watch." This claim was denied.',
        '“The words of House Pine are "Keep Watch".”',
        "House Pine's blazon is a silver fern, red on green according to its rivals.",
        "House Pine's sigil depicts a silver fern, outlined against a noble from House Mist.",
        "House Pine's sigil depicts a silver fern, with a fire on the top before a redesign.",
        "银松家族的家徽是蓝色松树，他们的箴言未在书中提及过，但家徽也存疑。",
        "银松家族的纹章是蓝色松树；其家徽并非蓝色松树。",
        "银松家族的纹章是蓝色松树；箴言为：乘风而行。该说法已被否认。",
        "银松家族的家徽是否是蓝色松树，他们的箴言未在书中提及过。",
        "银松家族的纹章据说是银松；箴言为：乘风而行。",
        "银松家族与木棉家族同盟。家族的纹章是白底银松。",
        "家族的纹章是蓝底银叶；箴言为：乘风而行。",
        "他们族徽是蓝底银叶。",
    ],
)
def test_explicit_non_current_declarations_and_wrong_owners_are_rejected(text):
    assert not fields(text, "银松家族")


@pytest.mark.parametrize("tail", ["家徽尚未确定。", "其族徽存疑。", "其紋章未獲證實。"])
def test_named_uncertainty_after_the_motto_only_withdraws_the_emblem(tail):
    base = "银松家族的纹章是白底银叶"
    assert not fields(base + "，他们的箴言未在书中提及过。" + tail)
    (row,) = fields(base + "；箴言为：向海守望。" + tail)
    assert row["predicate"] == "族语" and row["right"] == "向海守望"


def test_adjacent_correction_applies_to_a_joined_declaration_but_not_a_new_topic():
    text = "银松家族的纹章是白底银叶；箴言为：向海守望。"
    assert not fields(text + "后来证明这个说法错误。")
    assert len(fields(text + "其纹章尚未确定是否用于城门。")) == 2
