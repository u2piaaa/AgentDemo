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


def test_boundaries_between_an_action_a_title_and_a_name():
    text = (
        "总司令葵娅·岚澄偷袭漱灯城，随后围攻漱灯城。"
        "当葵娅·岚澄大人收复漱灯城时，大家都在准备对付云巢家族。"
        "历史上云巢家族曾统治南境，南境之王蕾兰·枝曦代表云巢家族。"
        "雾陶家族与暮雾陶家族如同云巢家族，都曾定居于漱灯城。"
    )
    rows = terms(text)
    for label, count in (
        ("葵娅·岚澄", 2),
        ("漱灯城", 4),
        ("蕾兰·枝曦", 1),
        ("云巢家族", 4),
    ):
        assert rows[label]["count"] == count
        assert not any(label in other for other in rows if other != label)
    assert rows["雾陶家族"]["kind"] == rows["暮雾陶家族"]["kind"] == "house"


@pytest.mark.parametrize(
    "text",
    [
        "她将佩剑月檐赠予骑士。",
        "展示架上放着祖传巨剑月檐。",
        "她挥起宝剑月檐斩断绳索。",
        "侍从递上家传兵器月檐。",
        "那是一柄名叫月檐的黑铜长剑。",
        "骑士用月檐砍下树枝。",
        "家传族剑名为月檐。",
        "她佩戴着钢剑“月檐”。",
        "他取出月檐，拔出月檐刺杀敌军。",
    ],
)
def test_one_named_weapon_inside_an_ordinary_sentence(text):
    rows = terms(text)
    assert rows["月檐"]["kind"] == "object"
    assert not any("月檐" in word and word != "月檐" for word in rows)


def test_weapon_evidence_does_not_start_in_a_longer_place_or_battle():
    text = "月檐湾位于西部。月檐之战之后，工匠把宝剑月檐交给士兵。"
    rows = terms(text)
    assert rows["月檐"]["start"] == text.rindex("月檐")
    assert rows["月檐"]["count"] == 1
    assert rows["月檐湾"]["kind"] == "place"
    assert rows["月檐之战"]["kind"] == "event"
    assert "月檐" not in terms("他挥起武器，转向月檐湾。月檐之战结束。")


def test_roles_and_regional_definitions_need_local_evidence():
    rows = terms(
        "巡霜人（Frost Rovers）是一个守护寒原的军团。石隙（Stonespan）是大陆西部的半岛。"
        "火葵（Fire Orchid）是一种宗教信仰。泉语者加入巡雾人。"
        "有人从岚间地带回一件南风王座。"
    )
    assert rows["巡霜人"]["kind"] == rows["巡雾人"]["kind"] == "group"
    assert rows["石隙"]["kind"] == rows["岚间地"]["kind"] == "region"
    assert rows["火葵"]["kind"] == "culture"
    assert rows["南风王座"]["kind"] == "object"
    assert "巡霜人" not in terms("这里只剩一名巡霜人。")
    for label in (
        "一名骑士",
        "当地贵族家族",
        "南境贵族家族",
        "北方家族",
        "家教",
        "多种宗教",
        "守军",
    ):
        assert label not in terms(label + "。")


def test_english_definitions_and_named_objects_take_precedence_over_shape():
    rows = terms(
        "Glimmerreef [8] was an ancient bronze greatsword. "
        "The lady's sword named Hazelwind broke. "
        "Skylark Horn was a lakeside settlement. "
        "Gods Circle is a deep lake, home to the fleets. "
        "Faith Defenders was the military order of House Callivor. "
        "Sunlight is a title granted to a warrior."
    )
    assert rows["Glimmerreef"]["kind"] == rows["Hazelwind"]["kind"] == "object"
    assert rows["Skylark Horn"]["kind"] == rows["Gods Circle"]["kind"] == "place"
    assert rows["Faith Defenders"]["kind"] == "group"
    assert "Sunlight" not in rows
    assert "Glimmerreef" not in terms("Glimmerreef is the keeper of a bronze sword.")
    assert "Hazelwind" not in terms("Her sword was broken. Hazelwind walked away.")


def test_ordinary_equipment_does_not_name_a_person_action_or_modifier():
    text = (
        "她用匕首刺穿帷幕。宝剑非常锋利。她想把宝剑送给别人。武器师傅介绍武器装备。"
        "祖传兵器已经锈蚀，战士高举长剑大声宣布。匕首打滑，长剑形状奇特。"
    )
    assert not [r for r in terms(text).values() if r["kind"] == "object"]
    assert "Ravia" not in terms("Ravia was a castle guard.")
    assert "Merrow" not in terms("Merrow was a sword instructor.")


