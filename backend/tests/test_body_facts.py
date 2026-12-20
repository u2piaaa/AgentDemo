"""Evidence on visible house nodes, independent of tokenization and edge cutoffs."""

import os
from types import SimpleNamespace
from uuid import uuid4

from fastapi import HTTPException
import pytest
from sqlalchemy import event, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.models import (
    BodyIndex,
    BodyLink,
    BodyTerm,
    KnowledgeDocument,
    LibraryItem,
    MemorySpace,
    SpaceLink,
    User,
)
from app.services import body_index, body_map as atlas

HOUSE = "青桅家族"
ROOT = "house:" + HOUSE


def example(**changes):
    row = dict(
        left_node=ROOT,
        subject=HOUSE,
        predicate="家徽",
        right_node="object:银色潮汐",
        kind="object",
        value="银色潮汐",
        title="航海志",
        piece="青桅家族的家徽是银色潮汐",
        item_id=uuid4(),
        version=1,
        tags=["卷一", "机密"],
    )
    row.update(changes)
    row.setdefault("start_char", 3)
    row.setdefault("end_char", row["start_char"] + len(row["piece"]))
    return SimpleNamespace(**row)


@pytest.mark.parametrize(
    "changes",
    [
        {"subject": "潮叶家族"},
        {"left_node": "house:银灯家族"},
        {"left_node": "person:青桅家族"},
        {"value": "红色潮汐"},
        {"right_node": "object:红色潮汐"},
        {"right_node": "culture:银色潮汐"},
        {"kind": "person", "right_node": "person:银色潮汐"},
        {"predicate": "地域关联"},
        {"title": "私人密码"},
        {"piece": "机密家族的家徽是银色潮汐", "subject": "机密家族", "left_node": "house:机密家族"},
        {"start_char": -2},
        {"end_char": 3},
        {"end_char": 9_999},
        {"end_char": 1},
        {"piece": "青桅家族的家徽是" + "雨" * 474 + "银色潮汐", "end_char": 490},
        {"right_node": "object:青桅", "value": "青桅"},
    ],
)
def test_no_evidence_for_mismatched_or_private_literals(changes):
    assert atlas._fact(example(**changes)) is None


@pytest.mark.parametrize("length", [1, 2, 48, 108, 109])
def test_limits_and_literal_spelling(length):
    value = "叶" * length
    clause = "青桅家族的家徽是" + value
    row = example(piece=clause, end_char=3 + len(clause), value=value, right_node="object:" + value)
    result = atlas._fact(row)
    if 2 <= length <= 108:
        assert result["value"] == value and result["evidence"]["tags"] == ["卷一"]
    else:
        assert result is None


@pytest.mark.parametrize(
    ("subject", "value", "quote", "original"),
    [
        ("银枫家族", "银枫", "银枫家族的家徽是银枫", "银枫"),
        (
            "House Tide",
            "Blue Tide",
            "ＨＯＵＳＥ ＴＩＤＥ uses a Ｂｌｕｅ　Ｔｉｄｅ",
            "Ｂｌｕｅ　Ｔｉｄｅ",
        ),
        ("House Hare", "flare", "House Hare bears a ﬂare", "ﬂare"),
        ("House Ember", "rise again.", 'House EMBER: "Rise   Again."', "Rise   Again."),
    ],
)
def test_values_use_the_actual_spelling_outside_the_subject(subject, value, quote, original):
    row = example(
        subject=subject,
        left_node="house:" + body_index.normalize(subject),
        value=value,
        right_node="object:" + body_index.normalize(value),
        piece=quote,
    )
    assert atlas._fact(row)["value"] == original


def test_shared_term_uses_the_selected_houses_motto_not_its_earlier_sigil():
    body = (
        'House Elm\'s words are "silver pine". '
        'House Mist\'s sigil is a silver pine. Their words are "Silver Pine".'
    )
    terms, links, _ = body_index.analyze("Coastal Notes", body)
    labels = {n["node"]: n["label"] for n in terms}
    (edge,) = [
        e for e in links if e["left_node"] == "house:house mist" and e["predicate"] == "族语"
    ]
    quote = body[edge["start_char"] : edge["end_char"]]
    row = example(
        **edge,
        subject=labels[edge["left_node"]],
        kind="culture",
        value=labels[edge["right_node"]],
        piece=quote,
    )
    assert row.value == "silver pine"
    result = atlas._fact(row)
    assert result["value"] == "Silver Pine"
    assert result["evidence"]["excerpt"] == quote


