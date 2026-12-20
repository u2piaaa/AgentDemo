"""A period in a biography qualifies the explicit role, not the house name."""

import pytest

from app.services.body_biography_leads import biography_claim
from app.services.body_relations import extract_relations
from app.services.body_terms import extract_terms


def _roles(text, terms):
    return [
        (
            r["left"],
            r["predicate"],
            r["right"],
            r["left_kind"],
            r["right_kind"],
            text[r["start"] : r["end"]],
        )
        for r in extract_relations("", text, terms)
        if r["predicate"]
        in {"曾任族长", "时任族长", "族长", "现任族长", "隶属于", "当时隶属于", "曾隶属于"}
    ]


@pytest.mark.parametrize(
    ("body", "role"),
    [
        ("流萤·星苇（Vela Starreed）国王，是晴帆征服前的一位柳河之王和星苇家族族长", "曾任族长"),
        ("流萤·星苇国王，是晴帆征服前星苇家族的族长", "曾任族长"),
        ("流萤·星苇（Vela Starreed）是碧桨之战之前的舟帆城伯爵兼星苇家族族长", "曾任族长"),
        ("流萤·星苇（Vela Starreed），是晴帆三世统治时期的一位星苇家族成员", "当时隶属于"),
        ("流萤·星苇 (Vela Starreed) 是晴帆四世在位期间星苇家族的一员", "当时隶属于"),
        ("流萤·星苇是晴帆二世执政初期的星苇家族家主", "时任族长"),
        (
            "流萤·星苇（Vela Starreed）国王，被称为青鹭（the Green Heron），是历史上的一位柳河之王及星苇家族家主",
            "曾任族长",
        ),
        ("流萤·星苇（Vela Starreed）是历史上生活在帆潮世纪的一位星苇家族成员", "曾隶属于"),
        ("流萤·星苇夫人，是历史上生活在雾林纪元的星苇家族的一位女性成员", "曾隶属于"),
    ],
)
def test_evidence_keeps_the_named_person_the_period_and_the_house_together(body, role):
    text = "🌿 序言。\r\n  " + body + "。"
    for terms in ([], extract_terms("", text)):
        assert _roles(text, terms) == [("流萤·星苇", role, "星苇家族", "person", "house", body)]


def test_traditional_spelling_does_not_move_the_evidence_or_fold_the_labels():
    body = "流螢·星葦（Vela Starreed）國王，被稱為青鷺（the Green Heron），是歷史上的一位柳河之王及星葦家族族長"
    text = "前言。" + body + "。"
    assert _roles(text, extract_terms("", text)) == [
        ("流螢·星葦", "曾任族长", "星葦家族", "person", "house", body)
    ]


def test_one_period_cannot_qualify_the_person_in_the_next_sentence():
    prior = "流萤·星苇是晴帆三世统治时期的一位星苇家族成员"
    other = "渔月·澜枝是澜枝家族现任族长"
    text = f"{prior}。{other}。"
    assert _roles(text, []) == [
        ("流萤·星苇", "当时隶属于", "星苇家族", "person", "house", prior),
        ("澜枝家族", "现任族长", "渔月·澜枝", "house", "person", other),
    ]


@pytest.mark.parametrize(
    "text",
    [
        "流萤·星苇是晴帆征服前的一位柳河之王。",
        "流萤·星苇是晴帆征服前的代理星苇家族族长。",
        "流萤·星苇是晴帆征服前的一名冒牌星苇家族成员。",
        "流萤·星苇是晴帆三世统治时期的前星苇家族成员。",
        "流萤·星苇是晴帆征服前星苇家族领地上的一位城主。",
        "流萤·星苇是晴帆征服前的一位柳河之王和星苇家族族长的哥哥。",
        "流萤·星苇是晴帆三世统治时期的一位星苇家族成员的客人。",
        "传言流萤·星苇是晴帆三世统治时期的一位星苇家族成员。",
        "“流萤·星苇是晴帆三世统治时期的一位星苇家族成员。”",
        "流萤·星苇不是晴帆征服前的一位柳河之王和星苇家族族长。",
        "流萤·星苇（Vela Starreed）国王，被称为青鹭，或许是历史上的一位柳河之王及星苇家族家主。",
        "流萤·星苇是历史上生活在帆潮世纪的一位星苇家族成员吗？",
        "流萤·星苇和渔月·澜枝是晴帆三世统治时期的一位星苇家族成员。",
        "流萤是晴帆征服前的一位柳河之王和星苇家族族长。",
        "流萤·星苇生活在帆潮世纪。她是星苇家族成员。",
        "流萤·星苇（Vela Starreed）是晴帆三世统治时期的一位星苇家族领主。",
        "流萤·星苇（Vela Starreed）国王，反对青鹭（the Green Heron），是历史上的一位柳河之王及星苇家族家主。",
    ],
)
def test_background_and_titles_are_not_proof_of_a_house_role(text):
    for terms in ([], extract_terms("", text)):
        assert not _roles(text, terms)


def test_match_is_bounded_and_never_includes_the_rank_in_the_person_name():
    text = "流萤·星苇国王，是晴帆征服前的一位柳河之王和星苇家族族长"
    assert biography_claim(text) == ("流萤·星苇", "曾任族长", "星苇家族")
    assert biography_claim(text.replace("国王", " " * 201)) is None
    assert biography_claim(text + "的老师") is None
