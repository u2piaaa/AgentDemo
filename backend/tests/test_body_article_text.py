"""Reading clues are excerpts, not ownership assertions."""

import pytest

from app.services.body_article_text import find_topics


def excerpts(body):
    results = find_topics(body)
    assert len(results) == len({item[0] for item in results}) <= 7
    assert all(0 <= start < end <= len(body) and end - start <= 480 for _, start, end in results)
    return {topic: body[start:end] for topic, start, end in results}


@pytest.mark.parametrize(
    ("topic", "first", "second", "third"),
    [
        ("家徽", "旧时的家徽是黑底白羽。", "族徽仍存疑。", "Their blazon is blue."),
        ("族语", "有人否认其族语是“渡海”。", "族語是「乘風」。", "House Pine's words are “Rise!”"),
        ("领地", "南岸曾是封地。", "領地一度變更。", "One of the family's fiefs."),
        ("人物", "继承人并未联姻。", "他曾是家族成員。", "The two brothers sailed."),
        ("史事", "此地发生过战争。", "中世紀的戰役。", "Their origins remain unknown."),
        ("文化", "当地保留祭典。", "這是當地的習俗。", "A spring festival is held."),
        ("器物", "传家宝是一把长剑。", "他尋找那把劍。", "The lost sword was a relic."),
    ],
)
def test_mixed_scripts_dubious_and_past_readings_remain_verbatim(topic, first, second, third):
    for text in (first, second, third):
        body = "🐦 风起。\r\n  " + text + "  \n"
        assert excerpts(body)[topic] == text


@pytest.mark.parametrize(
    "line",
    [
        "普通人等着渡船。",
        "他看错了门牌。",
        "春日集市到了。",
        "Rest in the farmhouse. Just words.",
        "A few words about kindness.",
        "Notes about courtship, warehouse, onward and battlefields.",
        "据说〔家徽、战争、武器、座右铭及领地〕如此。",
        "武器被列为机密。",
        "\x00密钥是这把匕首",
        "匕首留在这里" + "了" * 500,
        "他们的武器是剑吗？",
        "~~~\n早期用的家徽是银色羽毛。\n~~~",
        "# 先祖的家徽\n> 曾经的族语。",
        "\x60\x60\x60text\nThey met in a castle.\n\x60\x60\x60",
    ],
)
def test_skip_bare_headers_masked_overlong_non_cues_and_asides(line):
    assert not excerpts(line)


def test_prefer_quoted_and_descriptive_to_generic_mentions_and_preserve_order():
    crest = "家族的纹章是蓝底白羽。"
    motto = 'Its house words are "Turn back."'
    text = (
        "其族语又一次被提及。\r\n当地保留古老的节庆习俗。旧家徽早已遗失。"
        + crest
        + "另一种家徽是金色长笛。"
        + motto
        + " They ride home."
    )
    result = excerpts(text)
    assert list(result) == ["家徽", "族语", "文化"]
    assert result["家徽"] == crest
    assert result["族语"] == motto


def test_single_sentence_may_address_multiple_topics():
    both = "🌏 战争后，家主失去了领地和传家宝。"
    assert excerpts(both) == {key: both for key in ("领地", "人物", "史事", "器物")}


def test_an_unconfirmed_claim_keeps_the_qualifier_in_the_reading():
    sentence = "据传，曾有一面红色的旗帜。"
    assert excerpts("〔注3〕" + sentence) == {"家徽": sentence}


def test_parallel_quoted_honours_do_not_swallow_the_next_reading():
    text = (
        "They styled themselves 'Keepers of the Isles' and 'Stewards of the Gate', "
        'and had many duties. Their sigil is a white gull, and their words are "To Sea".'
    )
    line = text.split(". ")[1]
    assert excerpts(text) == {"家徽": line, "族语": line}


def test_an_illustrated_device_can_be_called_a_symbol_without_matching_a_milestone():
    line = "他们的标志是蓝底上的银色海鸥。"
    assert excerpts(line) == {"家徽": line}
    assert not excerpts("这标志着一个崭新的开端。")


def test_choose_a_ceremonial_inheritance_over_incidental_metaphor():
    note = "This is a sword on a shield. The heirs carry a bronze dagger as an heirloom."
    assert excerpts(note)["器物"] == "The heirs carry a bronze dagger as an heirloom."


@pytest.mark.parametrize(
    "text",
    [
        "云港盾牌列岛以北的渔船出海了。",
        "小舟在长弓镇靠岸。",
        "青石骑士率领长矛兵穿过盐沼。",
        "有人以恐惧为武器劝退来客。",
        "Lorn was a sworn sword to the king.",
        "A sworn shield joined them.",
        "They stopped at Longbow Hall.",
        "The court chose Ser Erra of the Blue Shield.",
        "He will lend his swords to the cause.",
        "All the captives were put to the sword.",
        "The guard led the western spears into battle.",
        "Their house words are “Draw the Sword.”",
        "家族箴言是“剑在，人在”。",
        "The motto is 'Our Blades Prevail.'",
    ],
)
def test_offices_metaphors_place_names_and_mottos_are_not_equipment(text):
    assert "器物" not in excerpts(text)


