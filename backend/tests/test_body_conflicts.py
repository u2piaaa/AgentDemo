"""A named battlefield, a population and a nearby mention are different evidence."""

import pytest

from app.services.body_index import analyze, normalize
from app.services.body_relations import extract_relations
from app.services.body_terms import extract_terms


def _facts(text, terms):
    return [
        row
        for row in extract_relations("", text, terms)
        if row["predicate"] in {"发生于", "居民参与", "参与", "阵亡于", "结盟", "敌对"}
    ]


@pytest.mark.parametrize(
    "sentence,area,kind,event,resident",
    [
        ("云砚郡发生了藤灯之战", "云砚郡", "region", "藤灯之战", False),
        ("在云砚郡，爆发了藤灯起义", "云砚郡", "region", "藤灯起义", False),
        ("在梅堤城爆发了藤灯之战", "梅堤城", "place", "藤灯之战", False),
        ("藤灯之战于云砚郡打响", "云砚郡", "region", "藤灯之战", False),
        ("藤燈之戰於梅堤城爆發", "梅堤城", "place", "藤燈之戰", False),
        ("藤灯之战爆发在梅堤城", "梅堤城", "place", "藤灯之战", False),
        ("云砚郡是藤灯之战的发生地", "云砚郡", "region", "藤灯之战", False),
        ("云砚郡居民参与了藤灯之战", "云砚郡", "region", "藤灯之战", True),
        ("云砚郡的百姓参加了藤灯之战", "云砚郡", "region", "藤灯之战", True),
        ("梅堤城的居民在藤灯之战中作战", "梅堤城", "place", "藤灯之战", True),
        ("梅堤城民眾參與了藤燈之戰", "梅堤城", "place", "藤燈之戰", True),
        (
            "The Battle of Emberfoil was fought in Cinder County",
            "Cinder County",
            "region",
            "Battle of Emberfoil",
            False,
        ),
        (
            "The First Battle of Emberfoil was fought at Laurel Bridge",
            "Laurel Bridge",
            "place",
            "First Battle of Emberfoil",
            False,
        ),
        (
            "Cinder County was the site of the Battle of Emberfoil",
            "Cinder County",
            "region",
            "Battle of Emberfoil",
            False,
        ),
        (
            "In Cinder County, the Emberfoil Revolt broke out",
            "Cinder County",
            "region",
            "Emberfoil Revolt",
            False,
        ),
        (
            "The Battle of Emberfoil took place in Cinder County during the Oat War",
            "Cinder County",
            "region",
            "Battle of Emberfoil",
            False,
        ),
        (
            "Residents of Cinder County fought in the Battle of Emberfoil",
            "Cinder County",
            "region",
            "Battle of Emberfoil",
            True,
        ),
        (
            "The inhabitants of Laurel Bridge participated in the Emberfoil Revolt",
            "Laurel Bridge",
            "place",
            "Emberfoil Revolt",
            True,
        ),
        (
            "Cinder County residents took part in the Siege of Reed Hall",
            "Cinder County",
            "region",
            "Siege of Reed Hall",
            True,
        ),
    ],
)
def test_typed_conflict_claim_matches_exactly_one_readable_span(
    sentence, area, kind, event, resident
):
    prefix = "🗺️ 序言。\r\n  "
    body = prefix + sentence + ("." if sentence[0].isascii() else "。")
    predicate = "居民参与" if resident else "发生于"
    left, right = (area, event) if resident else (event, area)
    kinds = (kind, "event") if resident else ("event", kind)
    for terms in ([], extract_terms("", body)):
        (row,) = _facts(body, terms)
        assert (row["left"], row["predicate"], row["right"]) == (left, predicate, right)
        assert (row["left_kind"], row["right_kind"]) == kinds
        assert row["start"] == len(prefix) and body[row["start"] : row["end"]] == sentence
        assert left in sentence and right in sentence

    nodes, edges, redacted = analyze("", body)
    assert not redacted
    expected = (f"{kinds[0]}:{normalize(left)}", f"{kinds[1]}:{normalize(right)}")
    assert {n["node"] for n in nodes}.issuperset(expected)
    assert not any(n["kind"] == "person" and area in n["label"] for n in nodes)
    assert [
        (e["left_node"], e["right_node"], e["predicate"]) for e in edges if not e["inferred"]
    ] == [(*expected, predicate)]
    assert not any(
        e["inferred"] and {e["left_node"], e["right_node"]} == set(expected) for e in edges
    )


