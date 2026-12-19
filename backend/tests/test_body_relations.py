"""Original fictional examples. Evidence must stand on the body alone."""

import pytest

from app.services.body_relations import extract_relations


def terms_for(text, labels):
    items = []
    for label, kind in labels.items():
        start = text.index(label)
        items.append(dict(label=label, kind=kind, count=1, start=start, end=start + len(label)))
    return items


@pytest.mark.parametrize(
    ("sentence", "triple", "kinds"),
    [
        ("云禾·风帆的父亲是岚石·风帆。", ("云禾·风帆", "父亲", "岚石·风帆"), ("person", "person")),
        ("青芜是溪羽的母亲。", ("溪羽", "母亲", "青芜"), ("person", "person")),
        ("梅岚是瑞栗之女。", ("瑞栗", "女儿", "梅岚"), ("person", "person")),
        ("温絮嫁给了简辰。", ("温絮", "配偶", "简辰"), ("person", "person")),
        ("伊苓·白鹭出身于白鹭家族。", ("伊苓·白鹭", "出身于", "白鹭家族"), ("person", "house")),
        ("白鹭家族与砂鲸家族联姻。", ("白鹭家族", "联姻", "砂鲸家族"), ("house", "house")),
        ("白鹭家族与银隼家族世代为敌。", ("白鹭家族", "敌对", "银隼家族"), ("house", "house")),
        ("银隼家族的封地是雨鸣堡。", ("银隼家族", "封地", "雨鸣堡"), ("house", "place")),
        ("雨鸣堡是银隼家族的居城。", ("银隼家族", "驻地", "雨鸣堡"), ("house", "place")),
        ("雨鸣堡位于雾枝郡。", ("雨鸣堡", "位于", "雾枝郡"), ("place", "region")),
        ("雨鸣堡坐落於檸花島。", ("雨鸣堡", "位于", "檸花島"), ("place", "place")),
        ("云禾·风帆效忠于银隼家族。", ("云禾·风帆", "效忠", "银隼家族"), ("person", "house")),
        ("蓝杉卫队参与了落叶之战。", ("蓝杉卫队", "参与", "落叶之战"), ("group", "event")),
        ("云禾在雨鸣堡之战中阵亡。", ("云禾", "阵亡于", "雨鸣堡之战"), ("person", "event")),
        ("水灯节起源于紫杉镇。", ("水灯节", "起源于", "紫杉镇"), ("culture", "place")),
        ("洛茵信奉银沙教。", ("洛茵", "信奉", "银沙教"), ("person", "culture")),
        ("寒枝剑是洛茵的佩剑。", ("洛茵", "持有", "寒枝剑"), ("person", "object")),
        ("洛茵持有琉光权杖。", ("洛茵", "持有", "琉光权杖"), ("person", "object")),
        (
            "Tela Moonfen is the eldest son of Sir Irven Moonfen.",
            ("Irven Moonfen", "儿子", "Tela Moonfen"),
            ("person", "person"),
        ),
        (
            "Tela Moonfen's mother is Miri Zeph.",
            ("Tela Moonfen", "母亲", "Miri Zeph"),
            ("person", "person"),
        ),
        (
            "Miri Zeph married Lovin Moonfen.",
            ("Miri Zeph", "配偶", "Lovin Moonfen"),
            ("person", "person"),
        ),
        (
            "Tela Moonfen is a member of House Moonfen.",
            ("Tela Moonfen", "隶属于", "House Moonfen"),
            ("person", "house"),
        ),
        (
            "House Moonfen is sworn to House Eversail.",
            ("House Moonfen", "效忠", "House Eversail"),
            ("house", "house"),
        ),
        (
            "House Moonfen is allied with House Eversail.",
            ("House Moonfen", "结盟", "House Eversail"),
            ("house", "house"),
        ),
        (
            "Cloudspoke Keep is the ancestral seat of House Moonfen.",
            ("House Moonfen", "驻地", "Cloudspoke Keep"),
            ("house", "place"),
        ),
        (
            "Cloudspoke Keep is located in Silvermere Province.",
            ("Cloudspoke Keep", "位于", "Silvermere Province"),
            ("place", "region"),
        ),
        (
            "Tela Moonfen fought in the Battle of Spring Glass.",
            ("Tela Moonfen", "参与", "Battle of Spring Glass"),
            ("person", "event"),
        ),
        (
            "Tela Moonfen wields the sword Rainshard.",
            ("Tela Moonfen", "持有", "Rainshard"),
            ("person", "object"),
        ),
        (
            "The Lantern Festival originated in Briarweft.",
            ("Lantern Festival", "起源于", "Briarweft"),
            ("culture", "place"),
        ),
    ],
)
def test_literal_bilingual_endpoints_without_catalog(sentence, triple, kinds):
    text = "🗺️ 目录\r\n\n  " + sentence + "\n补记。"
    matches = extract_relations("杂记", text, [])
    (row,) = matches
    assert (row["left"], row["predicate"], row["right"]) == triple
    assert (row["left_kind"], row["right_kind"]) == kinds
    assert set(row) == {"left", "left_kind", "predicate", "right", "right_kind", "start", "end"}
    assert text[row["start"] : row["end"]].strip("。.") == sentence.rstrip("。.")
    assert 0 <= row["start"] < row["end"] <= len(text)


