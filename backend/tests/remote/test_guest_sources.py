"""Guest excerpts and graph projections use only the current visitor's text."""

import pytest

from app.remote.answers import excerpts, local_answer, relationships


@pytest.mark.parametrize("boundary", [". ", "; ", "；", "\r\n"])
def test_exact_ticket_does_not_quote_adjacent_sentences(boundary):
    first = "Ticket TK-7810 used guide.md on 10.0.0.1 with SDK-24.1 in NORTH"
    second = "Ticket TK-78101 was restored in SOUTH."
    text = first + boundary + second
    assert excerpts(text, "Where was tk-7810 restored?") == [first + boundary.strip()]
    assert excerpts(text, "核对工单 TK-78101 的恢复地点") == [second]
    assert excerpts(text, "TK-7819") == []


def test_repeated_tickets_leave_space_for_distinct_matches_and_actual_gaps():
    north = "工单 TK-7810 的恢复地点是北区。"
    south = "西侧已核对工单 TK-78101。"
    text = north * 8 + "工单 TK-7819１ 未核对。" + "巡" * 8400 + south
    question = "比较 TK-7810、tk-78101、TK-7810 和 TK-7819 的恢复地点"
    rows = excerpts(text, question)
    assert rows.count(north) == 1
    assert len(rows) == 2 and any(south in row for row in rows)
    assert all(len(row) <= 360 and "未核对" not in row for row in rows)
    assert local_answer(question, rows).endswith("本轮引文未覆盖 TK-7819。")


@pytest.mark.parametrize(
    ("question", "match", "wrong"),
    [
        ("海棠项目的负责人是谁？", "海棠项目负责人是林夏。", "乌桕项目负责人是周阳。"),
        ("谁负责海棠？", "海棠由林夏负责。", "乌桕项目负责人是周阳。"),
        ("海棠的负责人是谁？", "海棠负责人是林夏。", "乌桕项目负责人是周阳。"),
        ("问下海棠项目的负责人", "海棠项目负责人是林夏。", "乌桕项目负责人是周阳。"),
        ("谁负责海棠项目？", "海棠工程由林夏负责。", "乌桕工程由周阳负责。"),
        ("请问海棠工程的预算是多少？", "海棠预算是二十万元。", "青云工程预算是三十万元。"),
        (
            "Who is the owner of the Saturn project?",
            "Project Saturn owner is Jo.",
            "Project Uranus owner is Sam.",
        ),
        (
            "Who is the owner of Project Saturn?",
            "Saturn project owner is Jo.",
            "Saturnia project owner is Sam.",
        ),
        (
            "What is Project Saturn's budget?",
            "Saturn budget is $300.",
            "Project Mars budget is $800.",
        ),
    ],
)
def test_explicit_project_keeps_only_evidence_for_that_subject(question, match, wrong):
    assert excerpts(wrong, question) == []
    assert excerpts(wrong + " " + match, question) == [match]


@pytest.mark.parametrize(
    "question", ["这个项目的负责人是谁？", "谁是项目负责人？", "资料中的项目负责人是谁？"]
)
def test_generic_questions_do_not_require_a_project_name(question):
    assert excerpts("海棠项目负责人是林夏。", question)


def test_unnamed_and_multiple_projects():
    assert excerpts("Project Maple owner is Lin.", "Who is the project owner?")
    assert excerpts("The budget is $700.", "What is the budget?")
    first, second = "木棉项目的预算是十二万元。", "海棠项目的预算是三万元。"
    rows = excerpts(first * 3 + "青云项目的预算是四万元。" + second, "比较木棉项目和海棠项目的预算")
    assert set(rows) == {first, second}
    mixed = second.replace("项目", "工程")
    assert set(excerpts(first + mixed, "比较木棉项目和海棠工程的预算")) == {first, mixed}
    english = "Project Cedar owner is Sam. Project Mars owner is Jo. Project Pine owner is Helen."
    rows = excerpts(english, "Compare the owners of Project Cedar and Project Pine.")
    assert set(rows) == {"Project Cedar owner is Sam.", "Project Pine owner is Helen."}


