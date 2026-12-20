"""End-to-end name, direction and original-coordinate checks for article leads and items."""

import pytest

from app.services.body_index import CO_MENTION, analyze
from app.services.body_relations import extract_relations

_NAME = "白杉河之战"
_DOUBLE = (
    "白杉河之战（Battle of the White Pine）〔远航志 · 第7章〕〔三港志 · 第58章〕 "
    "是白帆之战的初期战役也是青舟家族的第一场战役。这场战役发生在青芦郡的石渡河区域"
)
_DATE = "白杉河之战（Battle at the Pines），是白帆内战中的一场战役。它发生于130 AC，于青芦郡白杉河的一个渡口打响"
_ENGLISH = (
    "The Battle of Cinder Quay was an early battle in the Ember War. "
    "It was fought at a ford on the Lavender River in Amber County"
)


def facts(title, body, only=""):
    terms, relations, _ = analyze(title, body)
    labels = {term["node"]: term["label"] for term in terms}
    result = []
    for row in relations:
        predicate = row["predicate"]
        if predicate == CO_MENTION or (only and predicate != only):
            continue
        quote = body[row["start_char"] : row["end_char"]]
        left, right = labels[row["left_node"]], labels[row["right_node"]]
        assert left in quote and right in quote and len(quote) <= 480
        result.append((left, predicate, right, quote))
    return result


@pytest.mark.parametrize(
    "title,header,lead,end,expected,where",
    [
        (_NAME + " 〔海志〕", "# 白杉河之战\n\n", _DOUBLE, "。", _NAME, "青芦郡"),
        (_NAME + "（白帆内战）〔卷上〕", "\r\n# 白杉河之战\r\n", _DATE, "。", _NAME, "青芦郡"),
        ("Battle of Cinder Quay", "", _ENGLISH, ".", "Battle of Cinder Quay", "Amber County"),
    ],
)
def test_pair_of_sentences_has_one_typed_location_and_both_sources(
    title, header, lead, end, expected, where
):
    source = header + lead + end
    assert facts(title, source, "发生于") == [(expected, "发生于", where, lead)]
    assert any(
        (row["left_kind"], row["right_kind"]) == ("event", "region")
        for row in extract_relations(title, source, [])
        if row["predicate"] == "发生于"
    )


@pytest.mark.parametrize(
    "title,body",
    [
        ("青杉河之战", _DOUBLE + "。"),
        (_NAME + "(青帆)", _DATE + "。"),
        (_NAME + "〔推测〕", _DOUBLE + "。"),
        (_NAME, _DOUBLE + "。但此说存疑。"),
        (_NAME, _DOUBLE.replace("青芦郡", "青芦郡以东") + "。"),
        (_NAME, _DATE.replace("打响", "打响的说法未证实") + "。"),
        (_NAME, _DATE.replace("它发生", "它可能发生") + "。"),
        (_NAME, "> " + _DATE + "。"),
        (_NAME, "```\n" + _DATE + "。\n```"),
        (_NAME, "“" + _DATE + "。”"),
        (_NAME, _DATE.replace("。它", "。\n\n它") + "。"),
        ("Battle of Cinder Quay", _ENGLISH + ". The location is disputed."),
        ("Battle of Cinder Quay", _ENGLISH.replace("in Amber", "near Amber") + "."),
    ],
)
def test_article_lead_must_match_and_cannot_cross_unrelated_or_doubtful_text(title, body):
    assert not facts(title, body, "发生于")


def test_direct_location_supersedes_a_two_sentence_inference_for_the_same_battle():
    for name in ("青芦郡", "星帆郡"):
        direct = "白杉河之战发生在" + name
        assert facts(_NAME, _DATE + "。" + direct + "。", "发生于") == [
            (_NAME, "发生于", name, direct)
        ]


@pytest.mark.parametrize(
    "person,item,clause",
    [
        ("岚冬·风梢", "碧藤", "岚冬·风梢爵士用棘泉家族的族剑碧藤在灰塔前处死了逃兵"),
        (
            "Rani Glowpine",
            "Frostmoth",
            "Ser Rani Glowpine used the sword named Frostmoth to cut the rope",
        ),
        ("Rani Glowpine", "Frostmoth", "Rani Glowpine cut the rope with the sword named Frostmoth"),
        ("栖雪·云枝", "鸣泉", "栖雪·云枝伯爵用巨剑鸣泉将木门劈开"),
    ],
)
def test_use_is_not_holding_owning_or_inheriting(person, item, clause):
    source = "📖\r\n" + clause + ("." if clause.isascii() else "。")
    assert facts("沿海纪事", source) == [(person, "使用过", item, clause)]