@pytest.mark.parametrize(
    "sentence",
    [
        "云禾和雨鸣堡在同一页被提到。",
        "雨鸣堡、云禾、琉光权杖。",
        "云禾并未持有琉光权杖。",
        "云禾不再持有琉光权杖。",
        "云禾从未持有琉光权杖。",
        "传闻云禾持有琉光权杖。",
        "有人说，云禾持有琉光权杖。",
        "云禾持有琉光权杖，尚无证据。",
        "云禾持有琉光权杖吗？",
        "云禾持有琉光权杖的说法已被否认。",
        "如果云禾持有琉光权杖，城门就会打开。",
        "据说，云禾自称持有琉光权杖。",
        "冒充云禾的人持有琉光权杖。",
        "他持有琉光权杖。",
        "有人写道：“旧历四年。云禾持有琉光权杖。旅程开始了。”",
        "云禾持有琉光权杖，实为冒名顶替。",
        "云禾持有琉光权杖或寒枝剑。",
        "云禾持有琉光权杖与寒枝剑的仿制品。",
        "Aria Moonshell and House Moonfen were mentioned together.",
        "Rumor has it that Aria Moonshell was born in Briarweft.",
        "Aria Moonshell did not marry Miren Eversail.",
        "Aria Moonshell was allegedly born in Briarweft.",
        "According to a legend, Aria Moonshell was born in Briarweft.",
        "Aria Moonshell was born in Briarweft, a disputed claim.",
        "She said, “First note. Aria Moonshell was born in Briarweft. Next note.”",
        "'Aria Moonshell was born in Briarweft.'",
        "Aria Moonshell was born in Briarweft?",
        "Aria Moonshell claims to be a member of House Moonfen.",
        "Aria Moonshell will marry Hiren Eversail.",
        "She was born in Briarweft.",
        "配偶：云禾。",
        "云禾是银隼家族的冒名继承人。",
        "听闻云禾持有寒枝剑。",
        "洛水说，云禾持有寒枝剑。",
        "坊间流传，云禾持有寒枝剑。",
        "洛水认为，云禾持有寒枝剑。",
        "书中提到，云禾持有寒枝剑。",
        "云禾想持有寒枝剑。",
        "云禾有望持有寒枝剑。",
        "云禾应持有寒枝剑。",
        "云禾持有寒枝剑，但真伪待考。",
        "云禾持有寒枝剑，这一点仍有争议。",
        "云禾的母亲是何人。",
        "霜月堡位于雨鸣堡以北。",
        "云禾的父亲是霜月堡。",
        "云禾是云禾的父亲。",
        "云禾参与了日常讨论。",
        "许多人物效忠银隼家族。",
        "Aria Moonshell was born in Briarweft, or so they say.",
        "She reported, Aria Moonshell was born in Briarweft.",
        "A book states, Aria Moonshell was born in Briarweft.",
        "Aria Moonshell was born in Briarweft, although this is uncertain.",
        "Rose Vale married Mist Hazel, provided that the stories are true.",
        "Aria Moonshell is the mother of Her Sons.",
        "The King of Rain married Lady Mist.",
        "Aria Moonshell was born in Briarweft, but the exact location is unknown.",
        "Aria Moonshell was born in Briarweft, contrary to public opinion.",
        "Aria Moonshell is the daughter of Another Villager.",
    ],
)
def test_cooccurrence_nonfacts_and_quotations_do_not_suffice(sentence):
    labels = {
        "云禾": "person",
        "琉光权杖": "object",
        "Aria Moonshell": "person",
        "Briarweft": "place",
    }
    terms = terms_for(sentence, {k: v for k, v in labels.items() if k in sentence})
    assert extract_relations("云禾", sentence, terms) == []


