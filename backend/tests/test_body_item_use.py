import pytest

from app.services.body_item_use import named_item_use


@pytest.mark.parametrize(
    ("sentence", "person", "item"),
    [
        (
            "岚冬·风梢爵士用棘泉家族的族剑碧藤在灰塔前处死了逃兵",
            "岚冬·风梢",
            "碧藤",
        ),
        ("星露·涌石用巨剑落铃在石阶上砍断了粗绳", "星露·涌石", "落铃"),
        ("杉霭·玉漪伯爵使用佩剑风笛斩断了铁索", "杉霭·玉漪", "风笛"),
        ("星露·涌石用宝刀落铃在庭院里砍下了木偶的手", "星露·涌石", "落铃"),
        ("曉葵・林蔭用靜月家族的族劍雪雀將鐵索斬斷", "曉葵・林蔭", "雪雀"),
        (
            "Ser Rani Glowpine used the sword named Frostmoth to cut the rope",
            "Rani Glowpine",
            "Frostmoth",
        ),
        (
            "Lord Rani Glowpine beheaded the deserter with the sword Frostmoth",
            "Rani Glowpine",
            "Frostmoth",
        ),
        (
            "Orla Pyrestem struck the gate with a bronze axe named Sky Thorn",
            "Orla Pyrestem",
            "Sky Thorn",
        ),
    ],
)
def test_named_instrument_and_actor_are_literal(sentence, person, item):
    assert named_item_use(sentence) == (person, "使用过", item)
    assert person in sentence and item in sentence


@pytest.mark.parametrize(
    "sentence",
    [
        "岚冬·风梢爵士把棘泉家族的族剑碧藤交给了卫兵",
        "岚冬·风梢使用族剑碧藤作为信物",
        "岚冬·风梢手持族剑碧藤在灰塔前处死了逃兵",
        "岚冬·风梢用族剑碧藤打造了两柄匕首",
        "岚冬·风梢用族剑碧藤在灰塔前处死逃兵的传闻",
        "岚冬·风梢用族剑碧藤的仿品在灰塔前处死了逃兵",
        "岚冬·风梢用族剑碧藤在灰塔前准备处死逃兵",
        "岚冬·风梢用族剑碧藤未能斩断铁索",
        "岚冬·风梢爵士准备用族剑碧藤斩断铁索",
        "岚冬·风梢爵士决定用族剑碧藤斩断铁索",
        "岚冬·风梢用族剑碧藤在灰塔内将要处死逃兵",
        "岚冬·风梢用族剑碧藤在灰塔前假装处死了逃兵",
        "岚冬·风梢用族剑碧藤在灰塔前命卫兵处死逃兵",
        "岚冬·风梢用族剑碧藤在灰塔前由护卫行刑",
        "岚冬·风梢用族剑碧藤在灰塔前处死逃兵的画像",
        "岚冬·风梢用族剑碧藤在灰塔前处死了逃兵的描述缺少依据",
        "岚冬·风梢用族剑碧藤在灰塔前处死了逃兵的细节难以置信",
        "岚冬·风梢用族剑碧藤在灰塔前行刑的计划",
        "岚冬·风梢用族剑碧藤斩断了",
        "岚冬·风梢将用族剑碧藤斩断铁索",
        "岚冬·风梢没有用族剑碧藤斩断铁索",
        "据说岚冬·风梢用族剑碧藤斩断铁索",
        "有人称岚冬·风梢用族剑碧藤斩断铁索",
        "岚冬·风梢否认用族剑碧藤斩断铁索",
        "若岚冬·风梢用族剑碧藤斩断铁索",
        "如果岚冬·风梢用族剑碧藤斩断铁索",
        "岚冬·风梢命人用族剑碧藤斩断铁索",
        "用棘泉家族的族剑碧藤在灰塔前处死了逃兵",
        "岚冬爵士用棘泉家族的族剑碧藤在灰塔前处死了逃兵",
        "岚冬·风梢爵士用棘泉家族的族剑在灰塔前处死了逃兵",
        "岚冬·风梢爵士用族剑在灰塔前行刑",
        "岚冬·风梢用族剑亲手斩断了铁索",
        "岚冬·风梢用族剑原型斩断了铁索",
        "岚冬·风梢用族剑样本斩断了铁索",
        "岚冬·风梢用族剑碧藤和长剑落铃斩断了铁索",
        "Rani Glowpine gave the sword named Frostmoth to Orla Pyrestem",
        "Rani Glowpine held the sword Frostmoth at the gate",
        "Rani Glowpine used the sword Frostmoth to reforge a blade",
        "Rani Glowpine used the sword Frostmoth to represent the sun",
        "Rani Glowpine used the sword Frostmoth as a nickname",
        "Rani Glowpine plans to cut the rope with the sword Frostmoth",
        "Rani Glowpine did not cut the rope with the sword Frostmoth",
        "They say Rani Glowpine cut the rope with the sword Frostmoth",
        "Rani Glowpine killed the man who came with the sword Frostmoth",
        "Rani Glowpine struck the gate with Orla Pyrestem",
        "Rani Glowpine cut the rope with an unnamed sword",
        "Ser Rani cut the rope with the sword Frostmoth",
        "Captain Rani used the sword named Frostmoth to cut the rope",
        "The Captain cut the rope with the sword Frostmoth",
        "She used the sword Frostmoth to cut the rope",
    ],
)
def test_no_owner_alias_or_action_inferred(sentence):
    assert named_item_use(sentence) is None
