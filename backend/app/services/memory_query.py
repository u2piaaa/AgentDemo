"""Interpret explicit subjects, follow-ups and dates without calling a model."""

import re

from app.services.memory_extract import normalize, preference_topic, project_name, sensitive

# Query expansions are concepts, not possible answers to insert into the prompt.
_INTENTS = {
    "owner": r"负责人|负责(?:的|人)?(?:是|有)?谁|谁(?:来|负责|在|管|跟进|牵头|带队|接手)|谁.{0,3}负责|归谁|谁是|牵头人|负责人选|主理人|项目经理|owner|\blead\b|in charge",
    "contact": r"联系人|谁对接|找谁|联络人|联系谁|对接人|对接.{0,2}谁|contact",
    "budget": r"预算|花费|多少钱|多少[万亿块钱]|经费|费用|资金|成本|金额|开销|能花|开支|budget|cost",
    "launch": r"上线|上架|发版|发布|推出|开售|投产|面世|对外开放|launch|release|go live|ship date",
    "delivery": r"交付|交货|收货|到货|验收|完工|交稿|delivery|deliver",
    "deadline": r"截止|哪天到期|最后期限|最晚|大限|deadline|due date",
    "database": r"数据库|数据存储|存储引擎|数据存在|数据层|保存数据|用的什么库|database|\bsql\b",
    "technology": r"技术栈|技术选型|技术方案|编程语言|开发语言|tech stack",
    "backend": r"后端|服务端|backend",
    "frontend": r"前端|frontend",
    "place": r"地点|集合|在哪儿|碰头|见面|venue",
    "meeting": r"开会|例会|周会|晨会|会议|组会|站会|meeting",
    "pet": r"宠物|我家.{0,4}[猫狗兔]|我的[猫狗]|猫咪|狗狗|\b(?:dog|cat|pet)\b",
    "name": r"我(?:叫|的名字|的称呼|是谁)|怎么称呼我|叫我什么|我的昵称|my name|call me",
    "occupation": r"我的工作|我的职业|我做什么|我从事|我的岗位|my job|my occupation",
    "location": r"住在|住哪|我在哪个城市|居住地|常住|where do i live",
    "decision": r"决定|决策|定了什么|确定.{0,3}方案|decision",
    "project": r"项目(?:背景|目标|定位|代号|名称|是什么)|目标用户|主要面向|是什么产品",
    "habit": r"习惯|日常|平时|每天|habit|usually",
    "preference": r"偏好|口味|喜欢|爱喝|我想喝|我的要求|我希望|习惯|prefer|favo[u]?rite",
}
NOISE = {
    "项目",
    "相关",
    "之前",
    "以前",
    "一下",
    "当时",
    "内容",
    "记录",
    "最新",
    "那个",
    "现在",
    "我的",
    "记忆",
    "是什",
    "时间",
    "什么",
    "哪天",
    "是谁",
    "怎么",
    "帮我",
    "问过",
    "这个",
    "工作",
}


# Only inspect concepts in an existing candidate. No possible answers or
# product names are injected into the query or sent to a provider.
_EVIDENCE = {
    "owner": r"负责|主管|牵头|主导|接手|跟进|归属|主持",
    "contact": r"对接|联系|联络|接洽",
    "budget": r"(?:[\d.]+|[一二三四五六七八九十百千两]+)\s*(?:元|万|亿|圆|块)|[¥￥$]\s*\d+",
    "database": r"数据库|数据存储|存储引擎|\b(?:[a-z]*sql(?:ite)?\d*|[a-z]+db|redis|oracle)\b",
    "place": r"集合[地处点]|集结[地处点]|会合[地处点]|见面地点|碰头[地处点]|集合在|约在",
}
_EVIDENCE_RE = {k: re.compile(v, re.I | re.ASCII) for k, v in _EVIDENCE.items()}


def grounded_concept(keys: set[str], content: str) -> bool:
    return any(pattern.search(content) for key, pattern in _EVIDENCE_RE.items() if key in keys)


def intents(text: str) -> set[str]:
    keys = {key for key, pattern in _INTENTS.items() if re.search(pattern, text, re.I)}
    # A delivery *code* or release checklist is not a request for a date.
    if re.search(
        r"(?:验收|交付|发布|上线)(?:的)?(?:口令|口号|编号|代码|密码|清单|资料|报告|标准|条件|说明|流程|步骤|内容|文档|版本|故障)",
        text,
    ):
        keys.difference_update({"launch", "delivery", "deadline"})
    if re.search(
        r"怎么|如何|为什么|怎样|异常|回滚|故障|报错|失败|原因|修复|撤销|取消", text
    ) and not re.search(r"时间|日期|几[月日号]|哪[天日]|何时|什么时候", text):
        keys.difference_update({"launch", "delivery", "deadline"})
    if "contact" in keys:
        keys.add("owner")
    if "technology" in keys:
        keys.update(["database", "frontend", "backend"])
    if not keys and re.search(r"哪天|几月|什么时候|日期|时间|几号|when", text, re.I):
        keys.update(["launch", "delivery", "deadline", "meeting"])
    if preference_topic(text):
        keys.add("preference")
    return keys