def test_terms_specify_ambiguous_types_but_never_supply_absent_evidence():
    text = "石羽效忠暮原。石羽参与了烛潮。"
    terms = terms_for(text, {"石羽": "person", "暮原": "group", "烛潮": "event"})
    terms.append(dict(label="远岭", kind="region", count=9, start=0, end=2))
    rows = extract_relations("远岭", text, terms)
    assert [(r["right"], r["right_kind"]) for r in rows] == [("暮原", "group"), ("烛潮", "event")]
    assert all("远岭" not in (r["left"], r["right"]) for r in rows)


def test_late_evidence_is_bounded_unique_and_local_to_its_assertion():
    start = "普通记述没有关系。" * 9000 + "“云禾持有琉光权杖。”\n"
    body = "云禾持有琉光权杖。"
    rows = extract_relations("目录", start + body * 3, [])
    assert len(rows) == 1 and rows[0]["start"] == len(start)
    doc = "".join(f"{chr(0x5100 + i)}木堡位于星沙郡。" for i in range(70))
    rows = extract_relations("", doc, [])
    assert len(rows) == 40 and rows == extract_relations("", doc, [])
    assert len({r["left"] for r in rows}) == 40


@pytest.mark.parametrize(
    ("text", "facts"),
    [
        (
            "星澜家族（House Tidecrest）是霜眠郡的统治家族，其居城是云锁堡。",
            [("星澜家族", "统治", "霜眠郡"), ("星澜家族", "驻地", "云锁堡")],
        ),
        (
            "云锁堡的星澜家族（House Tidecrest），是霜眠郡的一个贵族家族。",
            [("星澜家族", "来自", "云锁堡"), ("星澜家族", "来自", "霜眠郡")],
        ),
        ("星澜家族（House Tidecrest）是霜眠郡的主要家族之一。", [("星澜家族", "来自", "霜眠郡")]),
        ("暮岚（Mistfall）是星澜家族的祖传宝剑。", [("星澜家族", "祖传器物", "暮岚")]),
        ("暮岚（Mistfall）是星澜家族祖传的霜钢长剑。", [("星澜家族", "祖传器物", "暮岚")]),
        ("暮岚是星澜家族祖传的霜钢打造的长剑。", [("星澜家族", "祖传器物", "暮岚")]),
        (
            "云锁堡（Cloudrest）是星澜家族祖传的城堡和霜眠郡的中心。",
            [("星澜家族", "驻地", "云锁堡")],
        ),
        ("云锁堡是霜眠郡的一座城堡。", [("云锁堡", "位于", "霜眠郡")]),
        ("云锁堡是位于霜眠郡的一座城堡。", [("云锁堡", "位于", "霜眠郡")]),
        (
            "春晖·星澜爵士（Ser Dawning Tidecrest）是来自星澜家族的一名骑士。",
            [("春晖·星澜", "出身于", "星澜家族")],
        ),
        ("春晖·星澜爵士是星澜家族的一名成员。", [("春晖·星澜", "隶属于", "星澜家族")]),
        ("春晖·星澜是星澜家族的族长。", [("星澜家族", "族长", "春晖·星澜")]),
        (
            "春晖·星澜是康砚·星澜爵士的儿子，来自星澜家族。",
            [("康砚·星澜", "儿子", "春晖·星澜"), ("春晖·星澜", "出身于", "星澜家族")],
        ),
        ("春晖·星澜，是康砚·星澜爵士的第三子。", [("康砚·星澜", "儿子", "春晖·星澜")]),
        ("春晖·星澜是康砚·星澜爵士的长子和继承人。", [("康砚·星澜", "儿子", "春晖·星澜")]),
        ("春晖·星澜是康砚·星澜爵士的私生子。", [("康砚·星澜", "儿子", "春晖·星澜")]),
        (
            "House Tidecrest of Cloudrest is one of the Great Houses of Morningvale.",
            [("House Tidecrest", "来自", "Cloudrest")],
        ),
        (
            "House Tidecrest of Cobalt Stones is one of the Great Houses of Morningvale.",
            [("House Tidecrest", "来自", "Cobalt Stones")],
        ),
        ("〔S02E01〕，春晖·星澜是星澜家族的族长。", [("星澜家族", "族长", "春晖·星澜")]),
        (
            "House Tidecrest〔S02E01〕 of Dew's Keep is a Great House of Morningvale.",
            [("House Tidecrest", "来自", "Dew's Keep")],
        ),
        (
            "Cloudrest is the ancestral castle and seat of power of House Tidecrest.",
            [("House Tidecrest", "驻地", "Cloudrest")],
        ),
        (
            "Cloudrest is the capital of the Kingdom of Whitestars and the seat and the ancestral home of the royal House Tidecrest.",
            [("House Tidecrest", "驻地", "Cloudrest")],
        ),
    ],
)
def test_disambiguated_encyclopedia_forms(text, facts):
    from app.services.body_terms import extract_terms

    expected = set(facts)
    for terms in ([], extract_terms("", text)):
        rows = extract_relations("", text, terms)
        assert {(e["left"], e["predicate"], e["right"]) for e in rows} == expected
        for r in rows:
            evidence = text[r["start"] : r["end"]]
            assert r["left"] in evidence and r["right"] in evidence
            assert len(evidence) <= 200