@pytest.mark.parametrize(
    "predicate,kind,first,declared,original",
    [
        ("家徽", "object", "red pine", "Ｒｅｄ　Ｐｉｎｅ", "Ｒｅｄ　Ｐｉｎｅ"),
        ("家徽", "object", "flare", "ﬂare", "ﬂare"),
        ("族语", "culture", "rise now.", "“Rise   Now.”", "Rise   Now."),
        ("族语", "culture", "Rise", "「RISE」", "RISE"),
        ("族语", "culture", "Rise", "『RISE』", "RISE"),
    ],
)
def test_description_keeps_the_final_literal_even_when_an_earlier_word_matches_exactly(
    predicate, kind, first, declared, original
):
    row = example(
        piece=f"{HOUSE}（{first}）的{predicate}是{declared}",
        value=first,
        right_node=f"{kind}:{body_index.normalize(first)}",
        predicate=predicate,
        kind=kind,
    )
    assert atlas._fact(row)["value"] == original


@pytest.mark.parametrize("ending", ["银色潮汐并不是家徽", "“银色潮汐」", "「另一幅银色潮汐」"])
def test_literal_requires_the_recorded_endpoint_not_an_unrelated_mention(ending):
    assert atlas._fact(example(piece=f"{HOUSE}在银色潮汐港。其家徽是{ending}")) is None


def test_a_seat_can_precede_a_house_but_only_when_it_has_its_own_span():
    row = example(
        subject="淡屿堡的青桅家族",
        left_node="house:淡屿堡的青桅家族",
        value="淡屿堡",
        kind="place",
        predicate="驻地",
        right_node="place:淡屿堡",
        piece="淡屿堡是淡屿堡的青桅家族驻地",
    )
    assert atlas._fact(row)["value"] == "淡屿堡"
    row.piece = "淡屿堡的青桅家族驻地"
    row.end_char = row.start_char + len(row.piece)
    assert atlas._fact(row) is None


@pytest.fixture
async def library():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not configured")
    engine = create_async_engine(url)
    try:
        # No commit. All users, docs and indexes live only inside this transaction.
        async with AsyncSession(engine, expire_on_commit=False) as db:
            owner, other = uuid4(), uuid4()
            for user in (owner, other):
                name = "facts_" + user.hex
                db.add(
                    User(id=user, username=name, username_normalized=name, password_hash="fixture")
                )
            await db.flush()
            ids = [uuid4() for _ in range(3)]
            for key, user in zip(ids, (owner, owner, other), strict=True):
                db.add(
                    MemorySpace(
                        id=key,
                        user_id=user,
                        name=key.hex,
                        description="",
                        icon="spark",
                        color="plum",
                        keywords=[],
                    )
                )
            await db.flush()
            yield db, owner, other, ids
    finally:
        await engine.dispose()


def claim(value, predicate="家徽", kind="object", *, house=HOUSE, quote=None):
    return house, predicate, kind, value, quote or f"{house}的{predicate}是{value}"


