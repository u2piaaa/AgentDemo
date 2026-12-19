"""Regression tests for weak name cues in Chinese prose."""

import pytest

from app.services.body_terms import extract_terms


@pytest.mark.parametrize(
    "body",
    [
        "亲王和总督会晤，加入松灯军团。国王与侯爵会晤。",
        "将军与大臣会晤后离开。王子和将军交谈时离开。总督之职由骑士担任。",
        "国王和侯爵交谈。将军与骑士争论。大臣和领主商议军务。",
        "女王与亲王单独交谈。公爵与总督谈判。骑士和将军商谈。",
        "公爵出席会议。国王身亡。总督辞职。亲王病重。骑士失踪后离开。",
        "总督一职。国王职位。将军职务。骑士称号。领主地位。",
        "总督任期。公爵之位。大臣人选。公主爵位。骑士之死。",
    ],
)
def test_ranks_are_not_proof_of_a_person_after_them(body):
    assert not any(t["kind"] == "person" for t in extract_terms("", body))


def test_ranked_people_places_and_full_names_keep_their_own_spans():
    body = "总督会川与亲王明辞。王子和将军清岸加入暮云军团。公爵会晤·靛萝与骑士灵秀。总督明霞城。"
    terms = extract_terms("", body)
    assert {t["label"] for t in terms if t["kind"] == "person"} == {
        "会川",
        "明辞",
        "清岸",
        "会晤·靛萝",
        "灵秀",
    }
    assert ("place", "明霞城") in {(t["kind"], t["label"]) for t in terms}
    assert all(body[t["start"] : t["end"]] == t["label"] for t in terms)


def test_role_action_does_not_replace_an_independently_attested_name():
    body = "亲王与总督会晤。她遇见会晤。"
    term = next(t for t in extract_terms("", body) if t["label"] == "会晤")
    assert term["kind"] == "person"
    assert term["count"] == 1
    assert (term["start"], term["end"]) == (body.rindex("会晤"), body.rindex("会晤") + 2)


@pytest.mark.parametrize("marker", ["此前担任", "此前曾担任", "先后担任", "此前出任"])
@pytest.mark.parametrize("name", ["语竹·初岚", "语竹·晴此", "语竹·初在"])
def test_an_office_time_marker_is_separate_from_the_full_name(name, marker):
    body = f"记载{name}{marker}初岚家族的族长。"
    terms = extract_terms(name, body)
    people = [t for t in terms if t["kind"] == "person"]
    assert [t["label"] for t in people] == [name]
    assert (people[0]["start"], people[0]["end"]) == (body.index(name), body.index(marker))
    assert [t["label"] for t in terms if t["kind"] == "house"] == ["初岚家族"]


@pytest.mark.parametrize("name", ["语竹·晴此", "语竹·初在"])
def test_a_name_can_end_in_a_temporal_or_locative_character(name):
    body = f"骑士{name}。"
    people = [t for t in extract_terms("", body) if t["kind"] == "person"]
    assert [t["label"] for t in people] == [name]
    assert people[0]["end"] == len(body) - 1


@pytest.mark.parametrize("prefix", ["名叫", "名为", "叫做"])
def test_explicit_name_can_end_in_zai(prefix):
    body = f"孩子{prefix}晴墨·初在。"
    people = [t for t in extract_terms("", body) if t["kind"] == "person"]
    assert [t["label"] for t in people] == ["晴墨·初在"]


@pytest.mark.parametrize("body", ["月语·千澈、晴墨·初在。", "晴墨·初在，月语·千澈离开。"])
def test_an_unmarked_predicate_does_not_extend_the_name(body):
    terms = extract_terms("", body)
    assert {t["label"] for t in terms if t["kind"] == "person"} == {"月语·千澈", "晴墨·初"}
    assert all(body[t["start"] : t["end"]] == t["label"] for t in terms)


def test_locative_preposition_still_lies_outside_the_name():
    body = "语竹·初岚在明霞城。"
    assert {(t["kind"], t["label"]) for t in extract_terms("", body)} == {
        ("person", "语竹·初岚"),
        ("place", "明霞城"),
    }


def test_a_time_marker_cannot_consume_a_whole_name_part():
    people = [t for t in extract_terms("", "语竹·先后担任骑士。") if t["kind"] == "person"]
    assert [t["label"] for t in people] == ["语竹·先后"]