def test_accession_and_chronicles_keep_the_actual_subject():
    text = (
        "蕾兰·枝曦说，黎明时到达苍烛城。"
        "各方争夺辉月王座。她最终登上辉月王座，坐上辉月王座。"
        "105年星砂议会召开。雾陶家族取代云巢家族。"
    )
    rows = terms(text)
    assert rows["辉月王座"]["kind"] == "object"
    assert rows["辉月王座"]["count"] == 3
    assert rows["星砂议会"]["kind"] == "group"
    for label in ("蕾兰·枝曦", "苍烛城", "雾陶家族", "云巢家族", "辉月王座", "星砂议会"):
        assert label in rows
        assert not any(label in other for other in rows if other != label)
    assert list(terms("苍烛城争夺战在入冬前爆发。")) == ["苍烛城争夺战"]


def test_english_homonyms_and_publication_context_do_not_cross_sentences():
    text = (
        "The Temple Militia met the Faith Militants. Near the Gods Wheel they stopped. "
        "On the shores of the Gods Wheel, the fog rose. "
        "In The Borrowed Pike, the novelist describes a garden. "
        "A new edition of The Jade Dagger was published. "
        "They found the Bronze Sword at Finnabriar."
    )
    rows = terms(text)
    assert rows["Faith Militants"]["kind"] == "group"
    assert rows["Temple Militia"]["kind"] == "group"
    assert rows["Gods Wheel"]["kind"] == "place"
    assert "Jade Dagger" not in rows
    assert rows["Bronze Sword"]["kind"] == "object"
    assert rows["Finnabriar"]["kind"] == "place"


def test_group_affiliation_and_generic_discourse_keep_distinct_types():
    rows = terms(
        "骑士加入了巡铃人。织岚者的成员在场。"
        "军团一同变节，某种习俗被禁止。宗教信仰也不相同。"
        "她发现柳月钢，工匠用柳月钢铸造长剑。"
    )
    assert rows["巡铃人"]["kind"] == rows["织岚者"]["kind"] == "group"
    assert rows["柳月钢"]["kind"] == "object"
    assert not [r for r in rows.values() if r["kind"] == "culture"]
    assert "普通人" not in terms("曾有普通人从这里走过。")
    assert "钢" not in rows


def test_english_location_context_does_not_override_explicit_artifacts():
    rows = terms(
        "Near the Cedar Throne stood the Oak Staff. "
        "The novelist quotes from The Brass Sword, the second volume. "
        "Alyris stood on the shores of the Gods Ring."
    )
    assert rows["Cedar Throne"]["kind"] == rows["Oak Staff"]["kind"] == "object"
    assert rows["Gods Ring"]["kind"] == "place"
    assert "Brass Sword" not in rows


def test_word_boundaries_span_an_entire_verb_next_to_a_rare_name():
    text = (
        "指挥官朔苓·青萤作为使者收到密信。朔苓·青萤收留了一位吟游者。"
        "朔苓·青萤允许自由通行，朔苓·青萤终于当选。"
        "陪同朔苓·青萤去见夏采·露荷，夏采·露荷提到了北方。"
    )
    rows = terms(text)
    for label in ("朔苓·青萤", "夏采·露荷"):
        assert rows[label]["kind"] == "person"
        assert rows[label]["count"] == text.count(label)
        assert not any(label in word for word in rows if word != label)


@pytest.mark.parametrize("ending", ["作", "收", "提", "终", "成", "因", "眼"])
def test_a_name_ending_like_part_of_a_verb_is_not_shortened(ending):
    name = "莹鹿·竹" + ending
    rows = terms(name + "来自莹鹿家族。")
    assert rows[name]["kind"] == "person"
    assert "莹鹿·竹" not in rows


def test_named_sword_and_events_keep_separate_evidence():
    text = (
        "她用宝剑墨鸢亲自斩断绳索。友军发动叛乱，后人称作一次柳舟营叛乱。"
        "工会镇压了这次叛乱。第三次柳舟营叛乱之后，各地开始反思。"
        "时值第十二次云鸥战争，河畔已皈依清泉信仰。"
    )
    rows = terms(text)
    assert rows["墨鸢"]["kind"] == "object"
    assert rows["清泉信仰"]["kind"] == "culture"
    for event in ("柳舟营叛乱", "第三次柳舟营叛乱", "第十二次云鸥战争"):
        assert rows[event]["kind"] == "event"
    assert {"墨鸢亲自", "发动叛乱", "一次柳舟营叛乱", "这次叛乱", "已皈依清泉信仰"}.isdisjoint(rows)