@pytest.mark.parametrize(
    "sentence",
    [
        "目前位于雨鸣堡。",
        "尤其是云禾的父亲。",
        "他出生于雾枝郡。",
        "重新效忠星澜家族。",
        "一些则继续效忠云禾。",
        "都成为星澜家族的封地。",
        "以北位于雾枝郡。",
        "最小是洛茵的弟弟。",
        "派她南下与洛茵交涉结盟。",
        "他领军参与了霜眠之战。",
        "她答应嫁给康砚。",
        "当洛茵在霜眠之战中阵亡。",
        "两人各持有一把长剑。",
        "为纪念洛茵嫁给康砚。",
        "云禾真正的父亲是洛茵。",
        "虽然云禾是洛茵的父亲。",
        "公主最终同意嫁给康砚。",
        "腰间佩戴一柄长剑。",
        "春晖·星澜（冒充云禾）是康砚·星澜的儿子。",
        "春晖·星澜（Dawning Tidecrest）被认为是康砚·星澜的私生子。",
        "传闻春晖·星澜是康砚·星澜的儿子，来自星澜家族。",
        "他是康砚·星澜的长子，来自星澜家族。",
        "其居城是霜眠堡。",
        "爵士，来自星澜家族。",
        "星澜家族被传是霜眠郡的统治家族。",
        "House Tidecrest of Cloudrest was rumored to be a great house.",
    ],
)
def test_modifiers_narrative_and_aliases_never_supply_an_endpoint(sentence):
    from app.services.body_terms import extract_terms

    for terms in ([], extract_terms("星澜家族", sentence)):
        assert extract_relations("星澜家族", sentence, terms) == []


