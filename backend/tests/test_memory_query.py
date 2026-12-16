"""Check both sides of project disambiguation without depending on an encoder."""

import pytest

from app.services.memory_query import actor, contextualize, intents, project_names


@pytest.mark.parametrize(
    "text,names",
    [
        ("给出这次项目的验收口令", set()),
        ("看看这个项目的交付文件", set()),
        ("请总结一下我的项目", set()),
        ("列出所有项目的预算", set()),
        ("我在项目里做了什么", set()),
        ("刚才说的项目负责人是？", set()),
        ("谁负责海棠项目？", {"海棠"}),
        ("请给出和风的负责人", {"和风"}),
        ("根据以前的资料，谁负责清新项目", {"清新"}),
        ("青岚和小满项目的预算分别是多少", {"青岚", "小满"}),
        ("比较青岚项目与小满项目的经费", {"青岚", "小满"}),
    ],
)
def test_recognize_names_without_capturing_verbs(text, names):
    assert project_names(text) == names


def test_distinguish_artifacts_from_delivery_or_launch_dates():
    assert "delivery" in intents("项目原来的验收日期？")
    assert "delivery" not in intents("项目验收口令是什么？")
    assert "launch" not in intents("青岚的发布清单都有哪些？")
    assert actor("叶秋负责的项目预算是多少？") == "叶秋"


def test_follow_up_can_only_inherit_a_single_nearby_user_subject():
    q = "那预算呢？"
    named = {"role": "user", "content": "谁是青岚负责人？"}
    bot = {"role": "assistant", "content": "小满项目"}
    assert contextualize(q, [bot]) == q
    assert "青岚" in contextualize(q, [named, bot])
    for previous in ("小满和青岚的发布日期", "今晚吃什么", "叶秋负责的项目有哪些？"):
        assert contextualize(q, [named, {"role": "user", "content": previous}]) == q
    assert contextualize("小满的预算呢？", [named]) == "小满的预算呢？"