@pytest.mark.parametrize(
    "text",
    [
        "长弓镇出土一把铜匕首。",
        "长矛兵装备青铜剑。",
        "弓手在长弓镇买了一把长弓。",
        "骑士获赠一面铜盾。",
        "盾牌列岛的战斧是祖传宝物。",
        "The sworn sword wielded a chipped blade.",
        "A sworn shield carried the shield to the court.",
        "They stopped at Longbow Hall to inspect the daggers.",
        "He led the march, carrying an ancestral sword.",
        "She lent her swords to the smith for repairs.",
        "He repaired the hilt of the sword.",
        "Gulls were etched on the rim of the bronze shield.",
        "The handle of the Silver Sword, too, was restored.",
        "She commissioned a sword for a sworn shield.",
        "Their motto was “Never Yield” and the knight returned his sword.",
        "家族箴言是“海上先锋”，骑士手持一把宝剑。",
        "The family heirloom is called “Silver Blade”.",
    ],
)
def test_local_exclusions_keep_other_object_cues_in_the_same_excerpt(text):
    assert excerpts(text)["器物"] == text


@pytest.mark.parametrize(
    ("topic", "line"),
    [
        ("人物", "他们在此担任贵族长达两百年。"),
        ("人物", "目前已经确定的家族成员有："),
        ("人物", "Known members of this family:"),
        ("人物", "The following members are known:"),
        ("史事", "家训是“生于战争”。"),
        ("史事", 'Their house words are "Battle Comes First."'),
        ("史事", 'Their motto is unknown, but a later chronicle says "To Battle".'),
        ("领地", "人数上的统治优势让他们赢得了议席。"),
        ("领地", "She occupied a seat on the governing council."),
        ("领地", "He was promised an advisory seat in the assembly."),
        ("领地", "A new seat at the table pleased her."),
    ],
)
def test_topic_in_titles_and_legislative_seats_is_not_standalone_evidence(topic, line):
    assert topic not in excerpts(line)


@pytest.mark.parametrize(
    ("topic", "line"),
    [
        ("人物", "晨风的族长达成了一项协定。"),
        ("人物", "他们有两名成员曾担任骑士。"),
        ("人物", "已知成员尚未出场。"),
        ("人物", "Known members include the elder daughter."),
        ("领地", "他们统治的区域是青田郡。"),
        ("领地", "An elder with a seat in the council also controlled three fiefs."),
        ("领地", "The castle was their seat until it burned down."),
        ("领地", "The seat of the council stood on a hill."),
        ("史事", 'During the war they chose the motto "Sail On".'),
        ("史事", "家族箴言是“破晓”，战争期间曾改动。"),
        ("史事", 'The revolt was called the "Battle of the Isles".'),
        ("文化", "织灯节是当地习俗。"),
    ],
)
def test_real_cues_survive_the_ambiguity_filter(topic, line):
    assert excerpts(line)[topic] == line


@pytest.mark.parametrize(
    ("topic", "weak", "strong"),
    [
        ("人物", "家族以联姻结盟。", "次女被指定为继承人。"),
        ("史事", "He died during the battle.", "The siege ended with the gates opening."),
        ("史事", "战役中阵亡。", "守军在破晓之战中投降。"),
        ("领地", "他们途经领地。", "三城堡是家族的居城。"),
        ("器物", "家徽上有一把交叉的剑。", "长剑是一件代代相传的旧物。"),
        ("文化", "He was handed over to the Faith.", "They held a ritual with the autumn harvest."),
    ],
)
def test_prefer_a_substantive_reading_to_an_incidental_reference(topic, weak, strong):
    assert excerpts(weak + "\n" + strong)[topic] == strong


@pytest.mark.parametrize(
    ("topic", "text"),
    [
        ("领地", "The lord lost his council seat after the vote."),
        ("领地", "A parliamentary seat was vacant."),
        ("器物", "巡视队抵达长弓角，随后沿海岸前进。"),
        ("器物", "他们在宝剑角的高地上扎营。"),
        ("器物", "The army captured the Spears and held both islands."),
        ("器物", "Her allies arrived with a hundred spears and ten archers."),
        ("器物", "Two hundred swords, four horsemen and an armed guard arrived."),
    ],
)
def test_compound_seats_military_counts_and_named_headlands(topic, text):
    assert topic not in excerpts(text)


@pytest.mark.parametrize(
    "line",
    [
        "She counted a hundred spears and ten axes.",
        "The archers recovered a dozen spears and mended them.",
        "He broke the spears and collected their tips.",
        "木柄战锤角度改变，断裂处曾经修复过。",
    ],
)
def test_counts_of_physical_equipment_remain_readable(line):
    assert excerpts(line)["器物"] == line