@pytest.mark.parametrize(
    "bad",
    [
        "有传他是晴岚的儿子。",
        "那位游商揭示其父亲是云禾。",
        "可能是青涧家族的一员。",
        "并令云禾·风帆嫁给洛茵。",
        "狼雨之战中参与了落叶之战。",
        "于洛茵·白羽效忠云禾。",
        "重新宣誓效忠云禾。",
        "另一个女人嫁给洛茵。",
        "直到云禾嫁给洛茵。",
        "雨鸣堡位于岛上。",
        "雨鸣堡位于西塔上面。",
        "雨鸣堡位于雾枝郡南部。",
        "雨鸣堡位于悬崖边。",
        "雨鸣堡位于高墙旁。",
        "刚好位于雨鸣堡。",
        "云禾原本位于雨鸣堡。",
        "琥珀堡是有围墙的一座城堡。",
        "历史上白羽家族的封地是秋桥。",
        "北塔叛乱时期白羽家族的族长是洛茵。",
        "沙苑之战期间星澜家族的居城是秋桥。",
        "晨露家族的驻地是位于雾枝郡。",
        "发现他是云禾的兄弟。",
        "于云禾·星澜效忠洛茵。",
        "她说要嫁给洛茵。",
        "惯用手持寒枝剑。",
        "跟随云禾·明溪参加了雨声之战。",
        "公爵假意与晨露家族结盟。",
        "云禾拒绝效忠白鹭家族。",
        "试图把她嫁给云禾。",
        "希望能让她嫁给云禾。",
        "带领全家效忠白鹭家族。",
        "同时参与了霜眠之战。",
        "正式参与了群山之战。",
        "风帆家族加入星澜家族的行列。",
        "云禾与岚石是水明之父的儿子。",
        "旧时城堡位于河边。",
        "云禾是嶙石之父的兄弟。",
        "琥珀堡是云禾家族祖传的城堡，被认为是伪造的说法。",
        "珠玉堡的晨露家族被谣传是海澜郡的统治家族。",
    ],
)
def test_narration_grammar_is_never_part_of_an_entity(bad):
    from app.services.body_terms import extract_terms

    assert extract_relations("", bad, extract_terms("", bad)) == []


@pytest.mark.parametrize(
    ("text", "triples"),
    [
        (
            "云锁堡的星澜家族（House Tidecrest），是雾枝郡的“领主家族”之一。",
            [("星澜家族", "来自", "云锁堡")],
        ),
        (
            "云锁堡是星澜家族祖传的城堡和霜眠郡的中心，被认为是霜眠郡的首府。",
            [("星澜家族", "驻地", "云锁堡")],
        ),
        ("春晖是康砚和洛茵的长女。", [("康砚", "女儿", "春晖"), ("洛茵", "女儿", "春晖")]),
        (
            "Evan Coldsong is the son of Ben Waverock and Lady Jani Leaf.",
            [("Ben Waverock", "儿子", "Evan Coldsong"), ("Jani Leaf", "儿子", "Evan Coldsong")],
        ),
    ],
)
def test_only_the_unambiguous_portion_of_a_specific_construction_survives(text, triples):
    rows = extract_relations("", text, [])
    assert [(x["left"], x["predicate"], x["right"]) for x in rows] == triples


@pytest.mark.parametrize(
    "sentence",
    [
        "此役发生于千年以前。",
        "春雨发生于凌晨。",
        "霜眠之战发生于五月。",
        "霜眠之战发生在盛夏。",
        "苍梧郡的统治家族是星澜家族，被认为是一派胡言。",
        "雨鸣堡是最富有的一个城堡。",
        "封地位于雨鸣郡。",
        "家族封地位于星原郡。",
        "春水港位于霜眠郡内靠近青蓝堡。",
        "临近雨鸣堡是星澜家族的居城。",
        "旧译春水港是星澜家族的居城。",
        "千年以前雪谷家族的封地是雨鸣堡。",
        "高塔转而与晨海家族结盟。",
        "允许晴岚嫁给云禾。",
        "旧堡最高贵最有权力的晨海家族是一支古老家族。",
        "红木家族的贵族家族晨海家族来自雪岛。",
        "原来云禾是晴岚的弟弟。",
        "晴岚是云禾的第一任妻子的女儿。",
        "春雨之战发生在灰雾岛附近。",
        "听说晨海家族统治碧湖郡。",
        "云禾佩戴一把短剑。",
        "鱼灯节是灰雾人的一个节日吗？",
        "> 旧城纪事。云禾持有寒枝剑。",
        "# 片段。云禾持有寒枝剑。",
        "~~~text\n云禾持有寒枝剑。\n~~~",
    ],
)
def test_imprecise_places_false_births_and_markup(sentence):
    assert extract_relations("", sentence, []) == []


