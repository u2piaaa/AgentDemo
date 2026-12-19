"""A family name inside a report or an action is not necessarily its subject."""

import pytest

from app.services.body_relations import extract_relations
from app.services.body_terms import extract_terms


def readings(text: str, title: str = ""):
    # The term index is a hint. Even a clean pair of labels cannot establish a fact.
    labels = ("涟松家族", "灰鸥家族", "灰风家族", "漣松家族", "灰鷗家族", "灰風家族")
    hints = [{"label": word, "kind": "house"} for word in labels if word in text]
    for terms in ([], hints, extract_terms(title, text)):
        yield extract_relations(title, text, terms)


@pytest.mark.parametrize(
    "text",
    [
        "臣民相信涟松家族统治南境。",
        "臣民相信，涟松家族是南境的统治家族，其居城是白河堡。",
        "臣民深信漣松家族統治南境。",
        "臣民堅信，漣松家族統治南境。",
        "北岸人否认涟松家族与灰风家族结盟。",
        "北岸人否認，漣松家族與灰風家族結盟。",
        "传闻涟松家族的封地是白河堡。",
        "傳聞漣松家族的封地是白河堡。",
        "傳闻，涟松家族的封地是白河堡。",
        "长者猜测，涟松家族统治南境。",
        "公爵提议涟松家族联合灰鸥家族。",
        "族長提議，漣松家族向灰鷗家族宣戰。",
        "涟松家族是否联合灰鸥家族。",
        "北岸人声称，涟松家族向灰鸥家族宣战。",
        "北岸人稱，漣松家族向灰鷗家族宣戰。",
        "臣民否定，涟松家族联合灰鸥家族。",
        "北岸人臆断涟松家族统治南境。",
        "臣民以為，漣松家族統治南境。",
        "使者誤傳，漣松家族向灰鷗家族宣戰。",
        "北岸人要求，涟松家族向灰鸥家族宣战。",
        "涟松家族的封地应该是白河堡。",
        "北岸人計畫，漣松家族向灰鷗家族宣戰。",
        "北岸人支持，涟松家族统治南境。",
        "臣民聲言，漣松家族統治南境。",
        "臣民稱漣松家族與灰風家族結盟。",
        "北岸人主張，漣松家族聯合灰鷗家族。",
        "北岸人預計，漣松家族向灰鷗家族宣戰。",
        "北岸人拒絕漣松家族統治南境。",
        "假設漣松家族的封地是白河堡。",
        "使者請求，漣松家族對灰鷗家族宣戰。",
        "涟松家族联合灰鸥家族，随后双方都否认了消息。",
        "涟松家族并未向灰鸥家族宣战。",
        "涟松家族计划联合灰鸥家族。",
        "涟松家族的封地不是白河堡。",
        "使者问：“涟松家族联合灰鸥家族。涟松家族向灰鸥家族宣战。”",
        "漣松家族向灰鷗家族宣戰？",
    ],
)
def test_reports_doubts_quotes_and_denials_never_become_facts(text):
    for claims in readings(text):
        assert claims == []


@pytest.mark.parametrize(
    "text",
    [
        "议会支持涟松家族统治南境。",
        "北岸人拜访涟松家族与灰鸥家族结盟。",
        "支持白河堡的涟松家族是南境的统治家族。",
        "拜訪白河堡的漣松家族是南境的統治家族。",
        "邀请白河堡的涟松家族是南境的统治家族。",
        "南境由邀请白河堡的涟松家族统治。",
        "涟松家族与支持灰鸥家族结盟。",
        "浅月·竹镜效忠于拜访涟松家族。",
        "公爵涟松家族的封地是白河堡。",
        "涟松家族公爵与灰鸥家族结盟。",
        "涟松家族与灰鸥家族伯爵结盟。",
        "涟松家族的封地是白河堡公爵。",
        "涟松家族联合公爵灰鸥家族。",
        "涟松家族向族长灰鸥家族宣战。",
        "涟松家族向拜访灰鸥家族宣战。",
        "涟松家族与灰鸥家族向晚竹家族宣战。",
        "涟松家族联合灰鸥家族向晚竹家族宣战。",
        "涟松家族联合灰鸥家族及晚竹家族。",
        "涟松家族联合灰鸥家族的盟友。",
        "涟松家族向灰鸥家族宣战的理由。",
        "涟松家族联合涟松家族。",
        "涟松家族联合了家族。",
        "涟松家族联合及灰鸥家族。",
        "涟松家族向拟灰鸥家族宣战。",
    ],
)
def test_no_subject_repair_from_a_title_object_or_compound_action(text):
    for claims in readings(text):
        assert claims == []


@pytest.mark.parametrize("label", ["公爵涟松家族", "拜访涟松家族", "支持白河堡的涟松家族"])
def test_bad_heading_and_stale_term_hint_cannot_create_a_translation_or_ruling_claim(label):
    body = label + "（House Mistpine）是南境的统治家族。"
    hints = [{"label": label, "kind": "house"}, {"label": "南境", "kind": "region"}]
    assert extract_relations(label, body, hints) == []