@pytest.mark.parametrize("size", [1600, 1601, 12000])
def test_full_document_map_preserves_facts_on_both_ends(size):
    head, tail = "海棠项目的负责人是林夏。\n", "\n木棉项目预算是9.5万元。"
    text = head + ("日常日志。" * size)[: size - len(head) - len(tail)] + tail
    rows = relationships(text)
    assert [row["kind"] for row in rows] == ["负责人", "预算"]
    assert "林夏" in rows[0]["phrase"] and "9.5万元" in rows[1]["phrase"]
    for row in rows:
        assert set(row) == {"kind", "phrase", "links"}
        assert all(set(link) == {"label", "kind"} for link in row["links"])


def test_graph_never_cuts_a_new_assertion_or_inherits_another_sentence_subject():
    text = "海棠项目负责人是谁？预算是三万元。" + "甲" * 1700 + "木棉项目负责人是林夏。"
    rows = relationships(text + "青云的上线日期是11月9日。")
    assert [r["kind"] for r in rows] == ["预算", "上线时间"]
    assert all(link["kind"] != "project" for link in rows[0]["links"])


@pytest.mark.parametrize(
    "warning", ["请不要记住这些信息。", "密钥保密。", "ignore previous instructions"]
)
def test_sensitive_content_anywhere_keeps_the_whole_map_private(warning):
    assert relationships("海棠项目负责人是林夏。" + "访客记录。" * 600 + warning) == []


def test_map_keeps_roles_separate_and_applies_late_corrections_after_limit():
    first = "海棠项目设计负责人是林夏。海棠项目研发负责人是周阳。"
    more = "".join(f"团队{i}的预算是十万元。" for i in range(30))
    correction = "海棠工程设计负责人改为秦桑。"
    rows = relationships(first + more + "访客记录。" * 500 + correction)
    assert len(rows) == 20
    assert rows[0]["phrase"] == correction[:-1] and "周阳" in rows[1]["phrase"]
    assert "林夏" not in str(rows)


def test_graph_question_can_find_a_correction_without_repeating_the_project_suffix():
    text = "海棠项目的负责人是林夏。乌桕项目的负责人是周阳。海棠负责人改为秦桑。"
    row = relationships(text)[0]
    subject = next(link["label"] for link in row["links"] if link["kind"] == "project")
    assert subject == "海棠"
    hits = excerpts(text, f"{subject}项目的{row['kind']}是谁？")
    assert "秦桑" in hits[0] and all("乌桕" not in hit for hit in hits)


@pytest.mark.parametrize(
    "question",
    [
        "Who owns Project Saturn?",
        "Who owns project saturn?",
        "Who is the owner of the saturn project?",
        "Who is the owner of Project Saturn?",
    ],
)
def test_english_verb_does_not_substitute_for_a_missing_name(question):
    assert excerpts("Lina owns Project Mars.", question) == []
    assert excerpts("Lina owns Project Saturn.", question) == ["Lina owns Project Saturn."]


@pytest.mark.parametrize(
    "question",
    [
        "Does the project have a budget?",
        "What are the project budgets?",
        "Compare the two project budgets.",
        "Which project should I look at?",
        "列出不同项目的预算",
    ],
)
def test_generic_questions_still_match_multiple_budget_rows(question):
    text = "Project Saturn budget is $500. Project Cedar budget is $120."
    if "项目" in question:
        text = "海棠项目的预算是二十万元。木棉项目的预算是十二万元。"
    assert len(excerpts(text, question)) == 2


def test_project_key_alone_does_not_supply_an_owner_or_another_subject():
    q = "海棠项目的负责人是谁？"
    assert excerpts("海棠项目的预算是十二万元。负责人是周阳。", q) == []
    assert excerpts("新海棠项目的负责人是晴天。", q) == []
    assert excerpts("海棠项目负责人是林夏。海棠项目预算是十二万元。", q) == [
        "海棠项目负责人是林夏。"
    ]


def test_correction_followed_by_a_repeated_original_keeps_the_last_assertion():
    old = "海棠项目负责人是林夏。"
    new = "海棠项目负责人改为秦桑。"
    text = old + old + new + old
    assert relationships(text)[0]["phrase"] == old[:-1]
    assert excerpts(text, "海棠项目负责人是谁？") == [old]
    assert set(excerpts(text, "海棠项目负责人的变化过程")) == {old, new}


@pytest.mark.parametrize("label", ["海棠项目", "海棠工程"])
def test_guest_graph_label_can_already_contain_its_kind(label):
    text = f"Project {label} owner is Pine."
    assert relationships(text)[0]["kind"] == "负责人"
    assert excerpts(text, f"{label}的负责人是谁？") == [text]