@pytest.mark.parametrize(
    ("sentence", "triple", "kinds"),
    [
        ("春雨之战发生于青眠谷。", ("春雨之战", "发生于", "青眠谷"), ("event", "place")),
        ("春雨之战在霜眠郡爆发。", ("春雨之战", "发生于", "霜眠郡"), ("event", "region")),
        (
            "春雨之战是北岛战争期间的一场战役。",
            ("春雨之战", "属于", "北岛战争"),
            ("event", "event"),
        ),
        ("春雨之战是北岛战争中的一场战役。", ("春雨之战", "属于", "北岛战争"), ("event", "event")),
        (
            "The Battle of Rain Oaks took place at Moonridge Castle.",
            ("Battle of Rain Oaks", "发生于", "Moonridge Castle"),
            ("event", "place"),
        ),
        ("苍梧郡由星澜家族统治。", ("星澜家族", "统治", "苍梧郡"), ("house", "region")),
        ("苍梧郡世代由春水港的星澜家族统治。", ("星澜家族", "统治", "苍梧郡"), ("house", "region")),
        ("星澜家族统治苍梧郡。", ("星澜家族", "统治", "苍梧郡"), ("house", "region")),
        ("苍梧郡的统治家族是星澜家族。", ("星澜家族", "统治", "苍梧郡"), ("house", "region")),
        ("雨灯节是星云教的一个节日。", ("星云教", "节日", "雨灯节"), ("culture", "culture")),
        ("鱼灯节是灰雾人的传统节日。", ("灰雾人", "节日", "鱼灯节"), ("group", "culture")),
        ("灰雾人使用群鹭语。", ("灰雾人", "使用", "群鹭语"), ("group", "culture")),
        ("灰雾人信奉星云教。", ("灰雾人", "信奉", "星云教"), ("group", "culture")),
        ("灰雾人的传统习俗是流云祭。", ("灰雾人", "习俗", "流云祭"), ("group", "culture")),
        ("云禾的佩剑是铁霜。", ("云禾", "持有", "铁霜"), ("person", "object")),
    ],
)
def test_places_history_culture_and_objects(sentence, triple, kinds):
    from app.services.body_terms import extract_terms

    for terms in ([], extract_terms("", sentence)):
        (row,) = extract_relations("", sentence, terms)
        assert (row["left"], row["predicate"], row["right"]) == triple
        assert (row["left_kind"], row["right_kind"]) == kinds


def test_only_the_explicit_geographic_predicate_survives_a_descriptive_prefix():
    text = "旧堡最高贵最有权力的晨海家族是碧湖郡的贵族家族。"
    (row,) = extract_relations("", text, [])
    assert (row["left"], row["predicate"], row["right"]) == ("晨海家族", "来自", "碧湖郡")


@pytest.mark.parametrize(
    "sentence",
    [
        "星澜王朝统治前期。",
        "星澜家族统治近三百年。",
        "星澜家族统治四十年。",
        "星澜家族统治着三座城堡。",
        "星澜家族的居城是北面。",
        "通过联姻与星澜家族结盟。",
        "现率领大军驻扎在星海镇。",
        "古代星澜家族的居城是星海镇。",
        "星澜家族的家堡是东南侧。",
        "小镇位于星海河北岸。",
        "星海镇是宏伟的一座城堡。",
        "海星镇是白色的一座城堡。",
        "冰叶城位于海星镇外。",
        "海星镇位于黄沙河东岸。",
        "冰叶城位于南开岛东南。",
        "冰叶城位于白叶镇北面。",
        "冰叶城位于河畔。",
        "星光剑是云禾的佩剑，原说法系伪造。",
        "三座城堡位于晴海郡。",
        "巨石堡位于高地北侧。",
    ],
)
def test_relative_dates_directions_and_descriptions_are_not_named_places(sentence):
    from app.services.body_terms import extract_terms

    for terms in ([], extract_terms("", sentence)):
        assert extract_relations("", sentence, terms) == []


