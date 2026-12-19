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
            [("星澜家族", "地域关联", "云锁堡"), ("星澜家族", "地域关联", "霜眠郡")],
        ),
        (
            "星澜家族（House Tidecrest）是霜眠郡的主要家族之一。",
            [("星澜家族", "地域关联", "霜眠郡")],
        ),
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
            [("House Tidecrest", "地域关联", "Cloudrest")],
        ),
        (
            "House Tidecrest of Cobalt Stones is one of the Great Houses of Morningvale.",
            [("House Tidecrest", "地域关联", "Cobalt Stones")],
        ),
        ("〔S02E01〕，春晖·星澜是星澜家族的族长。", [("星澜家族", "族长", "春晖·星澜")]),
        (
            "House Tidecrest〔S02E01〕 of Dew's Keep is a Great House of Morningvale.",
            [("House Tidecrest", "地域关联", "Dew's Keep")],
        ),
        (
            "Cloudrest is the ancestral castle and seat of power of House Tidecrest.",
            [("House Tidecrest", "驻地", "Cloudrest")],
        ),
        (
            "Cloudrest is the capital of the Kingdom of Whitestars and the seat and the ancestral home of the royal House Tidecrest.",
            [
                ("House Tidecrest", "驻地", "Cloudrest"),
                ("Cloudrest", "作为首府", "Kingdom of Whitestars"),
            ],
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
            [("星澜家族", "地域关联", "云锁堡")],
        ),
        (
            "云锁堡是星澜家族祖传的城堡和霜眠郡的中心，被认为是霜眠郡的首府。",
            [("星澜家族", "驻地", "云锁堡"), ("云锁堡", "被视为首府", "霜眠郡")],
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
    assert (row["left"], row["predicate"], row["right"]) == ("晨海家族", "地域关联", "碧湖郡")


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


@pytest.mark.parametrize(
    ("text", "facts"),
    [
        ("星纹家族（House Crestwind）是个霜杉郡的贵族家族。", [("星纹家族", "地域关联", "霜杉郡")]),
        ("晴岚·云枝是云枝家族族长。", [("云枝家族", "族长", "晴岚·云枝")]),
        ("晴岚·云枝是云枝家族成员。", [("晴岚·云枝", "隶属于", "云枝家族")]),
        (
            "晴岚·云枝爵士（Ser Vela Windberry）是云枝家族的一名骑士。",
            [("晴岚·云枝", "隶属于", "云枝家族")],
        ),
        (
            "晴岚·云枝（Vela Windberry），昵称“晨雀”，是云枝家族族长，雾柏城伯爵。",
            [("云枝家族", "族长", "晴岚·云枝")],
        ),
        (
            "晴岚·云枝（Vela Windberry）是雾柏城伯爵和云枝家族族长。",
            [("云枝家族", "族长", "晴岚·云枝")],
        ),
        (
            "晴岚·云枝是云枝家族的成员，雾柏城领主静川·云枝的第三个女儿。",
            [("晴岚·云枝", "隶属于", "云枝家族"), ("静川·云枝", "女儿", "晴岚·云枝")],
        ),
        (
            "晴岚·云枝是雾柏城公爵静川·云枝和艾悠·蓝杉夫人的次女。",
            [("静川·云枝", "女儿", "晴岚·云枝"), ("艾悠·蓝杉", "女儿", "晴岚·云枝")],
        ),
        ("晴岚·云枝是云枝家族家主静川·云枝的长女。", [("静川·云枝", "女儿", "晴岚·云枝")]),
        ("晴岚·云枝是静川·云枝爵士的第二个孩子。", [("静川·云枝", "子女", "晴岚·云枝")]),
        ("晴岚·云枝是静川·云枝的第三个女儿。", [("静川·云枝", "女儿", "晴岚·云枝")]),
        ("星纹家族的封地位于雾柏郡。", [("星纹家族", "封地所在", "雾柏郡")]),
        (
            "星纹家族的居城是蓝柏堡，其封地是雾柏郡。",
            [("星纹家族", "驻地", "蓝柏堡"), ("星纹家族", "封地", "雾柏郡")],
        ),
        ("星纹家族的家族城堡为蓝柏堡。", [("星纹家族", "驻地", "蓝柏堡")]),
        ("星纹家族是云枝家族的一个旁支。", [("云枝家族", "分支", "星纹家族")]),
        (
            "云牙堡的云枝家族是雾柏城的云枝家族的一个旁支。",
            [("雾柏城的云枝家族", "分支", "云牙堡的云枝家族")],
        ),
        ("北雾郡历来由雾柏城的云枝家族统治。", [("云枝家族", "统治", "北雾郡")]),
        ("晴岚·云枝加入了雪雁卫队。", [("晴岚·云枝", "加入", "雪雁卫队")]),
        ("晴岚·云枝担任雪雁卫队的总司令。", [("晴岚·云枝", "任职于", "雪雁卫队")]),
        ("晴岚·云枝被任命为雪雁卫队的指挥官。", [("晴岚·云枝", "任职于", "雪雁卫队")]),
        ("晴岚·云枝返回雾柏堡。", [("晴岚·云枝", "返回", "雾柏堡")]),
        ("晴岚·云枝抵达清水湾。", [("晴岚·云枝", "抵达", "清水湾")]),
        ("晴岚·云枝离开雾柏堡。", [("晴岚·云枝", "离开", "雾柏堡")]),
        (
            "Vela Windberry joined the Winter Finch Guard.",
            [("Vela Windberry", "加入", "Winter Finch Guard")],
        ),
        (
            "Vela Windberry returned to Cobalt Castle.",
            [("Vela Windberry", "返回", "Cobalt Castle")],
        ),
    ],
)
def test_intro_and_life_events_keep_names_and_direction(text, facts):
    from app.services.body_terms import extract_terms

    for terms in ([], extract_terms("编年", text)):
        rows = extract_relations("编年", text, terms)
        assert {(r["left"], r["predicate"], r["right"]) for r in rows} == set(facts)
        for r in rows:
            evidence = text[r["start"] : r["end"]]
            assert r["left"] in evidence and r["right"] in evidence


@pytest.mark.parametrize(
    "text",
    [
        "In an early draft of the story, Dawen Crosstide was the husband of Lily Lightwind.",
        "In an earlier version, Lily Lightwind married Dawen Crosstide.",
        "In an unpublished outline, Vela Windberry was the daughter of Lily Lightwind.",
        "Lily Lightwind was to marry Dawen Crosstide.",
        "最初的草稿中，晴岚·云枝嫁给了静川·星纹。",
        "根据早期设定，晴岚·云枝是星纹家族族长。",
        "晴岚·云枝（Vela Windberry）被认为是静川·云枝的儿子。",
        "在故事的另一版本中，晴岚·云枝是静川·云枝的女儿。",
        "House Crestwind is a vassal of House Windberry, if the wedding occurs.",
        "Vela is the head of House Windberry.",
        "Miri is a member of the Grayfin Guard.",
        "Yuna Windberry was the daughter of Prince Avel.",
        "According to an unverified story, Vela Windberry joined the Nightfin Guard.",
        "绯雨与云枝家族结盟。",
        "落潮城与云枝家族结盟。",
        "北雾郡与云枝家族结盟。",
        "雾松转而与云枝家族结盟。",
        "若晴岚·云枝加入雪雁卫队，大家都会开心。",
        "晴岚·云枝计划返回雾柏堡。",
        "晴岚·云枝即将加入雪雁卫队。",
        "晴岚·云枝想要加入雪雁卫队。",
        "晴岚·云枝拒绝担任雪雁卫队的总司令。",
        "晴岚·云枝和静川·云枝返回蓝柏堡。",
        "他们抵达雾柏堡。",
        "队伍返回雾柏堡。",
        "多名旅人离开雾柏堡。",
        "于是晴岚·云枝返回雾柏堡。",
        "星纹家族的封地位于雾柏郡以南。",
        "星纹家族的封地被云枝家族夺取。",
    ],
)
def test_mixed_version_uncertain_or_truncated_statements_do_not_form_edges(text):
    assert extract_relations("手记", text, []) == []


def test_follow_up_cannot_skip_an_intervening_clause():
    text = "晴岚·云枝是云枝家族的成员，天色渐暗，来自蓝羽家族。"
    (row,) = extract_relations("手记", text, [])
    assert (row["left"], row["predicate"], row["right"]) == ("晴岚·云枝", "隶属于", "云枝家族")


@pytest.mark.parametrize(
    ("subject", "other", "kind", "continuation"),
    [
        ("晴岚·云枝", "Vela Windberry", "person", "是云枝家族族长"),
        ("云枝家族", "House Windberry", "house", "是雾柏郡的主要家族之一"),
        ("雾柏堡", "Silverfern Keep", "place", "是云枝家族的家堡"),
        ("蓝雀剑", "Sapphire Finch Sword", "object", "是云枝家族的祖传宝剑"),
        ("白夜之战", "Battle of Pearl Moon", "event", "发生于雾柏郡"),
    ],
)
def test_bilingual_name_is_a_separate_source_backed_link(subject, other, kind, continuation):
    title = subject + " 〔手记〕"
    pair = f"{subject}（{other}）"
    body = "🏔️ 题记\n" + pair + continuation + "。\n" + pair + continuation + "。"
    rows = extract_relations(title, body, [])
    assert rows[0]["predicate"] != "文中对译"
    (row,) = [r for r in rows if r["predicate"] == "文中对译"]
    assert (row["left"], row["right"]) == (subject, other)
    assert row["left_kind"] == row["right_kind"] == kind
    assert body[row["start"] : row["end"]] == pair


@pytest.mark.parametrize(
    "text",
    [
        "晴岚·云枝（另译：晨雀）是云枝家族族长。",
        "晴岚·云枝（Vela）是云枝家族族长。",
        "晴岚·云枝（House Windberry）是云枝家族族长。",
        "晴岚·云枝（Vela Windberry 饰）在故事中出现。",
        "晴岚·云枝（Actor Name）由演员洛安出演。",
        "晴岚·云枝（See Also）是雾柏郡的一名骑士。",
        "晴岚·云枝（Chapter Three）是背景人物。",
        "晴岚·云枝（The Morning Star）是绰号。",
        "晴岚·云枝（Early Draft）是一段资料。",
        "晴岚·云枝（Vela Windberry）可能是静川·星纹的孩子。",
        "有人说：“晴岚·云枝（Vela Windberry）是某个故事里的人物。”",
        "星纹家族（House Brightmoon）是知名家族。",
    ],
)
def test_parenthetical_material_is_not_a_name_by_default(text):
    rows = extract_relations("晴岚·云枝", text, [])
    assert not any(r["predicate"] == "文中对译" for r in rows)


@pytest.mark.parametrize(
    "text",
    [
        "带着数百人离开落雨堡。",
        "命令云禾·蓝叶返回旧虹堡。",
        "晴岚·星纹命令云禾·蓝叶离开旧虹堡。",
        "雨后便返回落雨堡。",
        "当天晴岚·星纹返回落雨堡。",
        "一旦云禾·星纹安全抵达蓝柏堡。",
        "一行人抵达雾柏城。",
        "自行返回雾柏城。",
        "晴岚·星纹离开旧虹堡后前往了新虹堡。",
        "晴岚·星纹返回雾柏堡并进军落雨堡。",
        "青云离开溪水镇。",
        "安全返回灰雀堡。",
        "镜头返回雾柏郡。",
        "率主力返回雾柏郡。",
        "打扮成男人加入雪雁卫队。",
        "自愿加入雪雁卫队。",
        "随船抵达雾柏郡。",
        "让星纹离开雾柏郡。",
        "众人抵达雾柏堡。",
        "晴岚之所以加入雪雁卫队。",
        "乘船加入雪雁卫队。",
        "次子加入雪雁卫队。",
        "强迫晴岚加入雪雁卫队。",
        "Once Vela returned to Cobalt Castle, it was quiet.",
        "When Lady Vela arrived at Green Tower, it was dark.",
        "Later Lord Arin married Lily Windberry.",
        "After Lady Seila married Morgan Sunsea, they left.",
        "晴岚·云枝返回首府回到雾柏堡。",
        "春雨返回海岸。",
        "晨星号返回雾柏湾。",
        "森林战争时代星澜家族的族长是晴岚·星澜。",
        "北雾郡的贵族星澜家族的居城是春雨堡。",
    ],
)
def test_journey_or_title_requires_an_actual_subject(text):
    from app.services.body_terms import extract_terms

    for terms in ([], extract_terms("编年", text)):
        assert extract_relations("编年", text, terms) == []


def test_local_short_name_is_literal_in_its_own_article_only():
    text = "晴岚加入了雪雁卫队。晴岚返回雾柏城。"
    rows = extract_relations("晴岚·云枝 〔编年〕", text, [])
    assert [(r["left"], r["predicate"], r["right"]) for r in rows] == [
        ("晴岚", "加入", "雪雁卫队"),
        ("晴岚", "返回", "雾柏城"),
    ]
    assert extract_relations("任意条目", text, []) == []


def test_true_mononym_matches_the_article_while_given_name_alone_does_not():
    text = "Trevain is a member of the Sunwave Guard."
    assert extract_relations("Trevain Astercroft", text, []) == []
    (row,) = extract_relations("Trevain", text, [])
    assert (row["left"], row["right"]) == ("Trevain", "Sunwave Guard")


def test_qualifiers_of_family_roles_are_not_part_of_parents_names():
    text = "晴岚·云枝是母亲秋水·冠羽和前国王石风·云枝的次女。"
    rows = extract_relations("晴岚·云枝", text, [])
    assert {(r["left"], r["predicate"], r["right"]) for r in rows} == {
        ("秋水·冠羽", "女儿", "晴岚·云枝"),
        ("石风·云枝", "女儿", "晴岚·云枝"),
    }


@pytest.mark.parametrize(
    ("text", "target"),
    [
        ("晴岚·云枝选择加入雪雁卫队。", ("晴岚·云枝", "选择加入", "雪雁卫队")),
        ("晴岚·云枝率军抵达雾柏城。", ("晴岚·云枝", "抵达", "雾柏城")),
        ("晴岚·云枝安全返回雾柏城。", ("晴岚·云枝", "返回", "雾柏城")),
        ("晴岚·云枝平安抵达雾柏城。", ("晴岚·云枝", "抵达", "雾柏城")),
        ("晴岚·云枝回到雾柏城。", ("晴岚·云枝", "返回", "雾柏城")),
        ("静雁·青澜是云枝家族的一位女性成员。", ("静雁·青澜", "隶属于", "云枝家族")),
        ("晴岚·云枝是寒风郡的雾柏城伯爵和云枝家族族长。", ("云枝家族", "族长", "晴岚·云枝")),
        ("晴岚·云枝来自寒风郡的云枝家族。", ("晴岚·云枝", "出身于", "寒风郡的云枝家族")),
        ("晨羽·云枝是晴岚·云枝与秋叶·白露夫人的第四子。", ("晴岚·云枝", "儿子", "晨羽·云枝")),
    ],
)
def test_action_adverbs_and_ordinal_markers_are_not_part_of_the_name(text, target):
    rows = extract_relations("人物记录", text, [])
    assert target in [(r["left"], r["predicate"], r["right"]) for r in rows]
    assert all(
        "选择" not in r["left"] and "率军" not in r["left"] and "安全" not in r["left"]
        for r in rows
    )


@pytest.mark.parametrize(
    ("title", "text"),
    [
        ("人物", "甚至嫁给秋叶·白露。"),
        ("人物", "因为晴岚持有星月剑。"),
        ("人物", "对手是静川·云枝的儿子。"),
        ("人物", "蓝羽家族是来自渔民的家族。"),
        ("人物", "老港的领主青蓝家族是雾枝郡的贵族家族。"),
        ("晨星号", "晨星号返回云霜港。"),
        ("白隼", "白隼返回云霜港。"),
        ("静雁·青澜", "静雁·青澜想加入雪雁卫队。"),
        ("静雁·青澜", "静雁·青澜考虑加入雪雁卫队。"),
        ("静雁·青澜", "静雁·青澜试图安全返回雾柏城。"),
        ("静雁·青澜", "静雁·青澜尚未抵达雾柏城。"),
        ("静雁·青澜", "静雁·青澜正在返回雾柏城。"),
        ("静雁·青澜", "静雁·青澜似乎抵达了雾柏城。"),
        ("静雁·青澜", "静雁·青澜会返回雾柏城吗？"),
        ("静雁·青澜", "洛茵鼓励静雁·青澜加入雪雁卫队。"),
    ],
)
def test_do_not_assume_a_journey_or_mistake_a_nonperson_for_a_biography(title, text):
    assert extract_relations(title, text, []) == []


@pytest.mark.parametrize(
    ("text", "facts"),
    [
        (
            "晴岚·云枝由静川·星纹在云锁堡抚养长大。",
            [("静川·星纹", "抚养", "晴岚·云枝"), ("晴岚·云枝", "成长于", "云锁堡")],
        ),
        ("晴岚·云枝由静川·星纹抚养。", [("静川·星纹", "抚养", "晴岚·云枝")]),
        ("静川·星纹收养了晴岚·云枝。", [("静川·星纹", "收养", "晴岚·云枝")]),
        ("晴岚·云枝在蓝柏堡长大。", [("晴岚·云枝", "成长于", "蓝柏堡")]),
        ("Vela Windberry grew up in Cobalt Keep.", [("Vela Windberry", "成长于", "Cobalt Keep")]),
        (
            "Vela Windberry was raised by Lady Fera Stormleaf.",
            [("Fera Stormleaf", "抚养", "Vela Windberry")],
        ),
        ("这使得晴岚·云枝成为了第18任云杉军团总司令。", [("晴岚·云枝", "任职于", "云杉军团")]),
        ("晴岚·云枝当选为第三任云杉军团指挥官。", [("晴岚·云枝", "任职于", "云杉军团")]),
        ("晴岚·云枝曾任星澜家族族长。", [("晴岚·云枝", "曾任族长", "星澜家族")]),
        ("晴岚·云枝是星澜家族的前任族长。", [("晴岚·云枝", "曾任族长", "星澜家族")]),
        ("星澜家族的现任族长是晴岚·云枝。", [("星澜家族", "现任族长", "晴岚·云枝")]),
        ("晴岚·云枝是星澜家族现任族长。", [("星澜家族", "现任族长", "晴岚·云枝")]),
        (
            "Vela Windberry was the head of House Crestshade.",
            [("Vela Windberry", "曾任族长", "House Crestshade")],
        ),
        (
            "House Crestshade's head was Vela Windberry.",
            [("Vela Windberry", "曾任族长", "House Crestshade")],
        ),
        (
            "Vela Windberry is the former head of House Crestshade.",
            [("Vela Windberry", "曾任族长", "House Crestshade")],
        ),
        (
            "Vela Windberry is the current head of House Crestshade.",
            [("House Crestshade", "现任族长", "Vela Windberry")],
        ),
        ("星泽郡数百年来一直由云锁堡的星澜家族统治。", [("星澜家族", "统治", "星泽郡")]),
    ],
)
def test_raising_office_and_tense_are_explicit_distinct_statements(text, facts):
    from app.services.body_terms import extract_terms

    for terms in ([], extract_terms("纪事", text)):
        rows = extract_relations("纪事", text, terms)
        assert {(r["left"], r["predicate"], r["right"]) for r in rows} == set(facts)
        assert all(
            r["left"] in text[r["start"] : r["end"]] and r["right"] in text[r["start"] : r["end"]]
            for r in rows
        )


@pytest.mark.parametrize(
    "title",
    [
        "早期草稿：雨羽世家",
        "假说：雨羽世家",
        "【推测】雨羽",
        "雨羽（计划稿）",
        "雨羽之家 〔传闻与推测 · 研究〕",
        "A Family Chronicle (Early Draft)",
        "[Theory] The Journey",
        "Draft: The River",
    ],
)
def test_explicit_speculation_in_document_heading_disables_assertions(title):
    assert extract_relations(title, "晴岚·云枝是春晖·云枝的长女。", []) == []


@pytest.mark.parametrize(
    "title",
    [
        "他谈怎样保存草稿",
        "雨羽 〔未刊〕",
        "草稿箱的使用方法",
        "The Draft Horse",
        "On Writing a Draft",
        "假说研究史",
    ],
)
def test_neutral_mentions_of_work_in_progress_do_not_disable_assertions(title):
    (row,) = extract_relations(title, "晴岚·云枝是春晖·云枝的长女。", [])
    assert row["predicate"] == "女儿"


@pytest.mark.parametrize(
    "text",
    [
        "据说晴岚·云枝由静川·星纹在云锁堡抚养长大。",
        "晴岚·云枝可能成为第十八任云杉军团总司令。",
        "晴岚·云枝想成为云杉军团总司令。",
        "晴岚·云枝本应出任云杉军团指挥官。",
        "晴岚·云枝是候选族长。",
        "晴岚·云枝冒充星澜家族的现任族长。",
        "晴岚·云枝是星澜家族前任族长的儿子。",
        "晴岚·云枝在漫长的流亡生活中长大。",
        "晴岚·云枝由多人在云锁堡抚养长大。",
        "在某个版本里，晴岚·云枝加入了星澜家族。",
        "Vela Windberry might be the next head of House Crestshade.",
    ],
)
def test_no_conjectural_roles_or_unidentified_carers(text):
    assert extract_relations("编年", text, []) == []


@pytest.mark.parametrize(
    ("text", "source", "branch"),
    [
        ("晴岚堡的藜光家族是晨风城的藜光家族的皇室分支。", "晨风城的藜光家族", "晴岚堡的藜光家族"),
        ("暮港的藜光家族是晨风城的藜光家族的一个分支。", "晨风城的藜光家族", "暮港的藜光家族"),
        (
            "暮港的藜光家族是雾雨郡的贵族家族，他们是晨风城的藜光家族的一个旁支。",
            "晨风城的藜光家族",
            "暮港的藜光家族",
        ),
        (
            "幕城的藜光家族是雾雨郡的贵族家族，也是晨风城的藜光家族的一个分支。",
            "晨风城的藜光家族",
            "幕城的藜光家族",
        ),
        ("清辉城的藜光家族是藜光家族在清辉城的一支次要分支。", "藜光家族", "清辉城的藜光家族"),
    ],
)
def test_branch_geography_is_part_of_the_full_house_name(text, source, branch):
    rows = extract_relations(branch + " 〔地方志〕", text, [])
    (row,) = [r for r in rows if r["predicate"] == "分支"]
    assert (row["left"], row["right"]) == (source, branch)
    assert row["left_kind"] == row["right_kind"] == "house"
    assert source in text[row["start"] : row["end"]]
    assert branch in text[row["start"] : row["end"]]
    assert all(r["left"] != "藜光家族" for r in rows if r["predicate"] in ("来自", "地域关联"))


def test_a_familiar_surname_cannot_merge_two_branches_or_imply_subordination():
    for seat in ("朝阳城", "夜辉城"):
        subject = seat + "的藜光家族"
        text = f"{subject}是雾雨郡的一个贵族家族。"
        rows = extract_relations(subject, text, [])
        assert {(r["left"], r["predicate"], r["right"]) for r in rows} == {
            (subject, "地域关联", "雾雨郡")
        }
        assert all(r["left_kind"] == "house" for r in rows)


def test_the_only_claim_for_a_disputed_lineage_is_the_printed_name_pair():
    text = "明竹·苍舷（Mirel Skyboat）被认为是秋霜·松枝的私生女。"
    (row,) = extract_relations("明竹·苍舷", text, [])
    assert (row["left"], row["predicate"], row["right"]) == (
        "明竹·苍舷",
        "文中对译",
        "Mirel Skyboat",
    )
    assert text[row["start"] : row["end"]] == "明竹·苍舷（Mirel Skyboat）"


def test_unmarked_object_names_need_an_explicit_object_predicate():
    text = "夜痕（Moonglint）是归海家族的祖传宝剑。"
    rows = extract_relations("夜痕", text, [])
    assert [(r["left"], r["predicate"], r["right"]) for r in rows] == [
        ("归海家族", "祖传器物", "夜痕"),
        ("夜痕", "文中对译", "Moonglint"),
    ]
    assert rows[1]["left_kind"] == rows[1]["right_kind"] == "object"
    assert not extract_relations("夜痕", "夜痕（Moonglint）是个漂亮的名字。", [])


def test_descriptive_comparative_is_never_part_of_a_house_region():
    text = "云枝家族是苍海郡较为年轻的家族之一。苍松堡的云枝家族是苍海郡较为年轻的贵族家族。"
    (row,) = extract_relations("编年", text, [])
    assert (row["left"], row["predicate"], row["right"]) == ("云枝家族", "地域关联", "苍松堡")


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        (
            "星澜家族是来自霜眠郡的一支贵族家族。",
            [("星澜家族", "来自", "霜眠郡")],
        ),
        (
            "云眠城（Mistrill Keep）是星澜家族祖传的城堡和领地的中心，被认为是霜眠郡的首府。",
            [("星澜家族", "驻地", "云眠城"), ("云眠城", "被视为首府", "霜眠郡")],
        ),
        (
            "Mistrill Keep is the ancestral castle and seat of power of House Tidecrest "
            "and is considered to be the capital of the east.",
            [("House Tidecrest", "驻地", "Mistrill Keep"), ("Mistrill Keep", "被视为首府", "east")],
        ),
        (
            "Mistwood Keep was the seat of House Ripplemist and is the regional capital of Rain Isle.",
            [
                ("House Ripplemist", "昔日驻地", "Mistwood Keep"),
                ("Mistwood Keep", "作为首府", "Rain Isle"),
            ],
        ),
        ("南星堡被认为是双月郡的首府。", [("南星堡", "被视为首府", "双月郡")]),
        ("南星堡曾是双月郡的首府。", [("南星堡", "曾为首府", "双月郡")]),
        (
            "Mistrill Keep is a castle in Brightmist Province.",
            [("Mistrill Keep", "位于", "Brightmist Province")],
        ),
        (
            "Vela Windberry,〔S02E01〕 born Laris Quillrain,〔S07E09〕 is the daughter of "
            "Aria Moonshell and Lord Ilan Quillrain, a sailor.",
            [
                ("Aria Moonshell", "女儿", "Vela Windberry"),
                ("Ilan Quillrain", "女儿", "Vela Windberry"),
            ],
        ),
        (
            "Vela Windberry was the firstborn daughter of Lord Ilan Windberry and his wife Lady Sila Cloudpine.",
            [
                ("Ilan Windberry", "女儿", "Vela Windberry"),
                ("Sila Cloudpine", "女儿", "Vela Windberry"),
            ],
        ),
        ("Vela Windberry returns to Mistwood Keep.", [("Vela Windberry", "返回", "Mistwood Keep")]),
        (
            "Larys Windberry arrives at Mistwood Keep with his family.",
            [("Larys Windberry", "抵达", "Mistwood Keep")],
        ),
        (
            "Ser Larys Windberry joins the Silverfin Watch.",
            [("Larys Windberry", "加入", "Silverfin Watch")],
        ),
        (
            "Vela Windberry was a sworn member of the Silverfin Watch.",
            [("Vela Windberry", "曾隶属于", "Silverfin Watch")],
        ),
        (
            "Vela Windberry is the commander of the Silverfin Watch.",
            [("Vela Windberry", "任职于", "Silverfin Watch")],
        ),
        (
            "Vela Windberry fights in the Battle of Mistwood.",
            [("Vela Windberry", "参与", "Battle of Mistwood")],
        ),
        (
            "The Battle of Mistwood was a major engagement during the War of Broken Bells.",
            [("Battle of Mistwood", "属于", "War of Broken Bells")],
        ),
        ("白松之战是苍羽叛乱中规模最大的一场战役。", [("白松之战", "属于", "苍羽叛乱")]),
        ("苍野郡的主要信仰是白鹭教。", [("苍野郡", "主要信仰", "白鹭教")]),
        (
            "The Faith of the Starsea is the dominant religion in Brightmist Province.",
            [("Brightmist Province", "主要信仰", "Faith of the Starsea")],
        ),
        (
            "House Tidecrest follows the Faith of the Starsea.",
            [("House Tidecrest", "信奉", "Faith of the Starsea")],
        ),
    ],
)
def test_explicit_encyclopedia_events_are_typed_and_traceable(sentence, expected):
    from app.services.body_terms import extract_terms

    text = "🍂\n" + sentence
    for terms in ([], extract_terms("", text)):
        rows = extract_relations("", text, terms)
        assert {(r["left"], r["predicate"], r["right"]) for r in rows} == set(expected)
        for row in rows:
            evidence = text[row["start"] : row["end"]]
            assert row["left"] in evidence and row["right"] in evidence
            assert len(evidence) <= 200 and "🍂" not in evidence