def timeline(text: str) -> str:
    if re.search(
        r"变更记录|历史版本|历次|演变|变化过程|前后|改了几次|如何变化|变迁|timeline", text, re.I
    ):
        return "timeline"
    if re.search(r"最初|一开始|起初|最早|originally|initially", text, re.I):
        return "first"
    if re.search(
        r"上一个|上次的|上一版|原先|原来|改[动期]?前|调整前|之前的|以前的|previous|before the change",
        text,
        re.I,
    ):
        return "previous"
    return "current"


_PERSON_PROJECT = re.compile(
    r"^(?:(?:请问|帮我查一下|请告诉我|查一下|请查一下|我想知道|看看|关于|由)\s*)*"
    r"([\w·-]{2,24}?)(?:在|所)?(?:负责|牵头|管理|对接)(?:的|哪些|的是哪个|哪个|了哪些)(?:那个|这个|哪些|几个)?项目"
)


def actor(query: str) -> str:
    person = _PERSON_PROJECT.match(query.strip())
    if person and person[1] not in {"哪个人", "什么人", "由谁", "谁在", "目前", "现在"}:
        return person[1]
    return ""


_PREFIX = re.compile(
    r"^(?:请问|请告诉我|告诉我|请|帮我(?:看下|看看|查下|查询|查查)?|想知道|我想知道|关于|还记得|"
    r"之前的?|现在的?|最初的?|原来的?|一开始的?|以前的?|最新的?|看看|查询|查一下|回忆一下|回忆|"
    r"(?:根据|对照|参考)(?:之前|以前|给出|现有|本次|上次|我提供)?的?(?:文档|资料|记录|内容)|"
    r"(?:给出|列出|提供|总结|梳理|整理|查看|查看下|介绍|说明|找出|查找|检索|展示|看看)(?:一下)?|"
    r"谁是|谁负责|谁在负责|那(?!个)|对比一下|对比|比较一下|比较|把|我们(?:在用|用|使用)?的?|我(?:用|使用)?的|我自己的)"
)
# Require a specific project field before interpreting an unmarked prefix as
# a name. A broad Chinese noun phrase in a document search isn't a project.
_FIELD = re.compile(
    r"谁负责|谁在负责|归谁|由谁|谁来|谁管|谁接手|负责人|牵头人|负责的是谁|联系人|对接人|"
    r"总?预算|经费|花费|费用|成本|开销|多少钱|能花|资金|金额|"
    r"上线|发布|上架|发版|推出|开售|投产|面世|对外开放|交付|交货|验收|截止|到期|"
    r"技术栈|数据库|后端|前端|还能记得什么"
)
_MODIFIERS = re.compile(
    r"(?:的|分别|最初|一开始|原先|原来|以前|之前|目前|现在|当前|今年|最新|新的|正式|计划|最终|"
    r"上一个|上一版|什么时候|日期|何时|几月几号|几号|哪天|几月|预计|总共|一共|到底|大概|是多少|是|要|在|由)$"
)
_GENERIC = NOISE | {
    "哪个",
    "我在",
    "我自己",
    "上次那个",
    "这次的",
    "当前这个",
    "当前该",
    "所有",
    "全部",
    "各个",
    "每个",
    "这些",
    "那些",
    "我们",
    "咱们",
    "我的",
    "团队",
    "产品",
    "公司",
    "整个",
    "这次",
    "本次",
    "有谁",
    "还是",
    "现在有",
    "为什么",
    "哪些",
    "还有",
    "何时",
    "比较",
    "文档",
    "资料",
    "记录中",
    "本月",
    "今年",
    "上次",
    "下次",
}


def quoted_subject(query: str) -> str:
    match = re.search(r"(?:关于|围绕)\s*[「“《]([^」”》\n]{1,80})[」”》]", query)
    return normalize(match[1]) if match else ""