def test_travel_cues_do_not_form_larger_places():
    text = (
        "绮罗·清雀护送回星榆城。车队送往星榆城，众人随后去星榆城。"
        "桅灯湾的船驶往檀枝岛。战后云陶家族入主星榆城。"
        "日落时船队逃离檀枝岛。"
    )
    rows = terms(text)
    for label in ("星榆城", "桅灯湾", "檀枝岛"):
        assert rows[label]["kind"] == "place"
        assert not any(label in word for word in rows if word != label)
    assert rows["星榆城"]["count"] == 4
    assert rows["绮罗·清雀"]["kind"] == "person"
    assert rows["云陶家族"]["kind"] == "house"


def test_english_discourse_roles_and_possessives_stay_outside_names():
    text = (
        "Although Steward Veila Dusk arrived, the gate was closed. "
        "If Veila Dusk's Meadow Guard retreats, so will House Sunsilk's Amber Guards. "
        "Outside Thornhaven, Lords Tarin Mew and Alyth Fen fought. "
        "A ship entered Mariner's Landing and sailed north of Thornhaven."
    )
    rows = terms(text)
    for label in ("Veila Dusk", "Tarin Mew", "Alyth Fen"):
        assert rows[label]["kind"] == "person"
        assert not any(label in word for word in rows if word != label)
    assert rows["Veila Dusk"]["count"] == 2
    assert rows["House Sunsilk"]["kind"] == "house"
    assert rows["Amber Guards"]["kind"] == rows["Meadow Guard"]["kind"] == "group"
    assert rows["Mariner's Landing"]["kind"] == rows["Thornhaven"]["kind"] == "place"
    assert "north" not in rows


def test_history_ordinals_materials_and_regional_context():
    rows = terms(
        "The Second Battle of Copper Ford followed the First Siege of Swanrock. "
        "The Battles of Dawn were a prelude to the War of Lanterns. "
        "Onyxford was the capital of the north. They reserved Avrel steel and Isely Bronze."
    )
    for label in (
        "Second Battle of Copper Ford",
        "First Siege of Swanrock",
        "Battles of Dawn",
        "War of Lanterns",
    ):
        assert rows[label]["kind"] == classify_label(label) == "event"
    assert rows["north"]["kind"] == "region"
    assert rows["Avrel steel"]["kind"] == rows["Isely Bronze"]["kind"] == "object"


def test_motion_particles_require_a_destination_and_a_subject():
    text = (
        "同葵·明涧去绛灯塔。因黎·云影回绛灯塔。"
        "回声琉璃岛位于南方。入云赤砂峰，名霞玉泉城和北上城是旧地名。"
    )
    rows = terms(text)
    for label in ("同葵·明涧", "因黎·云影"):
        assert rows[label]["kind"] == "person"
    for label in ("绛灯塔", "回声琉璃岛", "入云赤砂峰", "名霞玉泉城", "北上城"):
        assert rows[label]["kind"] == "place"
    assert rows["绛灯塔"]["count"] == 2
    assert all("·" not in label or row["kind"] == "person" for label, row in rows.items())


def test_short_object_requires_both_an_instrument_and_cutting_context():
    text = "她用苔铃亲自斩断缆绳。"
    rows = terms(text)
    assert rows["苔铃"]["kind"] == "object"
    assert "苔铃亲自" not in rows
    assert not terms("她用苔铃亲自拜访。")


def test_named_events_and_titles_are_preserved_when_the_body_defines_them():
    name = "围攻斑羽港"
    rows = terms(name + "（Siege of Dapple Harbour）是一次海上战斗。", name)
    assert rows[name]["kind"] == "event"
    assert name not in terms("军队围攻别的港口。", name)
    assert name not in terms("军队围攻斑羽港，封锁航线。", name)
    assert terms("灰银觊觎者出现在湖畔。", "灰银觊觎者")["灰银觊觎者"]["start"] == 0


def test_english_titles_and_nested_possessives_survive_when_used_as_names():
    for label in (
        "Sapphire Steward",
        "Lords of Mists",
        "Lords Ascendant",
        "Starlit Lords",
        "Old Weaver's Son",
    ):
        assert label in terms(label + " is used as a title.", label)
    rows = terms(
        "The Siege of Swallow's End began. Meeting Ara Flint, the envoy left. "
        "At the Meeting Hall, Arva's friends discussed the First Battle of Dyer’s Rest."
    )
    assert rows["Siege of Swallow's End"]["kind"] == "event"
    assert rows["First Battle of Dyer’s Rest"]["kind"] == "event"
    assert rows["Meeting Hall"]["kind"] == "place"
    assert rows["Ara Flint"]["kind"] == "person"
    assert "Meeting Ara Flint" not in rows


