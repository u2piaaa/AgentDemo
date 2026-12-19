"""Body concordance tests. All names and sources here are synthetic."""

import pytest

from app.services.body_terms import classify_label, extract_terms


def terms(text, title=""):
    rows = extract_terms(title, text)
    assert len(rows) <= 36
    assert len({row["label"].casefold() for row in rows}) == len(rows)
    for row in rows:
        assert 0 <= row["start"] < row["end"] <= len(text)
        assert text[row["start"] : row["end"]] == row["label"]
        assert row["count"] > 0
    return {row["label"]: row for row in rows}


@pytest.mark.parametrize(
    ("label", "kind"),
    [
        ("葵娅·岚澄", "person"),
        ("Nivra Aerel", "person"),
        ("银翎·蓝帆家族", "house"),
        ("House of Velanth", "house"),
        ("苍砂关", "place"),
        ("Castle Mourveil", "place"),
        ("北方", "region"),
        ("灰橡郡", "region"),
        ("Velanth Marches", "region"),
        ("The Northern Marches", "region"),
        ("Copper Kingdoms", "region"),
        ("Sable Cities", "region"),
        ("Shield Isles", "region"),
        ("Mariner's Landing", "place"),
        ("Moth's End", "place"),
        ("Dagger Lake", "place"),
        ("Juniper Rock", "place"),
        ("Marble Throne", "object"),
        ("Silent Wedding", "event"),
        ("Moonless Age", "event"),
        ("Sun Gods", "culture"),
        ("Golden Seekers", "group"),
        ("落葉島", "place"),
        ("冠鳶郡", "region"),
        ("暮霞灣之戰", "event"),
        ("銀霧儀式", "culture"),
        ("藍楓衛隊", "group"),
        ("曙影劍", "object"),
        ("雪盐港之战", "event"),
        ("Siege of Brinlor", "event"),
        ("七灯祭", "culture"),
        ("Festival of Embers", "culture"),
        ("鹤尾剑", "object"),
        ("Crown of Dew", "object"),
        ("金栎骑士团", "group"),
        ("Order of Pale Lilies", "group"),
        ("晨雾", "topic"),
        ("炬", "topic"),
        ("", "topic"),
    ],
)
def test_label_shape(label, kind):
    assert classify_label(label) == kind


def test_chinese_fiction_with_unsegmented_names_and_overlapping_endings():
    text = (
        "🎐 葵娅·岚澄出身于银翎·蓝帆家族，前往北方的苍砂关。"
        "雪盐港之战后，葵娅·岚澄率领金栎骑士团守卫苍砂关。"
        "当地人在七灯祭上献上鹤尾剑。"
    )
    rows = terms(text)
    for label in (
        "葵娅·岚澄",
        "银翎·蓝帆家族",
        "北方",
        "苍砂关",
        "雪盐港之战",
        "金栎骑士团",
        "七灯祭",
        "鹤尾剑",
    ):
        assert rows[label]["kind"] == classify_label(label)
    assert rows["葵娅·岚澄"]["count"] == rows["苍砂关"]["count"] == 2
    assert rows["苍砂关"]["start"] == text.index("苍砂关")
    assert {"葵娅", "岚澄", "骑士团", "家族"}.isdisjoint(rows)


def test_english_proper_names_and_connectors_keep_original_orthography():
    text = (
        "Lady Nivra Aerel of House of Velanth led the Order of Pale Lilies "
        "to Castle Mourveil in the Velanth Marches. During the Siege of Brinlor, "
        "Nivra Aerel's scouts found the Crown of Dew. "
        "At the Festival of Embers, Lady Ilenne D’Alvor met Nivra Aerel."
    )
    rows = terms(text)
    for label in (
        "Nivra Aerel",
        "House of Velanth",
        "Order of Pale Lilies",
        "Castle Mourveil",
        "Velanth Marches",
        "Siege of Brinlor",
        "Crown of Dew",
        "Festival of Embers",
        "Ilenne D’Alvor",
    ):
        assert rows[label]["kind"] == classify_label(label)
    assert rows["Nivra Aerel"]["count"] == 3
    assert {"House", "Lady", "During", "Pale", "Order"}.isdisjoint(rows)


