"""Small fixed reading exercises for the complete, offline indexing path."""

import pytest

from app.services.body_index import analyze

CASES = [
    ("旧印背面刻着“砚螺家族”四字。", "砚螺家族", ""),
    ("旁支的正式族名是“云喉堡芦鳍家族”。", "云喉堡芦鳍家族", ""),
    ("另一支署名“砂舷港芦鳍家族”。", "砂舷港芦鳍家族", ""),
    ("谱牒注明全称为“锈灯湾的昙翎家族”。", "锈灯湾的昙翎家族", ""),
    ("使者在灰螺港拜访昙翎家族。", "昙翎家族", ""),
    ("林哨撤走后，渡工转而投靠归帆家族。", "归帆家族", ""),
    ("这封回信由守砚家族转交给织霜家族。", "守砚家族 织霜家族", ""),
    ("璃苔谷之主及落穗家族均在册。", "落穗家族", ""),
    ("会场里有三个家族，另两个家族没有派人。", "", ""),
    ("七鳞家族派出三名使者。", "七鳞家族", ""),
    ("名册上只有两家，分别是藤鼓家族和灰萤家族。", "藤鼓家族 灰萤家族", ""),
    ("绢鸥家族与蜜釉家族联姻。", "绢鸥家族 蜜釉家族", "绢鸥家族 联姻 蜜釉家族"),
    ("帆铃家族与石梭家族同日抵港。", "帆铃家族 石梭家族", ""),
    ("潮纸家族的封地不是弦芦堡。", "潮纸家族", ""),
    ("据传，皂羽家族的封地是雾铃堡，尚未证实。", "皂羽家族", ""),
    ("瓷棘家族否认了与杏舟家族联姻的传闻。", "瓷棘家族 杏舟家族", ""),
    ("篷萤家族的现任族长是绫穗·篷萤。", "篷萤家族", "篷萤家族 现任族长 绫穗·篷萤"),
    ("砺风·砚螺曾任砚螺家族族长。", "砚螺家族", "砺风·砚螺 曾任族长 砚螺家族"),
    (
        "桐锚家族的封地是星笛堡。星笛堡位于烛藤郡。",
        "桐锚家族",
        "桐锚家族 封地 星笛堡|星笛堡 位于 烛藤郡",
    ),
    ("桐锚家族的封地并非雁绳堡，而是星笛堡。", "桐锚家族", "桐锚家族 封地 星笛堡"),
]


@pytest.mark.parametrize(("body", "labels", "explicit"), CASES)
def test_family_names_and_explicit_statements(body, labels, explicit):
    terms, edges, limited = analyze("文书", body)
    assert not limited
    assert all(body[t["start_char"] : t["end_char"]] == t["label"] for t in terms)
    assert {t["label"] for t in terms if t["kind"] == "house"} == set(labels.split())
    names = {term["node"]: term["label"] for term in terms}
    facts = set()
    for edge in edges:
        if edge["inferred"]:
            continue
        left = names[edge["left_node"]]
        right = names[edge["right_node"]]
        evidence = body[edge["start_char"] : edge["end_char"]]
        assert left in evidence and right in evidence
        predicate = edge["predicate"]
        if predicate == "联姻" and evidence.index(right) < evidence.index(left):
            left, right = right, left
        facts.add(f"{left} {predicate} {right}")
    assert facts == (set(explicit.split("|")) if explicit else set())


def indexed_houses(body: str, title="地志"):
    terms, claims, _ = analyze(title, body)
    return {t["label"]: (t["mentions"], t["start_char"]) for t in terms if t["kind"] == "house"}, [
        (c["left_node"], c["predicate"], c["right_node"]) for c in claims if not c["inferred"]
    ]


@pytest.mark.parametrize("verb", ["联合", "向"])
def test_qualified_names_on_both_sides_do_not_create_two_extra_houses(verb):
    left = "纤冬堡的雾森家族"
    right = "织扇镇的熏桂家族"
    short = "雾森家族"
    action = f"{left}{verb}{right}" + ("宣战" if verb == "向" else "")
    body = f"🕯️ {action}。{action}。{short}到场。"
    counts, edges = indexed_houses(body)
    assert counts == {
        left: (2, body.index(left)),
        right: (2, body.index(right)),
        short: (1, body.rindex(short)),
    }
    assert edges == [("house:" + left, "宣战" if verb == "向" else verb, "house:" + right)]
    # No hint may leak into another article with identical words.
    assert indexed_houses(left + "入住白汀堡。")[0] == {short: (1, len("纤冬堡的"))}


def test_branch_parent_and_suffix_of_child_are_disjoint_mentions():
    child = "白釉堡的桐锚家族"
    parent = "星笛港的桐锚家族"
    source = child + "是" + parent + "的分支。"
    counts, edges = indexed_houses(source)
    assert counts == {child: (1, 0), parent: (1, source.index(parent))}
    assert edges == [("house:" + parent, "分支", "house:" + child)]


def test_qualified_name_on_an_uncertain_statement_does_not_supply_an_article_hint():
    sentence = "据传，鸣沙堡的羽鸣家族向霜铃家族宣战。"
    body = "鸣沙堡的羽鸣家族入住青螺湾。" + sentence
    counts, edges = indexed_houses(body)
    assert counts == {
        "羽鸣家族": (2, body.index("羽鸣家族")),
        "霜铃家族": (1, body.index("霜铃家族")),
    }
    assert edges == []