def test_battle_name_is_not_prefixed_with_location_verb():
    text = "春雨之战是发生在北岛战争中的一场战役。"
    (row,) = extract_relations("", text, [])
    assert row["right"] == "北岛战争"
    assert row["right_kind"] == "event"


@pytest.mark.parametrize(
    ("text", "facts"),
    [
        (
            "星澜家族来自雾枝郡，其居城是雨鸣堡。",
            [("星澜家族", "来自", "雾枝郡"), ("星澜家族", "驻地", "雨鸣堡")],
        ),
        (
            "House Tidecrest comes from Silvermere Province.",
            [("House Tidecrest", "来自", "Silvermere Province")],
        ),
        (
            "House Tidecrest hails from Brightmist Isle.",
            [("House Tidecrest", "来自", "Brightmist Isle")],
        ),
        (
            "青波家族（House Wavecrest）是星海郡的统治家族。其居城是云雾堡。",
            [("青波家族", "统治", "星海郡")],
        ),
        (
            "晴岚是云禾的儿子，暮良来自青波家族。",
            [("云禾", "儿子", "晴岚"), ("暮良", "出身于", "青波家族")],
        ),
        ("云禾的儿子是晴岚，来自青波家族。", [("云禾", "儿子", "晴岚")]),
    ],
)
def test_origin_respects_the_active_subject(text, facts):
    rows = extract_relations("", text, [])
    assert [(x["left"], x["predicate"], x["right"]) for x in rows] == facts


def test_annotated_aliases_never_change_the_original_spans():
    body = (
        "🏔️ 编年史\r\n~~~text\r\n青波家族来自霜河郡。\r\n~~~\r\n"
        "“伪造开头。\r\n李岚·晴海的父亲是康砚·晴海。”\r\n"
        "白（White）羽家族来自云路郡。\n"
        " \t青雪·晴海（Frost of Mist），是悠荷·蓝叶和春晖·晴海的女儿。"
        "春晖·晴海出身於晴海家族。\u2028晨雾堡位於檸花島。\n"
    )
    rows = extract_relations("标题词", body, [])
    assert len(rows) == 4
    assert [row["predicate"] for row in rows] == ["女儿", "女儿", "出身于", "位于"]
    for row in rows:
        evidence = body[row["start"] : row["end"]]
        assert not set("\r\n\u2028").intersection(evidence)
        assert len(evidence) <= 200
        assert all(row[key] in evidence for key in ("left", "right"))


def test_reject_oversized_proper_names_while_retaining_later_claims():
    name = " ".join(["A" + "x" * 21] * 5)
    body = f"{name} married Luwa Frost. " + "云" * 55000 + "。云禾的父亲是晴岚。"
    (row,) = extract_relations("", body, [])
    assert (row["left"], row["right"]) == ("云禾", "晴岚")
    assert body[row["start"] : row["end"]] == "云禾的父亲是晴岚"


@pytest.mark.parametrize(
    "date", ["三月", "正月", "寒冬", "冬季", "盛夏", "秋末", "黄昏", "天亮之前", "凌晨"]
)
def test_chinese_birth_dates_and_seasons_are_not_places(date):
    assert extract_relations("", f"云禾出生于{date}。", []) == []


@pytest.mark.parametrize("date", ["March", "April", "Winter", "Late June", "Early Spring"])
def test_english_birth_dates_and_seasons_are_not_places(date):
    assert extract_relations("", f"Aria Moonshell was born in {date}.", []) == []