@pytest.mark.parametrize(
    "sentence",
    [
        "霜云堡据说是苍梧郡的首府。",
        "霜云堡被认为是苍梧郡的首府，但此说法有争议。",
        "霜云堡是星澜家族的驻地，海雾堡在旁边，被认为是苍梧郡的首府。",
        "苍梧郡的主要信仰可能是云雾教。",
        "House Tidecrest plans to follow the Faith of the Starsea.",
        "Mistrill Keep is near the capital of Brightmist Province.",
        "Mistrill Keep might be the seat of House Windberry.",
        "Vela Windberry is presented as the daughter of Ilan Quillrain.",
        "Vela Windberry, nicknamed April Sun, is the daughter of Ilan Quillrain.",
        "Vela Windberry tries to return to Mistwood Keep.",
        "Larys Windberry leaves Mistwood Keep to his heir.",
        "Larys Windberry joins the Silverfin Watch in a training exercise.",
        "Larys Windberry joins Ser Arin Windberry for dinner.",
        "If Vela Windberry returns to Mistwood Keep, the gates will open.",
        "After Vela Windberry returns to Mistwood Keep, she rests.",
        "Larys Windberry fights in the yard.",
        "The Battle of Mistwood was a legend from the War of Broken Bells.",
    ],
)
def test_titles_intentions_and_indirect_reports_are_not_evidence(sentence):
    from app.services.body_terms import extract_terms

    for terms in ([], extract_terms("", sentence)):
        rows = extract_relations("", sentence, terms)
        assert all(r["predicate"] == "驻地" for r in rows)
        assert len(rows) == int(sentence.startswith("霜云堡是星澜家族"))


