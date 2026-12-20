"""Only whole, unambiguous statements can describe an area's residents."""

import pytest

from app.services.body_inhabitants import is_resident_subject, resident_faith
from app.services.body_relations import extract_relations
from app.services.body_terms import classify_label, extract_terms

EXAMPLES = [
    (
        "Most residents of Silver County worship the Dawn Faith",
        "Silver County",
        "多数居民信奉",
        "Dawn Faith",
    ),
    (
        "The inhabitants of Silver County once followed the Dawn Faith",
        "Silver County",
        "居民曾信奉",
        "Dawn Faith",
    ),
    (
        "Most of the people of Silver County previously worshipped the Mist Gods",
        "Silver County",
        "多数居民曾信奉",
        "Mist Gods",
    ),
    (
        "Residents of Élan Harbour follow the Faith of the Starsea",
        "Élan Harbour",
        "居民信奉",
        "Faith of the Starsea",
    ),
    (
        "The people of the Amber Isles still hold to the River Gods",
        "Amber Isles",
        "居民信奉",
        "River Gods",
    ),
    ("The population of the north adheres to the Glass Faith", "north", "居民信奉", "Glass Faith"),
    (
        "Most of the population of Copper Province followed the Ash Faith",
        "Copper Province",
        "多数居民曾信奉",
        "Ash Faith",
    ),
    (
        "Inhabitants of the Valley of Noon used to worship the River Gods",
        "Valley of Noon",
        "居民曾信奉",
        "River Gods",
    ),
    (
        "The residents of Star-Tide Port worshiped the Star Gods",
        "Star-Tide Port",
        "居民曾信奉",
        "Star Gods",
    ),
    (
        "Most inhabitants of Élan County held to the Lake Gods",
        "Élan County",
        "多数居民曾信奉",
        "Lake Gods",
    ),
    (
        "The majority of the residents of the Bay of Alder practise the Wind Faith",
        "Bay of Alder",
        "多数居民信奉",
        "Wind Faith",
    ),
]

INVALID = [
    "Some residents of Silver County worship the Dawn Faith",
    "Many residents of Silver County worship the Dawn Faith",
    "Only a few inhabitants of Silver County followed the Dawn Faith",
    "Most of the soldiers of Silver County worship the Dawn Faith",
    "Most former residents of Silver County worship the Dawn Faith",
    "The people from Silver County worship the Dawn Faith",
    "Residents of Silver County who moved to Amber Province worship the Dawn Faith",
    "Most residents of Silver County deny following the Dawn Faith",
    "Residents of Silver County no longer worship the Dawn Faith",
    "Residents of Silver County never worshipped the River Gods",
    "Most people of Silver County may follow the Dawn Faith",
    "It is rumored that most residents of Silver County worship the Dawn Faith",
    "Most residents of Silver County reportedly worship the Dawn Faith",
    "Most residents of Silver County worship the Dawn Faith according to legend",
    "Residents of Silver County worship the Dawn Faith or the Lake Faith",
    "Residents of Silver County and Ash County worship the Dawn Faith",
    "Residents of Silver County And Ash County worship the Dawn Faith",
    "Residents of the Eastern Half of Silver County worship the Dawn Faith",
    "Residents of Silver County worship the Faith of Lord Palm",
    "Residents of Silver County worship the Dawn Faith Or Mist Gods",
    "Most inhabitants of Silver County follow Mira Dawn",
    "Residents of Silver County worship the Dawn Festival",
    "Residents of Silver County worship Lady Dawn Faith",
    "Residents of Silver County worship the Gods",
    "Residents of Elora worshipped the Dawn Faith",
    "Residents of Marta Sand worshipped the Dawn Faith",
    "Residents of Fenn worship the Faith of the River",
    "Inhabitants of House Mallow worshipped the River Gods",
    "The inhabitants of King Alder County follow the Dawn Faith",
    "Most residents of the County worship the Dawn Faith",
    "Residents of the South of Silver County follow the Dawn Faith",
    "Residents of Silver County worship the Dawn Faith, but only during winter",
    "Most residents of Silver County worship the Dawn Faith in Ember Town",
    "Residents of Silver County were said to worship the Dawn Faith",
]


@pytest.mark.parametrize("sentence,area,predicate,faith", EXAMPLES)
def test_standalone_resident_declarations(sentence, area, predicate, faith):
    assert resident_faith(sentence) == (area, predicate, faith)
    assert area in sentence and faith in sentence
    assert classify_label(area) in {"place", "region"}
    assert classify_label(faith) == "culture"


@pytest.mark.parametrize("sentence", INVALID)
def test_qualified_unknown_or_unrelated_statements_are_not_resident_facts(sentence):
    assert resident_faith(sentence) is None


@pytest.mark.parametrize(
    "label,expected",
    [
        ("Residents of Fenn", True),
        ("The inhabitants of Elora", True),
        ("People of the Bay", True),
        ("Population of Elm County", True),
        ("Some Residents of Elora", True),
        ("Residents", True),
        ("House Reedwind", False),
        ("Mira Feathervale", False),
        ("Peopleton", False),
        ("House of the River People", False),
    ],
)
def test_resident_phrase_cannot_fall_back_to_a_person(label, expected):
    assert is_resident_subject(label) is expected


@pytest.mark.parametrize("sentence,area,predicate,faith", EXAMPLES)
def test_pipeline_keeps_the_qualifier_and_unicode_offsets(sentence, area, predicate, faith):
    text = "🧭 Notes.\r\n  " + sentence + ".  More notes."
    for terms in ([], extract_terms("", text)):
        (row,) = extract_relations("", text, terms)
        assert (row["left"], row["predicate"], row["right"]) == (area, predicate, faith)
        assert (row["left_kind"], row["right_kind"]) == (classify_label(area), "culture")
        assert text[row["start"] : row["end"]] == sentence


@pytest.mark.parametrize("sentence", INVALID + ["少量银穗郡居民信奉星潮教"])
def test_pipeline_denies_unsafe_fallbacks(sentence):
    text = sentence + "."
    assert extract_relations("", text, extract_terms("", text)) == []


def test_pipeline_ordinary_named_actors_and_existing_locatives_still_work():
    text = (
        "House Reedwind follows the Faith of the Starsea. "
        "Mira lives in Copper County where most residents follow the Dawn Faith."
    )
    rows = extract_relations("", text, extract_terms("", text))
    assert [(r["left"], r["predicate"], r["right"]) for r in rows] == [
        ("House Reedwind", "信奉", "Faith of the Starsea"),
        ("Copper County", "多数居民信奉", "Dawn Faith"),
    ]