@pytest.mark.parametrize(
    "clause",
    [
        "岚冬·风梢爵士用棘泉家族的族剑碧藤在灰塔前处死逃兵的传闻",
        "霜澜·风叶用巨剑烟波将武器赠给了郡主",
        "霜澜·风叶用巨剑烟波将刀刃重铸",
        "霜澜·风叶决定用巨剑烟波将木门劈开",
        "霜澜·风叶用巨剑烟波将要斩断铁索",
        "Mora Seedrake used Glowmire to reforge an axe",
        "Mora Seedrake used Glowmire to give her a name",
        "Mora Seedrake used Glowmire to claim the crown",
        "Mora Seedrake used Glowmire to say goodbye",
        "Mora Seedrake used Glowmire to transfer the funds",
        "Ser Rani Glowpine used the sword named Frostmoth to represent autumn",
    ],
)
def test_require_an_explicit_action_even_if_item_kind_already_known(clause):
    terms = [
        {"label": name, "kind": "object"} for name in ("碧藤", "烟波", "Glowmire", "Frostmoth")
    ]
    rows = extract_relations("", clause, terms)
    assert not [r for r in rows if r["predicate"] == "使用过"]


@pytest.mark.parametrize(
    "body,role",
    [
        ("柳溪·云禾手持佩剑清荷在台阶上等着", "曾手持"),
        ("柳溪·云禾持有佩剑清荷十年", "持有"),
        ("柳溪·云禾的佩剑是清荷已有十年", "持有"),
        ("柳溪·云禾的佩剑是清荷", "持有"),
    ],
)
def test_holding_resolves_an_object_name_without_its_duration_or_following_scene(body, role):
    assert facts("沿海纪事", body + "。") == [("柳溪·云禾", role, "清荷", body)]
    nodes = analyze("沿海纪事", body + "。")[0]
    assert [n["label"] for n in nodes if n["kind"] == "object"] == ["清荷"]


@pytest.mark.parametrize(
    "body",
    [
        "柳溪·云禾命手下手持佩剑清荷在台阶上等着",
        "柳溪·云禾命令护卫手持佩剑清荷",
        "柳溪·云禾让护卫手持佩剑清荷",
        "柳溪·云禾手持佩剑清荷在画中",
        "柳溪·云禾的佩剑是清荷的复制品",
        "柳溪·云禾的佩剑是清荷一事尚无定论",
        "Sir Rowan Dusk was the ancestral sword of House Dawn",
        "Firebright was the ancestral sword of House Dawn, or so legend says",
        "It is the ancestral sword of House Dawn",
        "An Artist is the ancestral sword of House Dawn",
        "Ser Keir Vale was a knight of House Dawn in a dream",
        "The inscription on the plaque was a sword owned by Lord Rowan Dusk",
    ],
)
def test_only_complete_weapon_assertions_with_a_named_holder(body):
    assert facts("沿海纪事", body + ("." if body.isascii() else "。")) == []


@pytest.mark.parametrize(
    "body,triple",
    [
        (
            "Fox's Talon was a sword owned by Prince Tamar Rowglass",
            ("Tamar Rowglass", "曾持有", "Fox's Talon"),
        ),
        (
            "Crane’s Wing is a sword owned by Lady Lynn Hawthorn",
            ("Lynn Hawthorn", "持有", "Crane’s Wing"),
        ),
        (
            "Ser Tor Dusk was the younger brother of Lord Fenn Dusk and one of his most trusted officers in the Dusk army during the War of Rain",
            ("Fenn Dusk", "兄弟", "Tor Dusk"),
        ),
        (
            "初禾·焰松（Seed Pine）是历史上生活在晨辉世纪的一位焰松家族成员，他是晴潮岛领主松盏·焰松的长子",
            ("初禾·焰松", "曾隶属于", "焰松家族"),
        ),
    ],
)
def test_complete_introduction_keeps_name_and_rank_qualifiers(body, triple):
    assert facts("沿海纪事", body + ("." if body.isascii() else "。")) == [(*triple, body)]