@pytest.mark.parametrize(
    ("title", "text", "expected"),
    [
        (
            "星澜家族",
            "云眠城的星澜家族（House Tidecrest），是苍雪郡的主要家族，家徽为银松，封地广阔，家族族堡为云眠城。",
            ("星澜家族", "驻地", "云眠城"),
        ),
        (
            "House Tidecrest",
            "House Tidecrest〔S01E01〕 of Morning Isle is a noble house of the Eastern Marches. "
            "Their seat is Morning Isle, a castle on the coast.",
            ("House Tidecrest", "驻地", "Morning Isle"),
        ),
        (
            "House Tidecrest",
            "House Tidecrest of Seagrass Keep was a noble house. Their castle was Seagrass Keep.",
            ("House Tidecrest", "昔日驻地", "Seagrass Keep"),
        ),
        (
            "House Tidecrest",
            "House Tidecrest of Seagrass Keep is a noble house that holds fealty to House Rainthorn.",
            ("House Tidecrest", "效忠", "House Rainthorn"),
        ),
        (
            "Vela Windberry",
            "Vela Windberry is a captain. Vela joins the Silverfin Guard and is later elected commander.",
            ("Vela", "加入", "Silverfin Guard"),
        ),
        (
            "Vela Windberry",
            "Vela Windberry,〔S02E01〕 born Lyra Brightwind, is the daughter of Halan Brightwind. "
            "Vela arrives at Mistwood Keep and reunites with her family.",
            ("Vela", "抵达", "Mistwood Keep"),
        ),
        (
            "晴岚·云枝",
            "在即将成年之际，晴岚加入了雪雁卫队。",
            ("晴岚", "加入", "雪雁卫队"),
        ),
    ],
)
def test_only_explicit_local_references_use_the_article_subject(title, text, expected):
    from app.services.body_terms import extract_terms

    for terms in ([], extract_terms(title, text)):
        rows = extract_relations(title, text, terms)
        actual = {(r["left"], r["predicate"], r["right"]): r for r in rows}
        assert expected in actual
        row = actual[expected]
        evidence = text[row["start"] : row["end"]]
        assert row["left"] in evidence and row["right"] in evidence and len(evidence) <= 200
        if row["predicate"] in ("驻地", "昔日驻地"):
            assert evidence.count(row["right"]) == 2