def test_directions_are_contextual_even_next_to_rare_place_names():
    rows = terms(
        "回青釉城的途中，她写信给友人。再去青釉城参加庆典。"
        "他们在去青釉城参加会盟时获救。她到了回声琉璃岛，后来前往名霞玉泉城。"
        "一位工匠因桐木之战而错过这项传统。"
        "她登上去清虹湾的船。有人送她们回茶音港。伙伴们等不及去月霞镇。"
    )
    assert rows["青釉城"]["count"] == 3
    assert rows["回声琉璃岛"]["kind"] == rows["名霞玉泉城"]["kind"] == "place"
    assert rows["桐木之战"]["kind"] == "event"
    for label in ("清虹湾", "茶音港", "月霞镇"):
        assert rows[label]["kind"] == "place"
        assert not any(label in other for other in rows if other != label)
    assert {"回青釉城", "去青釉城", "声琉璃岛", "因桐木之战", "项传统"}.isdisjoint(rows)


def test_months_and_surnames_are_not_automatically_materials_or_places():
    rows = terms(
        "Lady June Velrin led House Bronze in June. "
        "Before the Battle of Brass, Lord Veldrin left for June Haven in March."
    )
    assert rows["June Velrin"]["kind"] == "person"
    assert rows["June Haven"]["kind"] == "place"
    assert rows["House Bronze"]["kind"] == "house"
    assert rows["Battle of Brass"]["kind"] == "event"
    assert {"June", "March"}.isdisjoint(rows)


@pytest.mark.parametrize("lead", ["另见", "另有", "参见", "详见", "另请参阅", "另見", "參見"])
def test_inline_cross_references_keep_the_exact_family(lead):
    body = f"暮鸽家族与银铃家族联姻。{lead}梧桐家族。"
    rows = terms(body, "初卷·航行小记")
    assert rows["梧桐家族"]["kind"] == "house"
    assert rows["梧桐家族"]["start"] == body.index("梧桐家族")
    assert rows["梧桐家族"]["count"] == 1
    assert lead + "梧桐家族" not in rows
    assert "梧桐家族" not in terms("另见：梧桐家族\n参见：梧桐家族")


def test_offices_do_not_replace_named_places_or_invent_hometowns():
    text = (
        "Lords of Flaxenfort and the Amberlands arrived. "
        "The Lords of Thistle Bay met the Order of Bellhaven. "
        "Lords Iven Sorel and Lita Arbor signed, as did the Lords of Haze."
    )
    rows = terms(text)
    for label, kind in (
        ("Flaxenfort", "place"),
        ("Amberlands", "region"),
        ("Thistle Bay", "place"),
    ):
        assert rows[label]["kind"] == kind
        assert rows[label]["count"] == 1
        assert rows[label]["start"] == text.index(label)
    assert rows["Lords of Thistle Bay"]["kind"] == "group"
    assert rows["Order of Bellhaven"]["kind"] == rows["Lords of Haze"]["kind"] == "group"
    assert rows["Iven Sorel"]["kind"] == rows["Lita Arbor"]["kind"] == "person"
    assert {"Lords", "Haze", "Bellhaven"}.isdisjoint(rows)


@pytest.mark.parametrize(
    "body",
    [
        'The episode "A Copper Crown" aired last week.',
        "“The Copper Crown” is the sixth episode of the season.",
        "She wrote a novella titled The Copper Crown.",
        "The episodes “A Violet Bow”, “The Copper Crown”, “An Indigo Sword” won prizes.",
        "小说《墨雨剑》刚刚出版。",
        "《墨雨剑》是一部电影。",
    ],
)
def test_media_titles_do_not_create_artefacts(body):
    assert all(r["kind"] != "object" for r in terms(body).values())