@pytest.mark.parametrize(
    ("clause", "left", "predicate", "right"),
    [
        ("涟松家族联合灰鸥家族", "涟松家族", "联合", "灰鸥家族"),
        ("涟松家族联合了灰鸥家族", "涟松家族", "联合", "灰鸥家族"),
        ("漣松家族聯合灰鷗家族", "漣松家族", "联合", "灰鷗家族"),
        ("涟松家族向灰鸥家族宣战", "涟松家族", "宣战", "灰鸥家族"),
        ("灰鷗家族對漣松家族宣戰", "灰鷗家族", "宣战", "漣松家族"),
        ("灰鸥家族向涟松家族宣战了", "灰鸥家族", "宣战", "涟松家族"),
        ("涟松家族与灰鸥家族结盟", "涟松家族", "结盟", "灰鸥家族"),
        ("漣松家族與灰鷗家族結盟", "漣松家族", "结盟", "灰鷗家族"),
        (
            "白河堡的涟松家族联合松露港的灰鸥家族",
            "白河堡的涟松家族",
            "联合",
            "松露港的灰鸥家族",
        ),
        (
            "霧嶼港的月楓家族向漣松家族宣戰",
            "霧嶼港的月楓家族",
            "宣战",
            "漣松家族",
        ),
        (
            "白河堡的涟松家族是松露港的灰鸥家族的旁支",
            "松露港的灰鸥家族",
            "分支",
            "白河堡的涟松家族",
        ),
        ("涟松家族（House Mistpine）联合灰鸥家族", "涟松家族", "联合", "灰鸥家族"),
    ],
)
def test_direct_house_facts_keep_direction_and_exact_source_offsets(clause, left, predicate, right):
    prefix = "🪁 编年录\r\n臣民相信，涟松家族统治南境。  "
    text = prefix + clause + "。"
    for claims in readings(text):
        assert claims == [
            {
                "left": left,
                "left_kind": "house",
                "predicate": predicate,
                "right": right,
                "right_kind": "house",
                "start": len(prefix),
                "end": len(prefix) + len(clause),
            }
        ]
        assert text[claims[0]["start"] : claims[0]["end"]] == clause


def test_negation_ends_at_the_sentence_and_faith_is_not_speculation():
    text = "涟松家族的封地不是青河堡。涟松家族的封地是白河堡。涟松家族信奉白叶教。"
    for claims in readings(text):
        assert [(r["predicate"], r["right"], text[r["start"] : r["end"]]) for r in claims] == [
            ("封地", "白河堡", "涟松家族的封地是白河堡"),
            ("信奉", "白叶教", "涟松家族信奉白叶教"),
        ]


@pytest.mark.parametrize(
    ("clause", "house", "predicate", "place", "kind"),
    [
        ("涟松家族的封地并非白河堡，而是青河堡", "涟松家族", "封地", "青河堡", "place"),
        ("漣松家族的封地並非白河堡，而是青河堡", "漣松家族", "封地", "青河堡", "place"),
        ("涟松家族的驻地不是白河堡， 而是青河港", "涟松家族", "驻地", "青河港", "place"),
        ("漣松家族的駐地並非白河鎮, 而是青河島", "漣松家族", "驻地", "青河島", "place"),
        (
            "天星港的涟松家族的封地不是白河郡，而是青河郡",
            "天星港的涟松家族",
            "封地",
            "青河郡",
            "region",
        ),
    ],
)
def test_explicit_correction_returns_only_the_asserted_place_and_keeps_both_halves(
    clause, house, predicate, place, kind
):
    prefix = "🧭 编年录\r\n涟松家族的封地不是白河堡。  "
    text = prefix + clause + "  。"
    for claims in readings(text):
        assert claims == [
            {
                "left": house,
                "left_kind": "house",
                "right": place,
                "right_kind": kind,
                "predicate": predicate,
                "start": len(prefix),
                "end": len(prefix) + len(clause),
            }
        ]
        assert text[claims[0]["start"] : claims[0]["end"]] == clause