@pytest.mark.parametrize(
    ("title", "text"),
    [
        ("House Tidecrest", "Their seat is Bluebell Keep."),
        (
            "House Tidecrest",
            "House Tidecrest of Bluebell Keep is a noble house.\nTheir seat is Bluebell Keep.",
        ),
        (
            "House Tidecrest",
            "House Tidecrest of Bluebell Keep is a noble house. Their seat is another place.",
        ),
        (
            "House Tidecrest",
            "House Tidecrest of Bluebell Keep is a noble house. Their seat is Bluebell Keep, supposedly.",
        ),
        (
            "House Tidecrest",
            "House Tidecrest of Bluebell Keep is a noble house. Their seat is Bluebell Keep?",
        ),
        (
            "House Tidecrest",
            "House Tidecrest of Bluebell Keep is a noble house. The king returns. Their seat is Bluebell Keep.",
        ),
        (
            "House Tidecrest",
            "House Tidecrest of Bluebell Keep is a noble house. “Their seat is Bluebell Keep.”",
        ),
        (
            "House Tidecrest",
            "House Tidecrest of Bluebell Keep is a noble house, unlike House Dew. Their seat is Bluebell Keep.",
        ),
        ("星澜家族", "云眠城的星澜家族是苍雪郡的主要家族，霜木家族迁居此地，其居城是云眠城。"),
        ("星澜家族", "云眠城的星澜家族是苍雪郡的主要家族，秋叶·霜木得到了封地，其居城是云眠城。"),
        ("Vela Windberry", "Vela joins the Silverfin Watch."),
        ("Vela Windberry", "Vela Windberry is a captain. Vela seems to join the Silverfin Watch."),
        (
            "Vela Windberry",
            "Vela Windberry is a captain. Vela Silvershade is a knight. Vela joins the Silverfin Watch.",
        ),
        ("Blue Spark", "The Blue Spark is a ship. The Blue Spark arrives in Greenleaf Port."),
        ("Mistrill", "Mistrill is a small boat. Mistrill returns to Morning Isle."),
        ("Ships", "Sira Windberry's Bluebell arrives at Mistwood Keep."),
        ("旅记", "船长·霜禾起初来自青云郡。"),
        ("晴岚·云枝", "晴岚即将加入雪雁卫队。"),
    ],
)
def test_topic_context_never_licenses_a_new_endpoint_or_a_change_of_subject(title, text):
    from app.services.body_terms import extract_terms

    for terms in ([], extract_terms(title, text)):
        rows = extract_relations(title, text, terms)
        assert all(r["predicate"] == "地域关联" for r in rows)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "At Solstice Hall, Captain Ilan Windberry gives Elva Starcrest a silver sword, "
            "Dawnpetal, in thanks for her help.",
            [("Ilan Windberry", "赠出", "Dawnpetal"), ("Elva Starcrest", "获赠", "Dawnpetal")],
        ),
        (
            "Ilan Windberry gave Elva Starcrest a dagger named Starpoint.",
            [("Ilan Windberry", "赠出", "Starpoint"), ("Elva Starcrest", "获赠", "Starpoint")],
        ),
        (
            "Ilan Windberry tries unsuccessfully to convince the new Commander of the Ivory Guard, "
            "Elva Starcrest, to accept his offer.",
            [("Elva Starcrest", "任职于", "Ivory Guard")],
        ),
        (
            "The former leader of the Dawn Watch, Ilan Windberry, left.",
            [("Ilan Windberry", "曾任职于", "Dawn Watch")],
        ),
        (
            "He also fathered Ilan Windberry with Elva Starcrest, whom he married later.",
            [("Elva Starcrest", "子女", "Ilan Windberry")],
        ),
        (
            "Miro Windberry fathered Ilan Windberry with Elva Starcrest.",
            [
                ("Elva Starcrest", "子女", "Ilan Windberry"),
                ("Ilan Windberry", "父亲", "Miro Windberry"),
            ],
        ),
        (
            "Ilan Windberry meets with Elva Starcrest.",
            [("Ilan Windberry", "会面", "Elva Starcrest")],
        ),
    ],
)
def test_actions_and_appositions_do_not_assert_a_motive_or_later_ownership(text, expected):
    from app.services.body_terms import extract_terms

    body = "# Trail\n\n" + text
    for terms in ([], extract_terms("", body)):
        rows = extract_relations("", body, terms)
        assert {(r["left"], r["predicate"], r["right"]) for r in rows} == set(expected)
        for row in rows:
            clause = body[row["start"] : row["end"]]
            assert row["left"] in clause and row["right"] in clause and len(clause) <= 200
            if row["predicate"] in ("获赠", "赠出"):
                assert row["right_kind"] == "object"