@pytest.mark.parametrize(
    ("label", "mention", "actual"),
    [
        (
            "Copper Crown",
            'The episode "A Copper Crown" aired. ',
            "The captain found a Copper Crown.",
        ),
        ("墨雨剑", "小说《墨雨剑》刚刚出版。", "她的佩剑名为“墨雨剑”。"),
        ("练剑", "她在练剑。", "她的佩剑名为“练剑”。"),
        ("练剑", "她在练剑。", "工匠送出家传宝剑练剑。"),
        ("此剑", "她用此剑抵御攻击。", "她的佩剑名为“此剑”。"),
    ],
)
def test_same_named_artefact_has_its_own_count_and_evidence(label, mention, actual):
    for body in (mention + actual, actual + mention):
        row = terms(body)[label]
        assert row["kind"] == "object"
        assert row["start"] == body.index(actual) + actual.index(label)
        assert row["count"] == 1


def test_media_context_alone_does_not_erase_quoted_artefacts():
    rows = terms(
        'In the episode the captain carries "The Violet Blade". '
        "The novel features a Jade Crown. They display “A Scarlet Sword”, "
        "“The Ivory Blade”, “A Blue Shield”."
    )
    for label in ("Violet Blade", "Jade Crown", "Scarlet Sword", "Ivory Blade", "Blue Shield"):
        assert rows[label]["kind"] == "object"


def test_actions_and_pronouns_are_not_names_of_blades():
    rows = terms(
        "她在练剑。骑士在挥剑、拔剑。她用此剑抵御攻击。她举起此剑。那柄刀。"
        "铜盾、金枪和朱剑。神匠铸成的练霞剑。"
    )
    assert {k for k, v in rows.items() if v["kind"] == "object"} == {
        "铜盾",
        "金枪",
        "朱剑",
        "练霞剑",
    }


def test_whisper_and_indefinite_customs_are_not_cultures():
    rows = terms(
        "他说了一声近乎耳语。侍者低声耳语。有些习俗很古老。遵守一些习俗。"
        "村民的冰莲习俗和古语。探险者听到了青羽语。"
    )
    assert {k for k, v in rows.items() if v["kind"] == "culture"} == {"冰莲习俗", "古语", "青羽语"}


def test_generic_events_and_beliefs_are_not_named_subjects():
    rows = terms(
        "这一战争。那场战役。此次起义。这次叛乱。此一系列战争。"
        "很多风俗。虔诚信仰。根据传统。这个仪式。这一习俗。这种信仰。不同信仰。"
        "遵守很多风俗。当地有不少传统。这些战争。"
    )
    assert not {v["kind"] for v in rows.values()} & {"event", "culture"}


def test_worship_can_be_part_of_the_ritual_name():
    rows = terms("祖树崇拜仪式。百鸟崇拜信仰。月泉崇拜宗教。风铃崇拜者传统。信众崇拜暮鸢信仰。")
    assert {k for k, v in rows.items() if v["kind"] == "culture"} == {
        "祖树崇拜仪式",
        "百鸟崇拜信仰",
        "月泉崇拜宗教",
        "风铃崇拜者传统",
        "暮鸢信仰",
    }


def test_event_verb_boundaries_respect_named_ordinals():
    rows = terms("发生青槐之战。经历过第十次稻湾战争。此次绣叶起义。发生过战争。")
    assert {k for k, v in rows.items() if v["kind"] == "event"} == {
        "青槐之战",
        "第十次稻湾战争",
        "绣叶起义",
    }


def test_named_cultures_start_after_the_verb_and_keep_their_own_span():
    text = (
        "村民崇拜月泉之灵信仰。工匠遵循金铃传统。守庙人虔诚信仰清藤教。"
        "长老主持燃灯仪式。月泉之灵信仰。"
    )
    rows = terms(text)
    assert {k for k, v in rows.items() if v["kind"] == "culture"} == {
        "月泉之灵信仰",
        "金铃传统",
        "清藤教",
        "燃灯仪式",
    }
    for label in ("月泉之灵信仰", "金铃传统", "清藤教", "燃灯仪式"):
        assert rows[label]["start"] == text.index(label)
    assert rows["月泉之灵信仰"]["count"] == 2


def test_demonstratives_do_not_destroy_ordinals_or_real_names_with_the_same_ending():
    text = (
        "第一次蒲草湾战争。第十二次青禾战争。北岭统一战争。那次竹铃城之乱。"
        "这场赤枫战役。这种霁冠习俗。口述传统。星苗信仰。"
    )
    rows = terms(text)
    assert {k for k, v in rows.items() if v["kind"] == "event"} == {
        "第一次蒲草湾战争",
        "第十二次青禾战争",
        "北岭统一战争",
        "竹铃城之乱",
        "赤枫战役",
    }
    assert {k for k, v in rows.items() if v["kind"] == "culture"} == {
        "霁冠习俗",
        "口述传统",
        "星苗信仰",
    }
