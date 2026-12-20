"""A namesake article may locate its own battle in the following sentence."""

import pytest

from app.services.body_battle_leads import battle_location

BATTLE = "白杉河之战"
FIRST = BATTLE + "（Battle at the Pines），是白帆内战中的一场战役。"
SECOND = "它发生于130 AC，于青芦郡白杉河的一个渡口打响"
EN_NAME = "Battle of Cinder Quay"
EN_INTRO = f"The {EN_NAME} was an early battle in the Ember War. "
EN_FORD = "It was fought at a ford on the Lavender River in Amber County"


@pytest.mark.parametrize(
    "title,header,passage,event,area",
    [
        (
            BATTLE + " 〔海志〕",
            "# 白杉河之战\n\n",
            "白杉河之战（Battle of the White Pine）〔远航志 · 第7章〕〔三港志 · 第58章〕 "
            "是白帆之战的初期战役也是青舟家族的第一场战役。这场战役发生在青芦郡的石渡河区域",
            BATTLE,
            "青芦郡",
        ),
        (BATTLE, "", FIRST + SECOND, BATTLE, "青芦郡"),
        (BATTLE + "（白帆内战）〔卷上〕", "", FIRST + SECOND, BATTLE, "青芦郡"),
        (BATTLE + "(白帆)", "", FIRST + SECOND, BATTLE, "青芦郡"),
        (BATTLE + "(白帆内战)", "\r\n# 白杉河之战\r\n\r\n", FIRST + SECOND, BATTLE, "青芦郡"),
        (BATTLE, "", FIRST + "该战役于星帆郡爆发", BATTLE, "星帆郡"),
        (BATTLE, "", FIRST + "这场战斗发生于云帆行省", BATTLE, "云帆行省"),
        ("青叶郡之战", "", "青叶郡之战是一场战役。此战发生在星烟郡", "青叶郡之战", "星烟郡"),
        ("一帆之战", "", "一帆之战是一场战役。该战发生于春泉州", "一帆之战", "春泉州"),
        ("青芦堡攻防战", "", "青芦堡攻防战是一场战斗。此战在月枝州打响", "青芦堡攻防战", "月枝州"),
        (
            "白杉河之戰",
            "",
            "白杉河之戰是一場戰役。這場戰役發生在靑蘆郡的石渡河區域",
            "白杉河之戰",
            "靑蘆郡",
        ),
        (EN_NAME, "", EN_INTRO + EN_FORD, EN_NAME, "Amber County"),
        (
            EN_NAME + " 〔Island Notes〕",
            "\n## Battle of Cinder Quay\r\n  ",
            EN_INTRO + "The battle took place in Anchor Province",
            EN_NAME,
            "Anchor Province",
        ),
        (EN_NAME, "", EN_INTRO + "It occurred in 130 AC, in the North", EN_NAME, "North"),
        (
            "Siege of Mist Quay",
            "",
            "The Siege of Mist Quay was an engagement of the Glass War. This siege took place in Élan County",
            "Siege of Mist Quay",
            "Élan County",
        ),
    ],
)
def test_evidence_keeps_both_sentences_without_expanding_the_title(
    title, header, passage, event, area
):
    end = "." if passage.startswith("The ") else "。"
    body = header + passage + end + "\nOther notes."
    fact = battle_location(title, body)
    assert fact == {
        "left": event,
        "right": area,
        "left_kind": "event",
        "right_kind": "region",
        "predicate": "发生于",
        "start": len(header),
        "end": len(header + passage),
    }
    excerpt = body[fact["start"] : fact["end"]]
    assert event in excerpt == passage and area in excerpt and len(excerpt) <= 480