@pytest.mark.parametrize(
    "text",
    [
        "Ilan Windberry hopes to give Elva Starcrest a dagger named Starpoint.",
        "Ilan Windberry gives Elva Starcrest a drawing of a dagger named Starpoint.",
        "Ilan Windberry gives Elva Starcrest a dagger named Starpoint, or so the rumor went.",
        "He claimed he fathered Ilan Windberry with Elva Starcrest.",
        "He fathered Ilan Windberry with Elva Starcrest's help.",
        "He fathered Ilan Windberry with Elva.",
        "During the choosing of the new Commander of the Ivory Guard, Elva Starcrest, a healer, stood up.",
        "He hopes to become the new Commander of the Ivory Guard, Elva Starcrest, his sister, agrees.",
        "He claims to know the new Commander of the Ivory Guard, Elva Starcrest.",
        "The new Commander of the Ivory Guard, Elva, arrived.",
        "Ilan Windberry meets with Prince Arden.",
        "Ilan Windberry meets with Elva Starcrest's mother.",
        "Ilan Windberry reportedly meets with Elva Starcrest.",
        "There Ilan meets with Elva Starcrest.",
    ],
)
def test_motives_role_assignments_and_missing_participants_do_not_become_facts(text):
    assert not extract_relations("Notes", text, [])