@pytest.mark.parametrize(
    "text",
    [
        "云砚郡居民在藤灯之战中阵亡。",
        "云砚郡百姓未参加藤灯之战。",
        "云砚郡派兵参与了藤灯之战。",
        "云砚郡士兵参与了藤灯之战。",
        "当地居民参加了藤灯之战。",
        "居民参加了藤灯之战。",
        "他们参加了藤灯之战。",
        "部分云砚郡居民参与了藤灯之战。",
        "少数云砚郡居民参与了藤灯之战。",
        "从云砚郡来的居民参加了藤灯之战。",
        "云砚郡的居民路过藤灯之战的战场。",
        "云砚郡居民参与了藤灯之战后的修桥。",
        "云砚郡居民参与了白花庆典。",
        "云砚郡难民参加了藤灯之战。",
        "云砚郡居民参与了悼念藤灯之战。",
        "云砚郡居民参与了纪念藤灯之战。",
        "云砚郡居民参与了重演藤灯之战。",
        "云砚郡发生了所谓藤灯之战。",
        "两千云砚郡居民参与了藤灯之战。",
        "大批云砚郡居民参加了藤灯之战。",
        "很多云砚郡居民参加了藤灯之战。",
        "包括云砚郡居民参与了藤灯之战。",
        "云砚郡居民参与了藤灯之战或白鹭之战。",
        "云砚郡居民和梅堤城居民参加了藤灯之战。",
        "云砚郡和梅堤城的居民参加了藤灯之战。",
        "云砚郡居民与梅堤城居民结盟。",
        "云砚郡居民参与了藤灯之战？",
        "传言，云砚郡居民参与了藤灯之战。",
        "据推测，云砚郡发生了藤灯之战。",
        "“在云砚郡，爆发了藤灯之战。”",
        "云砚郡之战因云砚郡而得名。",
        "藤灯之战于云砚郡附近爆发。",
        "藤灯之战于云砚郡以北打响。",
        "藤灯之战于云砚郡和梅堤城爆发。",
        "藤灯之战于冬季爆发。",
        "云砚郡发生了重大变故。",
        "路过云砚郡发生了藤灯之战。",
        "在云砚郡爆发了另一场战争。",
        "在云砚郡爆发了藤灯之战和白鹭之战。",
        "战后云砚郡居民参与了藤灯之战。",
        "The Battle of Cinder County is named for Cinder County.",
        "The Battle of Emberfoil was fought near Cinder County.",
        "The Battle of Emberfoil was fought north of Cinder County.",
        "The Battle of Emberfoil was fought in Cinder County or Laurel Bridge.",
        "The Battle of Emberfoil was fought in Cinder County and Laurel Bridge.",
        "The Battle of Emberfoil was probably fought in Cinder County.",
        "The Battle of Emberfoil was not fought in Cinder County.",
        "The Battle of Emberfoil was fought in the early spring.",
        "It was alleged that the Battle of Emberfoil was fought in Cinder County.",
        "The Battle of Emberfoil and the Siege of Reed Hall were fought in Cinder County.",
        "Residents of Cinder County fought near the Battle of Emberfoil.",
        "Residents of Cinder County fought in the Battle of Emberfoil and the Siege of Reed Hall.",
        "Residents of Cinder County and Laurel Bridge fought in the Battle of Emberfoil.",
        "Soldiers from Cinder County fought in the Battle of Emberfoil.",
        "They fought in the Battle of Emberfoil.",
        "Some residents of Cinder County fought in the Battle of Emberfoil.",
        "Residents of Cinder County participated in the Festival of Lights.",
        "Residents of Cinder County took part in relief after the Siege of Reed Hall.",
        "The people of Cinder County denied participating in the Battle of Emberfoil.",
        "The inhabitants of Laurel Bridge might have participated in the Emberfoil Revolt.",
        "In Cinder County, residents passed through the site after the Battle of Emberfoil.",
    ],
)
def test_no_place_actor_or_battlefield_from_unclear_or_unrelated_text(text):
    for terms in ([], extract_terms("", text)):
        assert _facts(text, terms) == []


def test_nearby_mentions_do_not_assert_a_location_or_a_role():
    text = "The records of Cinder County mention the Battle of Emberfoil."
    _, edges, _ = analyze("", text)
    assert [(e["predicate"], e["inferred"]) for e in edges] == [("同段出现", True)]
    assert not analyze("", text.replace(" mention ", "\nmention "))[1]


def test_residents_and_battlefield_do_not_swap_places():
    text = "星帆郡居民参加了松溪之战。松溪之战在旧港郡爆发。星帆郡爆发了柳枝之战。"
    nodes, edges, _ = analyze("", text)
    assert not any(n["kind"] == "person" for n in nodes)
    assert {
        (e["left_node"], e["predicate"], e["right_node"]) for e in edges if not e["inferred"]
    } == {
        ("region:星帆郡", "居民参与", "event:松溪之战"),
        ("event:松溪之战", "发生于", "region:旧港郡"),
        ("event:柳枝之战", "发生于", "region:星帆郡"),
    }
    nodes, edges, _ = analyze("", "旧港郡的难民在柳枝之战期间抵达河口堡。")
    assert {n["node"] for n in nodes} >= {"region:旧港郡", "event:柳枝之战", "place:河口堡"}
    assert edges and all(e["inferred"] for e in edges)


def test_known_participants_and_event_hierarchy_survive():
    body = (
        "霁月卫队参与了藤灯之战。明棋·桦秋在藤灯之战中作战。"
        "藤灯之战是白鹭战争期间的一场战役。"
        "House Willow fought in the Battle of Emberfoil."
    )
    assert [
        (r["left_kind"], r["predicate"], r["right_kind"])
        for r in extract_relations("", body, extract_terms("", body))
    ] == [
        ("group", "参与", "event"),
        ("person", "参与", "event"),
        ("event", "属于", "event"),
        ("house", "参与", "event"),
    ]


def test_retracted_sensitive_and_non_prose_lines_cannot_provide_evidence():
    claim = "云砚郡居民参加了藤灯之战。"
    assert not extract_relations("假说", claim, [])
    assert not extract_relations("", "~~~\n" + claim + "\n~~~", [])
    assert not extract_relations("", "> " + claim, [])
    assert not analyze("", "机密：" + claim)[1]
    assert not extract_relations("", "舟" * 100_000 + claim, [])