@pytest.mark.parametrize(
    "title,text",
    [
        ("", FIRST + SECOND),
        ("白帆内战", FIRST + SECOND),
        ("白杉河之战（另一内战）", FIRST + SECOND),
        ("白杉河之战（旧稿）", FIRST + SECOND),
        ("白杉河之战〔札记〕别册", FIRST + SECOND),
        (BATTLE, "# 其他战役\n\n" + FIRST + SECOND),
        (BATTLE, "# 白杉河之战\n\n这是一场战役。" + SECOND),
        (BATTLE, "# 白杉河之战\n\n\0\0\n" + FIRST + SECOND),
        (BATTLE, "前言。\n" + FIRST + SECOND),
        (BATTLE, "> " + FIRST + SECOND),
        (BATTLE, "“" + FIRST + SECOND + "。”"),
        (BATTLE, "传说" + FIRST + SECOND),
        (BATTLE, FIRST + "另一场战役爆发。" + SECOND),
        (BATTLE, FIRST + "\n" + SECOND),
        (BATTLE, FIRST + "据说" + SECOND),
        (BATTLE, FIRST + "这场战役并非发生在青芦郡"),
        (BATTLE, FIRST + "此战发生在青芦郡附近"),
        (BATTLE, FIRST + "此战发生在青芦郡外白杉河区域。"),
        (BATTLE, FIRST + "此战发生于青芦郡境外白杉河区域。"),
        (BATTLE, FIRST + "此战发生于青芦郡的东边白杉河区域。"),
        (BATTLE, FIRST + "此战发生于青芦郡之南白杉河区域。"),
        (BATTLE, FIRST + "此战发生在传说中青芦郡的白杉河区域。"),
        (BATTLE, FIRST + SECOND + "。但后来证实上述地点有误。"),
        (BATTLE, FIRST + SECOND + "。此说已被否认。"),
        (BATTLE, FIRST + SECOND + "。实际上这场战役并未发生在这里。"),
        (BATTLE, FIRST + "它发生于130 AC，于青芦郡白杉河附近打响"),
        (BATTLE, FIRST + "这场战役发生于青芦郡以北的暮港州"),
        (BATTLE, FIRST + "这场战役发生在青芦郡与暮港州"),
        (BATTLE, FIRST + "这场战役发生在疑似青芦郡"),
        (BATTLE, FIRST + "此战在青芦郡骑士撤退后于暮港州打响"),
        (BATTLE, FIRST + "白帆内战发生在青芦郡"),
        (BATTLE, FIRST + "该战是青芦郡领主的一场胜利"),
        (BATTLE, FIRST + "此战以青芦郡命名"),
        (BATTLE, FIRST + "青芦郡居民参加了此战"),
        (BATTLE, FIRST + "此战发生在首府"),
        (BATTLE, FIRST + "此战发生于130 AC"),
        (BATTLE, FIRST + "此战发生于青芦郡，但这个说法并未得到证实。"),
        (BATTLE, BATTLE + "是传闻中的一场战役。" + SECOND),
        (BATTLE, BATTLE + "是传说中白帆内战的一场战役。" + SECOND),
        (BATTLE, BATTLE + "是吟游诗人所吟唱的发生于青芦郡的战争。" + SECOND),
        (BATTLE, BATTLE + "和白帆之战是两场战役。" + SECOND),
        (BATTLE, FIRST.replace("（Battle at the Pines）", "（旧稿）") + SECOND),
        ("初期战役", "初期战役是一场战斗。" + SECOND),
        ("收尾之战", "收尾之战是一场战斗。" + SECOND),
        ("Battle at the Pines", FIRST + SECOND),
        (EN_NAME, "Rumor has it that " + EN_INTRO + EN_FORD),
        (EN_NAME, EN_INTRO + "It may have been fought in Amber County"),
        (EN_NAME, EN_INTRO + "It was fought near Amber County"),
        (EN_NAME, EN_INTRO + "It took place in the north of Amber County"),
        (EN_NAME, EN_INTRO + "It was fought in Amber County and Mist Province"),
        (EN_NAME, EN_INTRO + "The war was fought in Amber County"),
        (EN_NAME, EN_INTRO + "The lords of Amber County took part in the battle"),
        (EN_NAME, EN_INTRO + "It was a victory for Amber County"),
        (EN_NAME, EN_INTRO + "It occurred in Amber County according to legend"),
        (EN_NAME, EN_INTRO + EN_FORD + ". This location is disputed."),
        (EN_NAME, EN_INTRO + EN_FORD + ". This account was later disproven."),
        (EN_NAME, EN_INTRO + "It was fought in Amber County, according to an earlier draft."),
        (EN_NAME, EN_INTRO + "The army attacked Amber County"),
        (EN_NAME, EN_INTRO + "It took place in the County"),
        (EN_NAME, EN_INTRO + "It occurred in March"),
    ],
)
def test_no_location_from_a_heading_another_event_or_uncertain_or_imprecise_text(title, text):
    assert battle_location(title, text) is None


def test_long_or_unrelated_opening_cannot_be_skipped():
    assert battle_location(BATTLE, " " * 10000 + FIRST + SECOND) is None
    assert battle_location(BATTLE, FIRST + "。" * 10000 + SECOND) is None
    assert battle_location(BATTLE, FIRST + SECOND + "但" * 10000 + "不成立") is None


def test_subsequent_movement_does_not_change_the_recorded_region():
    text = FIRST + SECOND + "。随后大军前往苍羽州。"
    result = battle_location(BATTLE, text)
    assert result["right"] == "青芦郡" and result["end"] == len(FIRST + SECOND)