def test_specific_seat_only_supersedes_the_same_generic_place_pair():
    text = (
        "House Skylark of Silver Keep is a noble house. Their seat is Silver Keep. "
        "Silver Keep was the seat of House Skylark.\n"
        "House Skylark comes from Silver Keep. House Skylark of Night Hill is a noble house."
    )
    rows = extract_relations("House Skylark", text, [])
    assert [(r["predicate"], r["right"]) for r in rows] == [
        ("驻地", "Silver Keep"),
        ("昔日驻地", "Silver Keep"),
        ("来自", "Silver Keep"),
        ("地域关联", "Night Hill"),
    ]


@pytest.mark.parametrize(
    ("text", "facts"),
    [
        (
            "The Marsh Wars〔S03E02〕 were a long series of conflicts that took place in "
            "the Cloud Marches some years prior to the Ember Rebellion.",
            [("Marsh Wars", "发生于", "Cloud Marches")],
        ),
        (
            "The Battle of Bluecrest was a battle fought near Grey Mill in Silver County "
            "during the Thorn Revolt.",
            [("Battle of Bluecrest", "发生于", "Silver County")],
        ),
        (
            "河松-苍谷起义（River Revolt），是一次发生在星帆郡的地方起义。",
            [("河松-苍谷起义", "发生于", "星帆郡")],
        ),
        ("柳枝之战（battle at Elmstone）发生在星帆郡。", [("柳枝之战", "发生于", "星帆郡")]),
        (
            "Mora attends a service in Silver County where most of the population holds to the Dawn Faith.",
            [("Silver County", "多数居民信奉", "Dawn Faith")],
        ),
        (
            "Two regions are different: Silver County (whose inhabitants still worship the River Gods) "
            "and Plum County (whose residents follow the Dawn Faith).",
            [
                ("Silver County", "居民信奉", "River Gods"),
                ("Plum County", "居民信奉", "Dawn Faith"),
            ],
        ),
        (
            "A new chapel serves the Dawn Faith, the dominant religion of the Silver Marches.",
            [("Silver Marches", "主要信仰", "Dawn Faith")],
        ),
        (
            "In particular, the worship of the River Gods, is still the dominant faith in Silver County.",
            [("Silver County", "主要信仰", "River Gods")],
        ),
        ("大部分星帆郡居民信奉银溪教。", [("星帆郡", "多数居民信奉", "银溪教")]),
        ("星帆郡的居民曾信奉银溪教。", [("星帆郡", "居民曾信奉", "银溪教")]),
        ("大多数星帆郡人仍信奉溪神。", [("星帆郡", "多数居民信奉", "溪神")]),
    ],
)
def test_event_location_and_resident_belief_scope(text, facts):
    from app.services.body_terms import extract_terms

    body = "🗺️\n" + text
    for terms in ([], extract_terms("", body)):
        rows = extract_relations("", body, terms)
        assert [(r["left"], r["predicate"], r["right"]) for r in rows] == facts
        for row in rows:
            assert (row["left_kind"], row["right_kind"]) == (
                ("event", "region") if row["predicate"] == "发生于" else ("region", "culture")
            )
            snippet = body[row["start"] : row["end"]]
            assert row["left"] in snippet and row["right"] in snippet and len(snippet) <= 200