async def index(db, owner, space, *claims, tag="手记", title="云帆志"):
    body = "🧭 卷首。\r\n" + "潮记。" * 30 + "。".join(c[-1] for c in claims) + "。另见卷末。"
    item = LibraryItem(user_id=owner, kind="document", title=title, tags=[tag], version=1)
    db.add(item)
    await db.flush()
    db.add(SpaceLink(item_id=item.id, space_id=space, decision="manual"))
    doc = KnowledgeDocument(
        user_id=owner,
        item_id=item.id,
        source_type="note",
        title=title,
        version=1,
        library_text=body,
        status="indexed",
    )
    db.add(doc)
    await db.flush()
    db.add(
        BodyIndex(
            document_id=doc.id,
            algorithm=body_index.ALGORITHM,
            source_time=doc.updated_at,
            redacted=False,
        )
    )
    await db.flush()
    terms = {}
    for house, predicate, kind, value, quote in claims:
        start = body.index(quote)
        nodes = []
        for typ, label in (("house", house), (kind, value)):
            key = typ + ":" + body_index.normalize(label)
            pos = start + quote.index(label)
            terms.setdefault(
                key,
                BodyTerm(
                    document_id=doc.id,
                    node=key,
                    kind=typ,
                    label=label,
                    mentions=1,
                    start_char=pos,
                    end_char=pos + len(label),
                ),
            )
            nodes.append(key)
        db.add(
            BodyLink(
                document_id=doc.id,
                left_node=nodes[0],
                right_node=nodes[1],
                predicate=predicate,
                inferred=predicate == "同段出现",
                start_char=start,
                end_char=start + len(quote),
            )
        )
    db.add_all(terms.values())
    await db.flush()
    return item.id, doc.id, body


def details(data, key=ROOT):
    return next(n.get("house_facts", []) for n in data["nodes"] if n["id"] == key)


@pytest.mark.integration
async def test_scope_priority_distinct_values_and_verbatim_locations(library):
    db, owner, other, (space, away, foreign) = library
    quote = "据桅楼手稿记载，青桅家族的家徽是靛蓝银浪"
    item, _, body = await index(
        db,
        owner,
        space,
        claim("冰廊郡", "驻地", "region"),
        claim("听潮而行", "族语", "culture"),
        claim("靛蓝银浪", quote=quote),
        claim("旧湾港", "昔日驻地", "place"),
        claim("蓝苇城", "地域关联", "place"),
        claim("银桅堡", "封地", "place"),
        title=HOUSE + " 〔卷一〕",
    )
    await index(db, owner, space, claim("靛蓝银浪"))
    await index(db, owner, space, claim("红船"), tag="别本")
    await index(db, owner, space, claim("绯云铁鸥"), tag="外传")
    await index(db, owner, away, claim("其他阁标"))
    await index(db, other, foreign, claim("异主阁标"))
    local = await atlas.body_map(db, owner, space, kind="house")
    rows = details(local)
    assert [(f["predicate"], f["value"], f["alternatives"]) for f in rows] == [
        ("家徽", "靛蓝银浪", True),
        ("家徽", "红船", True),
        ("族语", "听潮而行", False),
        ("驻地", "冰廊郡", False),
    ]
    assert rows[0]["evidence"]["excerpt"] == quote
    assert "其他阁标" not in str(local) and "异主阁标" not in str(local)
    assert "异主阁标" not in str(await atlas.body_map(db, owner, None, kind="house"))
    with pytest.raises(HTTPException) as err:
        await atlas.body_map(db, owner, foreign, kind="house")
    assert err.value.status_code == 404
    tagged = details(await atlas.body_map(db, owner, space, "手记", focus=ROOT, kind="person"))
    assert len(tagged) == 3 and not any(f["alternatives"] for f in tagged)
    single = await atlas.body_map(db, owner, space, focus=ROOT, item_id=item, item_version=1)
    assert details(single) == tagged
    for row in tagged:
        e = row["evidence"]
        assert e["item_id"] == str(item) and e["version"] == 1 and e["tags"] == ["手记"]
        assert row["value"] in e["excerpt"] == body[e["start"] : e["end"]]
        assert "另见" not in e["excerpt"]


@pytest.mark.integration
async def test_one_identity_across_spellings_and_no_invalid_kinds(library):
    db, owner, _, (space, *_) = library
    house = "House Mistfern"
    exact = "House Mistfern declares its words are “Seek the Tides.”"
    await index(
        db,
        owner,
        space,
        claim("Seek the Tides.", "族语", "culture", house=house, quote=exact),
        claim("Coast", "驻地", "person", house=house),
        claim("Aster", "家徽", "culture", house=house),
        claim("Eel", "同段出现", "object", house=house),
        title=house,
    )
    await index(db, owner, space, claim("SEEK THE TIDES.", "族语", "culture", house=house))
    facts = details(await atlas.body_map(db, owner, space, kind="house"), "house:house mistfern")
    assert len(facts) == 1 and facts[0]["alternatives"] is False
    assert facts[0]["value"] == "Seek the Tides." and facts[0]["evidence"]["excerpt"] == exact


