"""Direct house roles stay attached to the right name and period."""

import pytest

from app.services.body_index import analyze, normalize
from app.services.body_relations import extract_relations
from app.services.body_terms import extract_terms


def _check(clause, who, predicate, family):
    prefix = "帆影。🌿\r\n  "
    text = prefix + clause + ("." if clause[0].isascii() else "。")
    given = extract_terms("", text)
    for terms in ([], given):
        [row] = extract_relations("", text, terms)
        assert (row["left"], row["predicate"], row["right"]) == (who, predicate, family)
        assert (row["left_kind"], row["right_kind"]) == ("person", "house")
        assert row["start"] == len(prefix)
        assert text[row["start"] : row["end"]] == clause

    nodes, links, _ = analyze("", text)
    [link] = [link for link in links if not link["inferred"]]
    assert (link["left_node"], link["predicate"], link["right_node"]) == (
        "person:" + normalize(who),
        predicate,
        "house:" + normalize(family),
    )
    assert [n["label"] for n in nodes if n["kind"] == "person" and who in n["label"]] == [who]


@pytest.mark.parametrize(
    "title",
    ["Queen Consort", "Prince Consort", "Sir", "Lady", "Duke", "Duchess", "Baroness", "Viscount"],
)
def test_titles_are_stripped_consistently_from_the_term_and_the_edge(title):
    body = f"{title} Mila Firbark hails from House Firbark"
    _check(body, "Mila Firbark", "出身于", "House Firbark")
    text = f"{body}. Mila Firbark sailed."
    [term] = [t for t in extract_terms("", text) if t["kind"] == "person"]
    assert term["label"] == "Mila Firbark" and term["count"] == 2
    assert term["start"] == len(title) + 1
    assert text[term["start"] : term["end"]] == term["label"]


@pytest.mark.parametrize(
    "title", ["爵士", "王后", "王妃", "男爵", "子爵", "亲王", "親王", "國王", "女王"]
)
def test_no_dangling_piece_of_a_chinese_title(title):
    clause = f"清羽·青棠{title}是青棠家族成员"
    _check(clause, "清羽·青棠", "隶属于", "青棠家族")
    [term] = [t for t in extract_terms("", clause) if t["kind"] == "person"]
    assert term["label"] == "清羽·青棠"


@pytest.mark.parametrize(
    "name",
    [
        "Lysa Consort",
        "Mira Singer",
        "Ariel Dukeley",
        "Earlwin Hallen",
        "清羽·青棠王",
        "清羽·青棠三世",
    ],
)
def test_a_title_fragment_is_not_a_reason_to_truncate_a_name(name):
    clause = (
        f"{name} is a member of House Firbark" if name[0].isascii() else f"{name}是青棠家族成员"
    )
    _check(clause, name, "隶属于", "House Firbark" if name[0].isascii() else "青棠家族")
    assert name in {t["label"] for t in extract_terms("", clause)}


@pytest.mark.parametrize("ordinal", ["I", "II", "IV", "XI"])
def test_regnal_number_and_relative_clause_keep_the_full_historical_member(ordinal):
    name = f"Tiru {ordinal} Firbark"
    clause = f"Prince Consort {name} was a member of House Firbark who ruled the coast"
    _check(clause, name, "曾隶属于", "House Firbark")
    assert name in {t["label"] for t in extract_terms("", clause) if t["kind"] == "person"}


@pytest.mark.parametrize(
    ("clause", "role"),
    [
        ("Lord Tiru Firbark was the Lord of Laurel Hall and head of House Firbark", "曾任族长"),
        ("Lady Tiru Firbark was Lady of Clayford and the head of House Firbark", "曾任族长"),
        (
            "During the Dawn War, Sir Tiru Firbark is the Lord of Laurel Hall and head of House Firbark",
            "时任族长",
        ),
        (
            "Tiru Firbark is Lord of Laurel Hall and head of House Firbark during the Dawn War",
            "时任族长",
        ),
        (
            "Tiru Firbark was Lord of Laurel Hall and head of House Firbark during the Dawn War",
            "曾任族长",
        ),
    ],
)
def test_an_english_joint_office_keeps_the_qualifier(clause, role):
    _check(clause, "Tiru Firbark", role, "House Firbark")