def test_named_seats_and_quoted_artifacts_survive_connected_prose():
    text = (
        "枝影·雾弦来自雾弦家族。雾弦家族统治东境，世居映岚城。"
        "雾弦家族的祖传武器‘夕痕’是一柄长剑。威风的旗杆立起来比枝影·雾弦还高。"
        "骑士罗桐携带另一件传家宝。墨炬是一柄锋利的长剑。"
    )
    rows = terms(text)
    assert rows["雾弦家族"]["count"] == 3
    assert rows["枝影·雾弦"]["count"] == 2
    assert rows["罗桐"]["kind"] == "person"
    assert rows["映岚城"]["kind"] == "place"
    assert rows["墨炬"]["kind"] == rows["夕痕"]["kind"] == "object"
    assert all("立起来" not in label for label in rows)
    rows = terms(
        "House Alderquill of Ashenharbour ruled the Dapplelands. "
        "Seyra Alderquill was born in Ashenharbour. Lady Seyra settled near Erelia."
    )
    assert rows["House Alderquill"]["kind"] == "house"
    assert rows["Ashenharbour"]["kind"] == rows["Erelia"]["kind"] == "place"
    assert rows["Ashenharbour"]["count"] == 2
    assert rows["Dapplelands"]["kind"] == "region"
    assert rows["Seyra Alderquill"]["kind"] == rows["Seyra"]["kind"] == "person"


def test_same_rank_and_first_offset_prefer_the_full_term():
    # The first occurrence is also divisible before 会见. The two possible
    # cuts have identical count, score and first character index.
    rows = terms("寂昙教会见到青瑶·云音。寂昙教会。")
    assert list(rows) == ["寂昙教会", "青瑶·云音"]
    assert rows["寂昙教会"]["count"] == 2


def test_repeated_plain_words_and_title_have_to_appear_in_body():
    text = "雾纱来自远方。工匠把雾纱织成披肩，雾纱也用于祭礼。"
    rows = terms(text, "暮铃塔")
    assert rows["雾纱"]["count"] == 3
    assert "暮铃塔" not in rows
    rows = terms("Moonweaving shaped their trade. Moonweaving endured.", "Long March")
    assert rows["Moonweaving"]["count"] == 2
    assert "Long March" not in rows


def test_references_headers_codes_and_tags_do_not_become_evidence():
    noise = (
        "# 玄砂堡\nTitle: Maris Olwe\n来源：青沙公国\nTags: House Uvan, Castle Orit\n"
        "站点 · 银枫城\n## Biography › Season 8\n文件名：绒灯城.md\n"
        "[^1]: Nivra Aerel\n〔Nivra Aerel · Ch. 24〕 [S03E02] "
        "SlateHarbor.pdf #Oathmark QX-139 TK7721 \u0060House Auvra\u0060\n"
    )
    assert not terms(noise, "House Auvra")
    text = noise + "🍃 Nivra Aerel entered 玄砂堡。〔玄砂堡 · 卷五〕"
    rows = terms(text, "纹章家族")
    assert rows["Nivra Aerel"]["start"] == text.rindex("Nivra Aerel")
    assert rows["玄砂堡"]["start"] == text.index("玄砂堡", len(noise))
    assert rows["Nivra Aerel"]["count"] == rows["玄砂堡"]["count"] == 1


def test_licensing_and_common_nouns_never_become_character_or_culture_nodes():
    noise = (
        "资料来源：桂紫城\n文档标签 · 泉鸣家族\n相关条目：映烛堡\n"
        "贵族家族，家堡，国王之手，骑士大道，重要情节，细节，来自远方的使节。\n"
        "— 岩烛城中文维基贡献者 · CC BY-SA 4.0\n"
        "— Sundew Castle contributors · CC BY-SA 4.0\n"
        "See also: House of Erelia\n[12] Nivra Aerel (Chapter 2: Silver War)\n"
        "~~~\nFallen Crown\n~~~\n"
    )
    assert not terms(noise, "细节和重要情节")
    assert list(terms(noise + "拾灯节在岩烛城举行。")) == ["拾灯节", "岩烛城"]
    assert terms(noise + "拾灯节在岩烛城举行。")["岩烛城"]["count"] == 1


def test_editorial_notices_and_rank_titles_do_not_replace_an_actual_name():
    text = (
        "# 曦冠领\n附加资料。请区分原型和故事。\n"
        "对照段。请核对角色，不要将两版情节合并。\n"
        "镜湾城的琪琳·寺鸦爵士参加晨泉节，琪琳·寺鸦受到爵士们的欢迎。"
    )
    rows = terms(text, "编年 〔附加资料 · 其他〕")
    assert rows["琪琳·寺鸦"]["count"] == 2
    assert {"附加资料", "对照段", "爵士", "琪琳·寺鸦爵士"}.isdisjoint(rows)
    assert not terms("季节，词语和言语，三位使节。冠军进军。许多细节、矛盾和环节。")


def test_english_work_credits_are_not_families_or_geography():
    text = (
        "In House of the Opal, she portrayed Lady Marelle Shin. "
        "In Game of Vines, he was a stunt performer. "
        "In Amber & Salt, she played a scout. "
        "House of Ember and Quartz stood near Duskport."
    )
    rows = terms(text)
    assert {"House of the Opal", "Game", "Amber"}.isdisjoint(rows)
    assert rows["House of Ember and Quartz"]["kind"] == "house"
    assert rows["Marelle Shin"]["kind"] == "person"
    assert rows["Duskport"]["kind"] == "place"