@pytest.mark.integration
async def test_two_houses_can_share_one_indexed_term_but_keep_their_own_spelling(library):
    db, owner, _, (space, *_) = library
    quote = 'House Mist\'s sigil is a silver pine. Their words are "Silver Pine"'
    await index(
        db,
        owner,
        space,
        claim(
            "silver pine",
            "族语",
            "culture",
            house="House Elm",
            quote='House Elm\'s words are "silver pine"',
        ),
        claim("Silver Pine", "族语", "culture", house="House Mist", quote=quote),
    )
    result = await atlas.body_map(db, owner, space, kind="house")
    assert details(result, "house:house elm")[0]["value"] == "silver pine"
    (fact,) = details(result, "house:house mist")
    assert fact["value"] == "Silver Pine" and fact["evidence"]["excerpt"] == quote
    assert not fact["alternatives"]


@pytest.mark.integration
@pytest.mark.parametrize(
    "bad",
    [
        "excluded",
        "version",
        "algorithm",
        "broken",
        "negative",
        "swapped",
        "overrun",
        "inferred",
        "label",
        "secret-title",
        "secret-quote",
    ],
)
async def test_ineligible_or_broken_fact_cannot_change_other_sources(library, bad):
    db, owner, _, (space, *_) = library
    await index(db, owner, space, claim("白帆"))
    item, doc, _ = await index(
        db,
        owner,
        space,
        claim("绛帆", quote="机密：青桅家族的家徽是绛帆" if bad == "secret-quote" else None),
        title="机密卷" if bad == "secret-title" else "舟记",
    )
    if bad == "excluded":
        await db.execute(
            update(SpaceLink).where(SpaceLink.item_id == item).values(decision="excluded")
        )
    elif bad == "version":
        await db.execute(update(LibraryItem).where(LibraryItem.id == item).values(version=2))
    elif bad == "algorithm":
        await db.execute(update(BodyIndex).where(BodyIndex.document_id == doc).values(algorithm=0))
    elif bad == "label":
        await db.execute(
            update(BodyTerm)
            .where(BodyTerm.document_id == doc, BodyTerm.kind == "object")
            .values(label="异名")
        )
    elif not bad.startswith("secret"):
        values = {
            "broken": dict(start_char=2, end_char=4),
            "negative": dict(start_char=-2147483648),
            "swapped": dict(end_char=1),
            "overrun": dict(end_char=2147483647),
            "inferred": dict(inferred=True),
        }
        await db.execute(update(BodyLink).where(BodyLink.document_id == doc).values(**values[bad]))
    result = details(await atlas.body_map(db, owner, space, focus=ROOT))
    assert len(result) == 1 and result[0]["value"] == "白帆" and not result[0]["alternatives"]


@pytest.mark.integration
@pytest.mark.parametrize("count", [1, 90, 175])
async def test_one_extra_statement_for_all_visible_families(library, count):
    db, owner, _, (space, *_) = library
    names = [f"银舟{i:03d}家族" for i in range(count)]
    # Reserve all 90 slots for houses. Facts must not depend on an object
    # surviving the separate map edge cap or becoming a visible neighbour.
    await index(
        db,
        owner,
        space,
        *(claim(n, "分支", "house", house=names[0]) for n in names[1:]),
        *(claim("银帆", house=n) for n in names),
    )
    calls = []

    def before(*args):
        calls.append(args[2])

    event.listen(db.bind.sync_engine, "before_cursor_execute", before)
    try:
        normal = await atlas.body_map(db, owner, space, query="家族")
        prior = len(calls)
        calls.clear()
        enriched = await atlas.body_map(db, owner, space, query="家族", kind="house")
    finally:
        event.remove(db.bind.sync_engine, "before_cursor_execute", before)
    assert not any("house_facts" in n for n in normal["nodes"])
    houses = [n for n in enriched["nodes"] if n["kind"] == "house"]
    assert len(houses) == min(count, 90) and len(calls) == prior + 1
    if count > 90:
        assert enriched["limited"]
    assert all(n["house_facts"][0]["value"] == "银帆" for n in houses)