@pytest.mark.parametrize(
    "text",
    [
        "涟松家族的封地并非白河堡。",
        "涟松家族的封地并非白河堡，可能是青河堡。",
        "涟松家族的封地不是白河堡，青河堡也不是。",
        "涟松家族的封地不是白河堡。而是青河堡。",
        "涟松家族的封地不是白河堡，而是青河堡？",
        "「漣松家族的封地並非白河堡，而是青河堡。」",
        "涟松家族的封地并非白河堡，而是青河堡，后来被否认。",
        "涟松家族的封地并非白河堡，而是青河堡，另有三座城。",
        "臣民相信，涟松家族的封地并非白河堡，而是青河堡。",
        "据传涟松家族的封地并非白河堡，而是青河堡。",
        "涟松家族的封地并非白河堡，而是疑云堡。",
        "涟松家族的封地并非未央堡，而是青河堡。",
        "涟松家族的封地并非白河堡，而是白河堡。",
        "涟松家族的封地并非白河鎮，而是白河镇。",
        "涟松家族的封地并非白河堡，而是青河堡和碧河堡。",
        "涟松家族的封地并非白河堡及碧河堡，而是青河堡。",
        "涟松家族的封地并非白河堡，而是原青河堡。",
        "涟松家族的封地并非新青河堡，而是白河堡。",
        "涟松家族的封地并非白河堡，而是仅青河堡。",
        "涟松家族的驻地并非白河堡，而是废弃城堡。",
        "涟松家族的驻地并非白河堡，而是小城堡。",
        "涟松家族的封地并非白河堡，而是两郡。",
        "涟松家族的封地并非白河堡，而是梅城羽堡。",
        "涟松家族的封地并非白河堡，而是新建青河堡。",
        "涟松家族的封地并非白河堡，而是附近城堡。",
        "涟松家族的封地并非这座城，而是青河堡。",
        "涟松家族的封地并非白河堡，而是小镇。",
        "涟松家族的驻地不是白河堡，而是灰鸥家族。",
        "涟松家族的驻地不是白河堡，而是青河郡。",
        "涟松家族和灰鸥家族的封地并非白河堡，而是青河堡。",
        "公爵涟松家族的封地不是白河堡，而是青河堡。",
        "昔日涟松家族的封地并非白河堡，而是青河堡。",
        "过去涟松家族的封地并非白河堡，而是青河堡。",
        "昨日涟松家族的封地并非白河堡，而是青河堡。",
        "近期涟松家族的封地并非白河堡，而是青河堡。",
        "著名涟松家族的封地并非白河堡，而是青河堡。",
        "涟松家族的旧封地不是白河堡，而是青河堡。",
        "涟松家族的封地并非云砚，而是青河堡。",
        "涟松家族的驻地不是白河堡，而是云砚。",
    ],
)
def test_correction_does_not_cancel_other_uncertainty_or_trust_forged_labels(text):
    forged = [
        {"label": "云砚", "kind": "place"},
        {"label": "公爵涟松家族", "kind": "house"},
        {"label": "原青河堡", "kind": "place"},
    ]
    assert extract_relations("公爵涟松家族", text, forged) == []
    for claims in readings(text):
        assert claims == []


def test_long_clauses_are_not_mined_for_substrings_and_results_remain_bounded():
    action = "涟松家族联合灰鸥家族"
    prefix = "家族" * 50_000 + action + "。"
    text = (
        prefix
        + action
        + "。"
        + "".join(f"霜{chr(0x6900 + i)}家族联合灰鸥家族。" for i in range(80))
    )
    rows = extract_relations("", text, [])
    assert len(rows) == 40
    assert rows[0]["start"] == len(prefix)
    for row in rows:
        quote = text[row["start"] : row["end"]]
        assert quote == row["left"] + "联合" + row["right"]
        assert len(quote) <= 200


@pytest.mark.parametrize(
    "verb,predicate",
    [
        ("declare war on", "宣战"),
        ("declares war on", "宣战"),
        ("declared war on", "宣战"),
        ("join forces with", "联合"),
        ("joins forces with", "联合"),
        ("joined forces with", "联合"),
    ],
)
def test_explicit_english_house_actions_are_directional_and_verbatim(verb, predicate):
    clause = f"House Cloud {verb} House Elm"
    prefix = "🍃\r\nHouse Elm denies the charge. "
    for claims in readings(prefix + clause + "."):
        assert claims == [
            {
                "left": "House Cloud",
                "left_kind": "house",
                "right": "House Elm",
                "right_kind": "house",
                "predicate": predicate,
                "start": len(prefix),
                "end": len(prefix) + len(clause),
            }
        ]


@pytest.mark.parametrize(
    "text",
    [
        "House Cloud did not declare war on House Elm.",
        "House Cloud denies it joined forces with House Elm.",
        "A messenger claims House Cloud declared war on House Elm.",
        "They speculate, House Cloud joined forces with House Elm.",
        "House Cloud declared war on House Elm, according to a witness.",
        "If House Cloud declared war on House Elm, the treaty would end.",
        "House Cloud might join forces with House Elm.",
        "“House Cloud declared war on House Elm.”",
        "House Cloud and House Thorn joined forces with House Elm.",
        "House Cloud met with House Elm.",
        "House Cloud joined House Elm.",
        "House Cloud joined forces with supporters of House Elm.",
        "House Cloud's envoy declared war on House Elm.",
        "House Cloud declared war on House Elm's allies.",
        "House Cloud joined forces with House Elm and House Thorn.",
        "House Elm declared war on House Elm.",
    ],
)
def test_english_house_actions_do_not_follow_from_mentions_or_reports(text):
    for claims in readings(text):
        assert claims == []
