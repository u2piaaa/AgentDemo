"""A namesake article is a reading aid. It must not create edges or assert facts."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import event, update
from test_body_facts import claim, index, library as library

from app.models import BodyIndex, BodyTerm, LibraryItem, SpaceLink
from app.services import body_map as atlas

HOUSE = "银礁家族"
ROOT = "house:" + HOUSE
TOPICS = ["家徽", "族语", "领地", "人物", "史事", "文化", "器物"]


async def article(db, owner, space, flag, *, title=HOUSE, tag="港志"):
    quote = (
        f"{HOUSE}早年使用的家徽是{flag}。族语是“平安渡海”。其领地是浅河湾。"
        "族长曾是一名骑士。历史记载了沙湾之战。当地保留祭典习俗。传家宝是一把长剑"
    )
    return await index(
        db, owner, space, claim(flag, "同段出现", house=HOUSE, quote=quote), title=title, tag=tag
    )


def passages(data, focus=ROOT):
    return next(n for n in data["nodes"] if n["id"] == focus).get("article_passages", [])


@pytest.mark.integration
async def test_namesakes_stay_in_scope_and_do_not_assert_any_new_fact(library):
    db, owner, other, (space, away, foreign) = library
    item, _, body = await article(db, owner, space, "蓝底双鱼", title=HOUSE + " 〔港志〕")
    second, _, _ = await article(db, owner, space, "绿底金鱼", title=HOUSE + "〔编年〕", tag="别本")
    await article(db, owner, away, "黄底白羽")
    await article(db, other, foreign, "赤底白羽")
    for title in ("北港的" + HOUSE, HOUSE + "（传说）", HOUSE + "〔港志〕别册", HOUSE + "〔机密〕"):
        await article(db, owner, space, "紫底白羽", title=title)
    for invalid in ("excluded", "old_version", "old_index", "bad_term", "renamed"):
        bad, doc, _ = await article(db, owner, space, "灰底白羽")
        statement = {
            "excluded": update(SpaceLink)
            .where(SpaceLink.item_id == bad)
            .values(decision="excluded"),
            "old_version": update(LibraryItem).where(LibraryItem.id == bad).values(version=2),
            "old_index": update(BodyIndex).where(BodyIndex.document_id == doc).values(algorithm=0),
            "bad_term": update(BodyTerm).where(BodyTerm.document_id == doc).values(start_char=0),
            "renamed": update(LibraryItem).where(LibraryItem.id == bad).values(title="异名家族"),
        }[invalid]
        await db.execute(statement)
    overview = await atlas.body_map(db, owner, space, kind="house")
    assert all("article_passages" not in n for n in overview["nodes"])
    data = await atlas.body_map(db, owner, space, focus=ROOT, kind="person")
    assert [p["topic"] for p in passages(data)] == [t for t in TOPICS for _ in range(2)]
    assert {p["evidence"]["item_id"] for p in passages(data)} == {str(item), str(second)}
    assert all("house_facts" not in n for n in data["nodes"])
    assert all(e["inferred"] for e in data["edges"])
    tagged = passages(await atlas.body_map(db, owner, space, "港志", focus=ROOT))
    single = passages(
        await atlas.body_map(db, owner, space, focus=ROOT, item_id=item, item_version=1)
    )
    assert [p["topic"] for p in tagged] == TOPICS and tagged == single
    assert "蓝底双鱼" in tagged[0]["evidence"]["excerpt"]
    for p in single:
        e = p["evidence"]
        assert e["item_id"] == str(item) and e["version"] == 1 and e["tags"] == ["港志"]
        assert e["excerpt"] == body[e["start"] : e["end"]]


@pytest.mark.integration
async def test_exact_normalized_title_and_independent_term_before_candidate_cap(library):
    db, owner, _, (space, *_) = library
    focus = "house:house larksail"
    note = claim(
        "a blue gull",
        "同段出现",
        house="House Larksail",
        quote="House Larksail once used a blue gull as its sigil",
    )
    for i in range(9):
        await index(db, owner, space, note, title=f"House Larksail ({i})")
    await article(db, owner, space, "金色松针", title="House Larksail")
    item, _, body = await index(db, owner, space, note, title="ＨＯＵＳＥ　   LARKSAIL 〔卷一〕")
    data = await atlas.body_map(db, owner, space, focus=focus)
    (p,) = passages(data, focus)
    e = p["evidence"]
    assert p["topic"] == "家徽" and e["item_id"] == str(item)
    assert e["excerpt"] == body[e["start"] : e["end"]]


@pytest.mark.integration
@pytest.mark.parametrize("count", [1, 10])
async def test_one_statement_even_when_many_editions_share_a_source(library, monkeypatch, count):
    from app.services import body_article_passages as reader

    db, owner, _, (space, *_) = library
    for _ in range(count - 1):
        await article(db, owner, space, "白底蓝鱼", title=HOUSE + "〔手稿〕")
    await article(db, owner, space, "青底双鱼", title=HOUSE + "〔重印〕", tag="重印")
    calls, reads = [], []
    original = reader.find_topics

    def track(body):
        reads.append(len(body))
        return original(body)

    def before(*args):
        calls.append(args[2])

    monkeypatch.setattr(reader, "find_topics", track)
    nodes = [{"id": ROOT, "label": HOUSE, "kind": "house"}]
    corpus = atlas.scoped(owner, space).subquery()
    event.listen(db.bind.sync_engine, "before_cursor_execute", before)
    try:
        for focus in ("", "person:银礁", "house:未见家族"):
            await reader.attach_passages(db, corpus, nodes, focus, atlas._citation)
        assert not calls and "article_passages" not in nodes[0]
        await reader.attach_passages(db, corpus, nodes, ROOT, atlas._citation)
    finally:
        event.remove(db.bind.sync_engine, "before_cursor_execute", before)
    assert len(calls) == 1 and len(reads) == min(count, 6)
    rows = nodes[0]["article_passages"]
    assert len(rows) == len(TOPICS) * min(2, count)
    assert any("重印" in p["evidence"]["tags"] for p in rows)


def example(body=None, **changes):
    body = body or "🧭\r\n银礁家族见于古籍。\r\n其家徽是银底蓝帆。"
    start = body.index(HOUSE)
    row = dict(
        title=HOUSE,
        item_title=HOUSE,
        version=1,
        tags=["海港", "机密"],
        body=body,
        label=HOUSE,
        item_id=uuid4(),
        start_char=start,
        end_char=start + len(HOUSE),
    )
    row.update(changes)
    return SimpleNamespace(**row)


def extract(*rows):
    from app.services import body_article_passages as reader

    return reader._extract(rows, ROOT, atlas._citation)


@pytest.mark.parametrize(
    "changes",
    [
        {"start_char": -1},
        {"end_char": 10**9},
        {"start_char": 8, "end_char": 4},
        {"label": "金礁家族"},
        {"title": HOUSE + "〔港记〕后记"},
        {"item_title": HOUSE + "（支系）"},
        {"title": HOUSE + "〔机密〕"},
        {"body": "机密：银礁家族。\n家徽是银底蓝帆。"},
        {"body": "~~~\n银礁家族\n~~~\n家徽是银底蓝帆。"},
    ],
)
def test_title_or_index_alone_cannot_establish_identity(changes):
    assert not extract(example(**changes))


def test_topic_ranges_are_rechecked_against_the_unmasked_original(monkeypatch):
    from app.services import body_article_passages as reader

    row = example("🧭\r\n银礁家族有古籍。\r\n机密：伪造家徽。\r\n族语是“迎潮”。\r\n" + "雨" * 600)
    secret = row.body.index("伪造")
    start = row.body.index("族语")
    stop = row.body.index("。", start) + 1

    def broken(masked):
        assert "伪造" not in masked and len(masked) == len(row.body)
        return [
            ("族语", start, stop),
            ("族语", 0, 20),
            ("家徽", secret, secret + 4),
            ("未知", 0, 3),
            ("文化", 0, 0),
            ("人物", -1, 1),
            ("器物", stop, stop + 481),
            ("领地", len(masked) - 2, len(masked) + 1),
        ]

    monkeypatch.setattr(reader, "find_topics", broken)
    (reading,) = extract(row)
    e = reading["evidence"]
    assert reading["topic"] == "族语" and e["tags"] == ["海港"]
    assert e["excerpt"] == row.body[e["start"] : e["end"]] == "族语是“迎潮”。"


@pytest.mark.parametrize("tail,expected", [("", True), ("\r\n续文", True), ("但已更改。", False)])
def test_prefix_discards_a_partial_last_line_not_complete_lines(tail, expected):
    start = "🧭银礁家族记。\r\n"
    last = "\r\n家徽是银底蓝帆。"
    body = start + "。" * (96 * 1024 - len(start + last)) + last + tail
    assert bool(extract(example(body))) is expected