def project_names(query: str) -> set[str]:
    if actor(query) or quoted_subject(query):
        return set()
    clean = query.strip()[:100]
    if by_owner := re.fullmatch(
        r"(?:请问)?谁(?:在|来)?负责(?:了)?([\w·-]{2,24}?)(?:项目)?[？?。]?", clean
    ):
        subject = normalize(by_owner[1])
        if subject not in _GENERIC and not subject.endswith("项目"):
            return {subject}
    for _ in range(4):
        clean = _PREFIX.sub("", clean).strip(" ，,：:")
    focus = project_name(clean)
    if not focus or re.search(r"项目(?:和|与|跟|以及|、|，|,|及).{1,24}项目", clean):
        match = _FIELD.search(clean)
        if not match:
            return set()
        prefix = clean[: match.start()]
        # A price question can describe an action rather than a proper noun.
        if match[0] in {"多少钱", "能花"} and not prefix.endswith("的") and len(prefix) > 4:
            return set()
        focus = prefix.strip(" 的《》“”「」")
        # Strip attribute modifiers only when the project is unmarked.
        focus = re.sub(
            r"(?<=..)(?:的)?(?:人员|人力|人事|运营|产品|开发|市场|研发|设计|采购|测试|部门|技术|年度|每月|客户|总|选用|用什么|使用什么|用的是|采用什么|使用|采用|用)$",
            "",
            focus,
        ).rstrip("的")
        for _ in range(6):
            focus = _MODIFIERS.sub("", focus)
    names = set()
    if re.search(
        r"^(?:在|从|依据|根据|包含|结合|刚刚|刚才|能否|能不能|怎么|是否|如何|这个|那个|这[个份次]|有无|有没有|有关|哪些|为什么|请|查阅)",
        focus,
    ):
        return set()
    parts = re.split(r"和|与|跟|以及|、|，|,|及", focus)
    for name in [focus] if any(len(p) < 2 for p in parts) else parts:
        name = normalize(name).removesuffix("项目").strip("的")
        if re.fullmatch(r"[\w·-]{2,24}", name) and name not in _GENERIC:
            names.add(name)
    return names


_FOLLOW_UP = re.compile(
    r"^(?:(?:那(?:么)?|还有|以及|这个项目|该项目|它|其|的|再问下|再问一下|然后|原来|之前|最初|现在|目前|最新|分别|当时|以前|一开始|[，, ]){0,6})"
    r"(?:谁|由谁|归谁|什么时候|何时|几月|几号|哪天|多少钱|哪位|预算|经费|费用|成本|负责人|联系人|"
    r"上线|发布|交付|验收|截止|技术栈|数据库|后端|前端)"
)


def contextualize(query: str, history: list[dict], *, local: bool = True) -> str:
    """Use only a short, uninterrupted chain of user follow-ups as context."""
    if (local and history and re.fullmatch(
        r"(?:那(?:么)?|这种情况|这样|这时|如果|还可以|向谁|能否|能不能|怎么|如何|需要|要不要|应该|要去).{0,14}[？?]?",
        query.strip(),
    ) and not _FOLLOW_UP.match(query.strip()) and not project_names(query)):
        prior = next((m["content"] for m in reversed(history[-8:]) if m["role"] == "user"), "")
        if (0 < len(prior) <= 160 and not sensitive(prior) and not actor(prior)
                and not project_names(prior) and not re.search(r"[-_]\d{2}|https?://", prior, re.I)
                and re.search(r"[\u3400-\u9fff]{4}", prior)):
            return query.strip().rstrip("？?") + " " + re.sub(r"[？?]", " ", prior[-64:]).strip()
    if local and history and len(query) <= 160 and re.search(
        r"\b(?:it|its|they|them|that|those|these|their|he|she|his|her|there|this)\b"
        r"|^(?:and |what about |how about |why\?|how so\?)", query.strip(), re.I | re.ASCII,
    ):
        previous = next((m["content"] for m in reversed(history[-8:]) if m["role"] == "user"), "")
        if (previous and len(previous) <= 200 and previous != query and not sensitive(previous)
                and re.fullmatch(r"[\x20-\x7e]+", previous)
                and re.search(r"[a-zA-Z]{3}", previous)
                and not re.search(r"[-_]\d{2}|https?://", previous, re.I)):
            return query.strip() + " " + previous

    if (
        not history
        or len(query) > 36
        or not _FOLLOW_UP.match(query.strip())
        or project_names(query)
    ):
        return query
    for message in reversed(history[-8:]):
        if message["role"] != "user":
            continue
        text = message["content"]
        if len(text) > 240 or sensitive(text) or actor(text):
            break
        names = project_names(text)
        if len(names) == 1:
            return next(iter(names)) + "项目的" + query
        if names or not _FOLLOW_UP.match(text.strip()):
            break
    return query


_FIELDS_WITH_EVIDENCE = {
    "launch",
    "delivery",
    "deadline",
    "budget",
    "owner",
    "contact",
    "technology",
    "frontend",
    "backend",
    "database",
}


def attribute_matches(keys: set[str], text: str) -> bool:
    """A project mention alone doesn't substantiate a precise field."""
    fields = keys & _FIELDS_WITH_EVIDENCE
    if not fields:
        return True
    if grounded_concept(fields, text):
        return True
    if fields.issubset({"launch", "delivery", "deadline"}):
        if not re.search(
            r"\d+[-./年月日号点:]|[一二三四五六七八九十]+[月日点]|周[一二三四五六日天]|下周|近日|延期|待定|未定|今天|明天|季度|本月|下月|月底|年末",
            text,
        ):
            return False
    return any(re.search(_INTENTS[field], text, re.I) for field in fields)