@pytest.mark.parametrize(
    ("text", "item", "people"),
    [
        (
            "In gratitude for her help, Captain Mora Seedrake gives Glowmire to Taron Springjay.",
            "Glowmire",
            [("Mora Seedrake", "交付"), ("Taron Springjay", "收到")],
        ),
        (
            "Taron Springjay receives the silver longsword Glowmire from Captain Mora Seedrake.",
            "Glowmire",
            [("Taron Springjay", "收到"), ("Mora Seedrake", "交付")],
        ),
        (
            "Lady Mora Seedrake uses Glowmire to cut the rope.",
            "Glowmire",
            [("Mora Seedrake", "使用过")],
        ),
        ("栖雪·云枝伯爵用巨剑鸣泉将木门劈开。", "鸣泉", [("栖雪·云枝", "使用过")]),
        ("持长枪的旅人遇见手持银剑鸣泉的栖雪·云枝爵士。", "鸣泉", [("栖雪·云枝", "曾手持")]),
        ("铁匠将栖雪·云枝的巨剑鸣泉重铸。", "鸣泉", [("栖雪·云枝", "曾持有")]),
    ],
)
def test_named_equipment_is_not_automatically_current_ownership(text, item, people):
    rows = extract_relations("", text, terms_for(text, {item: "object"}))
    assert [(r["left"], r["predicate"], r["right"]) for r in rows] == [
        (person, role, item) for person, role in people
    ]
    for r in rows:
        assert (r["left_kind"], r["right_kind"]) == ("person", "object")
        snippet = text[r["start"] : r["end"]]
        assert item in snippet and r["left"] in snippet and len(snippet) <= 200