@pytest.mark.parametrize(
    ("clause", "role"),
    [
        ("清羽·青棠（Mila Firbark），是历史上的一位星涧之王及青棠家族族长", "曾任族长"),
        ("清羽·青棠（Mila Firbark）国王是一位历史上的星涧之王和青棠家族家主", "曾任族长"),
        ("清羽·青棠（Mila Firbark）是歷史上的一位星澗之王及青棠家族族長", "曾任族长"),
        ("当时清羽·青棠爵士是青棠家族族长", "时任族长"),
        ("清羽·青棠是当时的青棠家族族长", "时任族长"),
        ("当时，清羽·青棠爵士是青棠家族族长", "时任族长"),
        ("當時清羽·青棠公爵是青棠家族族長", "时任族长"),
        ("当时清羽·青棠爵士曾担任青棠家族族长", "曾任族长"),
        ("清羽·青棠是流岚三世统治时期的柳浪城伯爵和青棠家族族长", "时任族长"),
        ("清羽·青棠是流岚三世在位期间的青棠家族家主", "时任族长"),
        ("清羽·青棠曾是青棠家族成员", "曾隶属于"),
        ("历史上，清羽·青棠是青棠家族成员", "曾隶属于"),
        ("此前清羽·青棠是青棠家族成员", "曾隶属于"),
        ("清羽·青棠（Mila Firbark），是历史上的一位青棠家族女性成员", "曾隶属于"),
        ("清羽·青棠是历史上青棠家族的一位男性成员", "曾隶属于"),
        ("清羽·青棠是歷史上青棠家族的一員", "曾隶属于"),
        ("清羽·青棠（Mila Firbark (daughter of Tiru)）是青棠家族的一员", "隶属于"),
    ],
)
def test_chinese_role_is_not_the_territory_or_the_other_office(clause, role):
    _check(clause, "清羽·青棠", role, "青棠家族")


@pytest.mark.parametrize(
    "text",
    [
        "清羽·青棠是历史上的一位自封星涧之王及青棠家族族长。",
        "清羽·青棠是历史上的一位扮演星涧之王及青棠家族族长。",
        "清羽·青棠是史书中所谓青棠家族成员。",
        "据报，清羽·青棠曾是青棠家族成员。",
        "清羽·青棠爵士是青棠家族族长，随后被证明是骗子。",
        "Lord Tiru Firbark was Lord of Laurel Hall and head of House Firbark's Guard.",
        "Mila II Firbark was a member of House Firbark who ruled the coast, but this was a lie.",
        "清羽·青棠是历史上的一位星涧之王，流岚·蓝蕨是青棠家族族长的哥哥。",
        "清羽·青棠是历史上的一位星涧之王及青棠家族族长的儿子。",
        "清羽·青棠是历史上的一位星涧之王或青棠家族族长。",
        "清羽·青棠是历史上争夺星涧之王及青棠家族族长的人选。",
        "据传清羽·青棠是历史上的一位星涧之王及青棠家族族长。",
        "清羽·青棠是历史上一位青棠家族成员的仆人。",
        "清羽·青棠（Mila Firbark (not a member)）是青棠家族成员。",
        "清羽·青棠曾反对青棠家族族长。",
        "当时他们是青棠家族族长。",
        "当时清羽·青棠爵士不是青棠家族族长。",
        "当时清羽·青棠和流岚·蓝蕨是青棠家族族长。",
        "清羽·青棠是青棠家族的第九位国王。",
        "Tiru II was a member of House Firbark who ruled the coast.",
        "Tiru Firbark might be the Lord of Laurel Hall and head of House Firbark.",
        "Tiru Firbark was the Lord of Laurel Hall and brother of the head of House Firbark.",
        "Tiru Firbark was Lord of Laurel Hall and Wynn Firbark was head of House Firbark.",
        "Tiru Firbark was a member of House Firbark who never lived there.",
        "Tiru Firbark was a member of House Firbark who was later revealed to be an impostor.",
        "It was alleged that Tiru Firbark was a member of House Firbark who ruled the coast.",
        "Tiru Firbark was a member of House Firbark and House Bluebell.",
        "The knight and head of House Firbark visited Sir Tiru Firbark.",
        "Tiru Firbark was a knight in service to House Firbark.",
    ],
)
def test_no_headship_or_membership_inferred_from_kinship_service_or_rumor(text):
    for terms in ([], extract_terms("", text)):
        assert not {r["predicate"] for r in extract_relations("", text, terms)} & {
            "族长",
            "曾任族长",
            "时任族长",
            "现任族长",
            "隶属于",
            "曾隶属于",
            "出身于",
        }


@pytest.mark.parametrize(("title", "name"), [("Sir", "Mila King"), ("Baroness", "Mila I Firbark")])
def test_rank_like_surname_or_short_ordinal_remains_in_the_term(title, name):
    text = f"{title} {name} hails from House Firbark"
    _check(text, name, "出身于", "House Firbark")
    assert [t["label"] for t in extract_terms("", text) if t["kind"] == "person"] == [name]


def test_previous_and_undated_offices_in_one_line_stay_separate():
    earlier = "当时清羽·青棠爵士是青棠家族族长"
    next_role = "轩绮·云茶是云茶家族族长"
    text = f"{earlier}，{next_role}。"
    assert [
        (r["left"], r["predicate"], r["right"], text[r["start"] : r["end"]])
        for r in extract_relations("", text, [])
    ] == [
        ("清羽·青棠", "时任族长", "青棠家族", earlier),
        ("云茶家族", "族长", "轩绮·云茶", next_role),
    ]