def test_first_sentence_definitions_with_translated_gloss_recognize_objects():
    rows = terms("雀绫（Wrenfold）是晖露家族祖传的赤铜所铸的大剑。", "雀绫")
    assert rows["雀绫"]["kind"] == "object"
    assert rows["晖露家族"]["kind"] == "house"
    assert terms("烟月钢（Duskmelt），是一种混入晶石的钢铁。")["烟月钢"]["kind"] == "object"


def test_traditional_boundaries_keep_original_characters_and_positions():
    text = "🍁 藍楓衛隊來自落葉島。落葉島位於冠鳶郡。"
    rows = terms(text)
    assert rows["藍楓衛隊"]["kind"] == "group"
    assert rows["落葉島"]["kind"] == "place"
    assert rows["落葉島"]["count"] == 2
    assert rows["冠鳶郡"]["kind"] == "region"
    assert "落叶岛" not in rows


def test_personal_name_is_not_recounted_as_a_place_inside_full_names():
    text = "雪林·桐溪前往苍凛。雪林·桐溪率领金栎军。雪林的朋友在苍凛。"
    rows = terms(text)
    assert rows["雪林·桐溪"]["count"] == 2
    assert "雪林" not in rows
    assert rows["苍凛"]["kind"] == "place"
    assert rows["苍凛"]["count"] == 2


def test_filmography_context_does_not_hide_a_story_event_in_the_next_line():
    text = (
        "The actress had a guest role on House of the Moss.\n"
        "House of the Pearls fought in the Battle of Bells. "
        "This episode features the Battle of Briars."
    )
    rows = terms(text)
    assert "House of the Moss" not in rows
    assert rows["House of the Pearls"]["kind"] == "house"
    assert rows["Battle of Bells"]["kind"] == rows["Battle of Briars"]["kind"] == "event"


def test_honorific_followed_by_a_verb_does_not_create_a_second_name():
    rows = terms("黎瓦·埃榆爵士死后，骑士团推举了萨曼·苇寒。领主之一死后，黎瓦·埃榆爵士获封。")
    assert rows["黎瓦·埃榆"]["count"] == 2
    assert {"死后", "之一", "获封", "爵士"}.isdisjoint(rows)
    rows = terms(
        "House of Saffron and House of Silver signed the treaty. "
        "The producer worked on House of the Opal. In Yselle's view, the fort was safe."
    )
    assert rows["House of Saffron"]["kind"] == rows["House of Silver"]["kind"] == "house"
    assert {"House of the Opal", "Yselle"}.isdisjoint(rows)


def test_long_chinese_page_recounts_fused_mentions_and_ignores_footnotes():
    text = "## 莹柏家族\n" + "莹柏家族统治西部。" + ("铭文刻满莹柏家族族徽。〔莹柏家族〕\n" * 600)
    row = terms(text, "莹柏家族 〔附加资料〕")["莹柏家族"]
    assert row["count"] == 601
    assert row["start"] == text.index("莹柏家族", text.index("\n"))


def test_full_body_name_survives_long_page_quota_without_using_its_heading():
    places = (
        "。".join(
            ch + "焕堡"
            for ch in "风花暮朝枫蒿麦冬夏南晨月星炭衣鹿鹊猿双雪雨笛剑灯金蜜仓凛森银霜帆郁陌石水沙"
        )
        + "。"
    )
    title = "Feylun Rilior 〔纪事 · 英文〕"
    heading = "# " + title + "\n"
    assert "Feylun Rilior" not in terms(heading + places * 12, title)
    body = heading + places * 12 + "Feylun Rilior sailed away."
    found = terms(body, title)
    assert found["Feylun Rilior"]["start"] == body.rindex("Feylun Rilior")
    assert found["Feylun Rilior"]["count"] == 1


def test_document_limit_keeps_high_frequency_late_names():
    text = "。".join(
        ch + "璇堡"
        for ch in "风花暮朝枫蒿麦冬夏南晨月星炭衣鹿鹊猿双雪雨笛剑灯金蜜仓雨凛森银霜帆郁陌石水沙霖鹰云荷柳杏秋"
    )
    text += "。雨栎城。雨栎城。雨栎城。"
    result = terms(text)
    assert len(result) == 36
    assert list(result)[0] == "雨栎城"
    assert result == terms(text)


def test_empty_and_long_noisy_runs_are_bounded():
    assert extract_terms("雾壳城", "") == []
    assert not terms("A" * 8000 + "。" + "文" * 8000 + "。" + "123-" * 2000)
    assert not terms("ABCD。House。Blade。" * 10)
    assert all(len(t) <= 72 for t in terms(("Azalirriar" + "n" * 23 + " ") * 76))
    text = ("the wind " * 10_000) + "Lady Vaela Vellor entered 岚砂堡。"
    assert set(terms(text)) == {"Vaela Vellor", "岚砂堡"}