@pytest.mark.parametrize(
    "text",
    [
        "The Marsh Wars were a series of conflicts before the Battle of River Tower in Silver County.",
        "Some believe the Marsh Wars were a series of battles fought in Silver County.",
        "The Marsh Wars were a series of conflicts that might have taken place in Silver County.",
        "The Marsh Wars and the Ember Revolt were a series of conflicts fought in Silver County.",
        "The Marsh Wars were a series of battles fought near Silver County.",
        "The Marsh Wars were a series of battles fought in Silver County or Plum County.",
        "柳枝之战和晨曦之战是发生在星帆郡的战役。",
        "传闻河松-苍谷起义是一次发生在星帆郡的起义。",
        "河松起义是计划在星帆郡发动的起义。",
        "书中伪称，柳枝之战是一次发生在星帆郡的战役。",
        "人们相信，河松-苍谷起义是一次发生在星帆郡的起义。",
        "河松起义是一次发生在星帆郡附近的地方起义。",
        "柳枝之战是青松战争期间在星帆郡以北发生的战斗。",
        "The Dawn Faith was to become the dominant religion of Silver County.",
        "Mora lives in Silver County, but she alone worships the River Gods.",
        "They discuss Silver County where most of the population might worship the River Gods.",
        "There are communities in Silver County where most of the population no longer follows the Dawn Faith.",
        "Only some inhabitants of Silver County worship the River Gods.",
        "部分星帆郡居民信奉银溪教。",
        "少部分星帆郡居民信奉银溪教。",
        "过去星帆郡居民信奉银溪教。",
        "早期星帆郡居民信奉银溪教。",
        "远古星帆郡居民信奉银溪教。",
        "寒月林人信奉溪神。",
        "The Dawn Faith, the dominant religion of the Marshfolk.",
        "The Dawn Faith, the dominant religion of Silver County or Grove Province.",
        "The Dawn Faith, the dominant religion of Silver County until the fall of the First Empire.",
        "The Dawn Faith and the Moon Faith, the dominant religion of Silver County.",
        "Formerly, Silver County where most residents follow the Dawn Faith.",
        "星帆郡和明月郡的居民信奉银溪教。",
        "星帆郡的居民不再信奉银溪教。",
        "栖雪·云枝为了信奉银溪教而迁到星帆郡。",
        "Lady Mora Seedrake intends to give Glowmire to Taron Springjay.",
        "Mora Seedrake and Joran Brightcliff give Glowmire to Taron Springjay.",
        "Mora Seedrake gives Glowmire to Taron Springjay and Elle Frostmere.",
        "Mora Seedrake gives a drawing of Glowmire to Taron Springjay.",
        "Mora Seedrake lends Glowmire to Taron Springjay.",
        "Mora Seedrake reportedly gives Glowmire to Taron Springjay.",
        "Mora Seedrake uses Glowmire as her nickname.",
        "Mora Seedrake gives Willow Province to Taron Springjay.",
        "In a dream, Lady Mora Seedrake uses Glowmire to cut a rope.",
        "Mora Seedrake uses Glowmire to represent the sun.",
        "Mora Seedrake gives Glowmire to Taron Springjay, or so his friends believe.",
        "In his story, Mora Seedrake gives Glowmire to Taron Springjay.",
        "栖雪·云枝希望用巨剑鸣泉将木门劈开。",
        "众人传说栖雪·云枝曾用巨剑鸣泉将木门劈开。",
        "一行人遇见自称手持银剑鸣泉的栖雪·云枝爵士。",
        "图中画着手持银剑鸣泉的栖雪·云枝爵士。",
        "画中，手持银剑鸣泉的栖雪·云枝爵士。",
        "舞台上，手持银剑鸣泉的栖雪·云枝爵士。",
        "铁匠拟将栖雪·云枝的巨剑鸣泉重铸。",
        "铁匠会将栖雪·云枝的巨剑鸣泉重铸。",
        "栖雪·云枝欲用巨剑鸣泉将木门劈开。",
        "栖雪·云枝会用巨剑鸣泉将木门劈开。",
        "Lady Mora Seedrake gave Glowmire to Elva Snowvale, Lira Silverthorn, and Thora Vallesea.",
        "绰号为银剑鸣泉的栖雪·云枝爵士到场。",
        "铁匠计划将栖雪·云枝的巨剑鸣泉重铸。",
        "栖雪·云枝公爵用这柄剑将木门劈开。",
    ],
)
def test_event_religion_and_item_statements_require_unambiguous_actors_and_scope(text):
    from app.services.body_terms import extract_terms

    labels = {item: "object" for item in ("鸣泉", "Glowmire") if item in text}
    for terms in (terms_for(text, labels), extract_terms("", text)):
        assert extract_relations("", text, terms) == []


def test_religions_attached_to_separate_regions_do_not_cross_over_in_a_long_sentence():
    title = "Chronicles"
    text = "An entry on traditional religious practice " * 5 + (
        "lists two regions: Silver County (whose inhabitants worship the River Gods) "
        "and Plum County (whose residents follow the Dawn Faith)."
    )
    rows = extract_relations(title, text, [])
    assert [(r["left"], r["right"]) for r in rows] == [
        ("Silver County", "River Gods"),
        ("Plum County", "Dawn Faith"),
    ]
    for row in rows:
        evidence = text[row["start"] : row["end"]]
        assert row["left"] in evidence and row["right"] in evidence and len(evidence) <= 200


def test_handover_does_not_guess_that_an_untyped_word_is_an_object():
    assert not extract_relations("", "Mora Seedrake gives Glowmire to Taron Springjay.", [])


def test_locative_preposition_still_supports_an_unmarked_region():
    text = "The Dawn Faith is the predominant religion in the Ferrowick."
    (row,) = extract_relations("", text, [])
    assert (row["left"], row["right"], row["predicate"]) == ("Ferrowick", "Dawn Faith", "主要信仰")
