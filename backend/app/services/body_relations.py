"""Conservative, offline relation extraction from explicit bilingual statements.
# Refuse generic subjects and grammatical fragments. Without word boundaries,
# a syntactically valid capture can still be "目前", "他们", or "拒绝效忠".
_SKIP = set(
    "我们 两人 双方 对方 前者 后者 有人 人们 陌生人 "
    "父亲 母亲 妻子 丈夫 儿子 女儿 兄弟 姐妹 领主 国王 骑士 家族 城堡 这里 当地 "
    "重要 观点 异议 责任 权利 意见 何人 何处 何地 什么 人物 谁人 "
    "目前 基地 原先 当时 重新 岛上 尤其 腰间 一起 都成 现在 男爵 伯爵 公爵 爵士 亲王 公主 王子 "
    "刚好 正式 惯用 要么 床伴 常常 的确 高墙 城墙 长剑 战斧 长弓 "
    "封地 家族封地 家堡 族堡 地区 首都 领地 统治者 统治家族 大王 女王 旧城 人类 部分 主要 "
    "前期 中期 晚期 后期 分别 小镇 河畔 城里 海岸 宏伟 神殿 王城 队伍 大军 "
    "he she it they we you him her his them their this that there who everyone someone "
    "house family father mother king lord lady prince queen".split()
)
_NOT_NAME = re.compile(
    r"[的或与與和被将將他她它是]|以及|并且|而且|曾经|想要|已经|已經|准备|"
    r"真正|最后|最终|同意|答应|继续|一[把柄只种]|一系列|领军|交涉|改为|得知|提到了|"
    r"自己|之前|之后|期间|时期|历史上|后来|最初|一直|原本|首次|第一批|同時|宣誓|"
    r"出生于|位于|效忠|来自|统治|跟随|带领|支持|提出|加入|之[父母子女]|有传|又称|也叫|"
    r"旧译|临近|靠近|邻近|领内|麾下|世纪|征服后|半叶|贵族家族|家族.+家族|旁边|以前|最高|最大|"
    r"率领|通过|召集|随后|向其|各个|发生在|发生于|代言人|[一二三四五六七八九十几多两数][座个名位条场处]|"
    r"最富|富有|第.任|人称|只能|现任|原来|王室.+家族|转而|允许|骑士团中|"
    r"^(?:[而但其该这那据據你我当以为令使派随从最都在并于由向有另也称此座作者某]|"
    r"一些|如今|关于|许多|各种|虽然|接着|两人|双方|前往|尽管|直到|因此|同时|先后|"
    r"旧时|揭示|发现|开始|国王|古代|历代|游戏中|正值)|"
    r"^(?:(?:King|Queen|Lady|Lord|Prince) of |(?:Her|His|Their|Another|My|This|That|Some) )|"
    r"(?:应该|应当|正在|以[东西南北]|[东西南北中]部|上面|下面|之间|附近|"
    r"边缘|中心|左右|已久|骑士|称为|前者|后者|"
    r"[曾仍也则却已在才时后所应應想拟擬要改就本再还正上都成又边旁中了们其于作])$"
)
A role points from the referent to the person or object filling it. For
example, 'A is B's son' gives (B, 儿子, A). It says nothing about B's sex.
Evidence spans always refer to unmodified Python string offsets in the body.
"""

import re
from collections.abc import Iterator

from app.services.body_terms import classify_label

_MAX_RELATIONS = 40
_MAX_CLAUSE = 200
_PUNCT = re.compile(r"""[。！？!?；;.\r\n"“”「」『』‘’']""")
_QUOTES = {'"': '"', "'": "'", "“": "”", "‘": "’", "「": "」", "『": "』"}
_NAMED_CATEGORY = re.compile(r"“[\u3400-\u9fff]{1,6}家族”")
_UNCERTAIN = re.compile(
    r"不|没|沒|未|非|无证|無證|无从|無從|否认|否認|谎|謊|谣|謠|传[闻言]|傳[聞言]|"
    r"据[称传悉信]|據[稱傳悉信]|说|說|[自声宣号假]称|[自聲宣號假]稱|听闻|聽聞|流传|流傳|"
    r"有人|写道|寫道|道[，,]|表示|声言|提到|有传|有傳|认为(?!是[\u3400-\u9fff]{2,12}的(?:首府|都城|首都)(?:[，,]|$))|"
    r"認為|记载|記載|疑|冒充|冒名|假扮|假冒|假装|假意|伪造|造假|误传|误认|拒绝|希望|试图|允许|同意|"
    r"伪装|偽裝|虚构|虚假|争议|爭議|待[考定查]|成谜|成謎|真伪|真偽|有望|愿意|願意|"
    r"可能|或许|或許|也许|也許|似乎|大概|如果|假如|假设|据载|据记载|是否|吗|嗎|"
    r"将要|將要|打算|计划|計劃|准备|準備|据推测|本应|本應|尚无|尚無|"
    r"\b(?:not|never|no|cannot|rumou?rs?|reported(?:ly)?|alleged(?:ly)?|disputed|"
    r"claims?|claimed|denied|denies|according to|said|says?|told|legend|states?|stated|"
    r"uncertain|unknown|controversial|speculation|contrary|provided that|supposes?|"
    r"may|might|perhaps|if|would|should|will|could|unconfirmed|unclear|"
    r"believed|supposed(?:ly)?|impost[oe]r|posing|pretended|false|possibly|"
    r"isn't|wasn't|didn't|without|questioned|doubted)\b",
    re.I,
)


def _sentences(text: str) -> Iterator[tuple[int, str]]:
    """Skip Markdown examples and quotations, including multi-sentence dialogue."""
    offset = 0
    closing = fence = ""
    for line in text.splitlines(keepends=True):
        base = offset
        offset += len(line)
        marker = line.lstrip()
        if fence:
            if marker.startswith(fence):
                fence = ""
            continue
        if marker.startswith(("~~~", "```")):
            fence = marker[:3]
            continue
        if marker.startswith((">", "#")):
            continue
        start = 0
        quoted = bool(closing)
        for match in _PUNCT.finditer(line):
            mark, index = match[0], match.start()
            if (
                mark in "'’"
                and index
                and line[index - 1].isalpha()
                and (mark != closing or (index + 1 < len(line) and line[index + 1].isalpha()))
            ):
                continue  # possessive or a name such as O'Dell
            if not closing and mark == "“" and _NAMED_CATEGORY.match(line, index):
                continue  # a category name cannot itself contain a statement
            if closing and mark == closing:
                closing = ""
            elif mark in _QUOTES:
                quoted = True
                if not closing:
                    closing = _QUOTES[mark]
            elif mark in "。！？!?；;.":
                if index > start and not quoted and mark not in "?？":
                    yield base + start, line[start:index]
                start = index + 1
                quoted = bool(closing)
        if not quoted and start < len(line):
            yield base + start, line[start:]


def _aliases(groups: dict[str, str]) -> dict[str, str]:
    return {word: predicate for predicate, words in groups.items() for word in words.split("|")}


_ROLES = _aliases(
    {
        "父亲": "父亲|父親|父|father",
        "母亲": "母亲|母親|母|mother",
        "儿子": "儿子|兒子|子|长子|長子|次子|幼子|独子|獨子|私生子|son",
        "女儿": "女儿|女兒|女|长女|長女|次女|幼女|独女|獨女|私生女|daughter",
        "配偶": "妻子|妻|丈夫|配偶|夫人|wife|husband|spouse",
        "兄弟": "兄长|兄長|哥哥|弟弟|兄|弟|brother",
        "姐妹": "姐姐|妹妹|姐|妹|sister",
        "驻地": "居城|家堡|族堡|城堡|驻地|駐地|驻所|seat|stronghold|castle",
        "封地": "封地|领地|領地|fief|domain",
        "持有": "佩剑|佩劍|武器|宝剑|寶劍|sword|weapon",
        "成员": "成员|成員|一员|一員|member",
        "族长": "族长|族長|家主|head",
        "分支": "分支|branch",
        "封臣": "封臣|vassal",
        "节日": "节日|節日|传统节日|傳統節日",
        "习俗": "习俗|習俗|传统习俗|傳統習俗",
    }
)
_VERBS = _aliases(
    {
        "出身于": "出身于|出身於|出自|来自|來自|was born into|comes from|hails from",
        "出生于": "出生于|出生於|生于|生於|was born in|was born at",
        "发生于": "发生于|發生於|发生在|發生在|爆发于|爆發於|took place at|took place in|occurred in",
        "统治": "统治|統治|统治着|統治著|rules|ruled",
        "隶属于": "隶属于|隸屬於|隶属|隸屬|belongs to",
        "效忠": "效忠于|效忠於|效忠|宣誓效忠|is sworn to|was sworn to|swore allegiance to|serves",
        "位于": "位于|位於|坐落在|坐落于|坐落於|地处|地處|lies in|is located in|is situated in|stands in",
        "驻地": "驻扎在|駐紮在|is based in|is based at",
        "参与": "参与|參與|参加|參加|fought in|participated in|took part in",
        "阵亡于": "战死于|戰死於|阵亡于|陣亡於|fell in|died fighting in",
        "起源于": "起源于|起源於|发源于|發源於|originated in|originated at",
        "信奉": "信奉|信仰|worships|worshipped|practices|practises",
        "持有": "持有|佩戴|佩带|佩帶|手持|挥舞|揮舞|wields|wielded|carries|owns",
        "配偶": "嫁给|嫁給|迎娶|娶|married|is married to|was married to",
        "结盟": "is allied with|was allied with|allied with",
        "敌对": "is at war with|was at war with|is hostile to",
    }
)
_PAIRS = _aliases(
    {
        "配偶": "结婚|結婚|成婚",
        "联姻": "联姻|聯姻",
        "结盟": "结盟|結盟",
        "敌对": "敌对|敵對|为敌|為敵|世代为敌|世代為敵|交战|交戰",
    }
)


def _options(aliases: dict[str, str], *, english: bool = False) -> str:
    return "|".join(sorted((s for s in aliases if s.isascii() == english), key=len, reverse=True))


_ZH = r"([\u3400-\u9fff·•・]{2,32}?)"
_WORD = r"[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ’'-]{1,30}"
_EN = rf"({_WORD}(?: (?:of (?:the )?|the |de |van |von )?{_WORD}){{0,6}})"
_ROLE = rf"({_options(_ROLES)})"
_EN_ROLE = rf"(?i:(?:(?:eldest|youngest|only|first|second|ancestral|older|younger) )?({_options(_ROLES, english=True)}))"
_POSSESSIVE = re.compile(rf"{_ZH}(?:的|之){_ROLE}(?:是|为|為|叫|名为|名為){_ZH}")
_ROLE_OF = re.compile(
    rf"{_ZH}(?:是|乃|为|為){_ZH}(?:的|之)(?:一[名位个個]|第[一二三四五六七八九十]+)?"
    rf"(?:女性|男性)?{_ROLE}(?:和继承人|和繼承人)?"
)
_PAIR = re.compile(rf"{_ZH}(?:与|與|和|同){_ZH}({_options(_PAIRS)})")
_IN_BATTLE = re.compile(rf"{_ZH}在{_ZH}中(阵亡|陣亡|战死|戰死|作战|作戰)")
_ACTION = re.compile(rf"{_ZH}(?:曾)?({_options(_VERBS)})(?:了|过|過)?{_ZH}")
_EN_POSSESSIVE = re.compile(rf"{_EN}['’]s {_EN_ROLE} (?:is|was) {_EN}")
_EN_ROLE_OF = re.compile(rf"{_EN} (?:is|was) (?:(?:a|an|the) )?{_EN_ROLE} of (?:the )?{_EN}")
_CHILD_OF = re.compile(rf"{_ZH}是{_ZH}(?:和|与|與){_ZH}(?:的|之){_ROLE}")
_EN_CHILD_OF = re.compile(rf"{_EN} (?:is|was) the {_EN_ROLE} of {_EN} and {_EN}")
_EN_ACTION = re.compile(
    rf"{_EN} ({_options(_VERBS, english=True)}) (?:the )?(?:sword |blade |weapon )?{_EN}"
)
_PREFIX = re.compile(r"^(?:The |Sir |Ser |Lady |Lord |King |Queen |Prince |Princess )")
_TITLE = re.compile(
    r"(?<=[\u3400-\u9fff]{2})(?:爵士|伯爵|公爵|侯爵|男爵|子爵|夫人|国王|王子|公主|亲王)$"
)


def _label(raw: str) -> str:
    return _TITLE.sub("", _PREFIX.sub("", raw))


def _role(holder: str, role: str, member: str) -> tuple[str, str, str]:
    predicate = _ROLES[role.casefold()]
    if predicate == "成员":
        return member, "隶属于", holder
    return holder, predicate, member


def _triple(clause: str) -> tuple[str, str, str] | None:
    if clause[0].isupper():
        if m := _EN_POSSESSIVE.fullmatch(clause):
            return _role(*m.groups())
        if m := _EN_ROLE_OF.fullmatch(clause):
            return _role(m[3], m[2], m[1])
        if m := _EN_ACTION.fullmatch(clause):
            return m[1], _VERBS[m[2]], m[3]
    elif "\u3400" <= clause[0] <= "\u9fff":
        if "的" in clause or "之" in clause:
            if m := _POSSESSIVE.fullmatch(clause):
                return _role(*m.groups())
            if m := _ROLE_OF.fullmatch(clause):
                return _role(m[2], m[3], m[1])
        if clause.endswith(("婚", "盟", "姻", "敌", "敵", "战", "戰")) and (
            m := _PAIR.fullmatch(clause)
        ):
            return m[1], _PAIRS[m[3]], m[2]
        if "中" in clause and (m := _IN_BATTLE.fullmatch(clause)):
            return m[1], "参与" if m[3] in ("作战", "作戰") else "阵亡于", m[2]
        if _ZH_VERB.search(clause) and (m := _ACTION.fullmatch(clause)):
            return m[1], _VERBS[m[2]], m[3]
    return None


# Isolate only name annotations. The parser never constructs a normalized
# endpoint that isn't also a verbatim span of the original evidence.
_ANNOTATION = re.compile(r"〔S\d{1,2}E\d{1,3}〕|[（(][A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ ’'-]{1,74}[)）]")
_ZH_VERB = re.compile(r"[身生来來属屬忠位落处處驻駐参參死起源信持佩挥揮嫁娶爆治]|出自")
_HOUSE = r"([\u3400-\u9fff·]{1,22}?家族)"
_HOUSE_AT = re.compile(
    rf"(?:{_ZH}的)?{_HOUSE}是(?:一[个支])?(?:来自)?{_ZH}的(?:一[个支])?"
    r"((?:主要|统治|統治|有产骑士|骑士|奴隶主|小)?(?:贵族|貴族)?家族)(?:之一)?"
)
_HOUSE_FROM = re.compile(rf"{_ZH}的{_HOUSE}是")
_FROM = re.compile(
    rf"{_ZH}是(?:一[个位名])?来自{_HOUSE}(?:的(?:一[位名])?(?:骑士|贵族女性|成员|贵族|侍从))?"
)
_HEIRLOOM = re.compile(
    rf"{_ZH}是{_HOUSE}(?:祖传的|的祖传|祖傳的|的祖傳)"
    r"(?:[\u3400-\u9fff]{1,8}?(?:打造的|制成的|打造而成的)?)?"
    r"(长剑|巨剑|大剑|宝剑|双手剑|佩剑|剑|劍|战斧|长刀|王冠|权杖|盾牌|城堡|家堡|居城)(?:和[\u3400-\u9fff]{2,16}的中心)?"
)
_PLACE_IN = re.compile(
    rf"{_ZH}是(?:一[个位座条处])?(?:位于|坐落于)?{_ZH}的(?:一[个座条处])?"
    r"(?:城堡|城市|城镇|村庄|港口|要塞|岛屿|河流|地点|首府)"
)
_EN_HOUSE_AT = re.compile(
    rf"(House {_WORD}(?: {_WORD}){{0,2}}) of {_EN} (?:is|was) "
    r"(?:one of the (?:Great|noble|major) [Hh]ouses|a (?:Great|noble|major) [Hh]ouse)\b"
)
_EN_SEAT = re.compile(
    rf"{_EN} (?:is|was) the (?:capital of [A-Za-z ]{{2,52}} and the )?"
    rf"(?:ancestral castle and )?seat(?: of power| and the ancestral home)? of (?:the royal )?"
    rf"(House {_WORD}(?: {_WORD}){{0,2}})(?=$| and )"
)
_SEAT_AFTER = re.compile(
    r"[,，]\s*(?:其|家族的?)(?:居城|家堡|驻地|族堡)(?:是|为|在)" + _ZH + r"(?=$|[,，])"
)
_ORIGIN_AFTER = re.compile(r"[,，]\s*(?:来自|出身于|出自)" + _HOUSE + r"(?=$|[,，])")
_RULED = re.compile(
    rf"{_ZH}(?:历来|一直|长期|世代)?由(?:[\u3400-\u9fff]{{2,12}}的)?{_HOUSE}(?:统治|統治)"
)
_RULER = re.compile(rf"{_ZH}的(?:统治|統治)家族是{_HOUSE}")
_EVENT = re.compile(
    rf"{_ZH}是(?:发生在|发生于|發生於)?{_ZH}(?:期间|中)的(?:一场|一次)?(?:战役|戰役|战斗|冲突)"
)
_BATTLE_AT = re.compile(rf"{_ZH}在{_ZH}(?:爆发|爆發|打响|发生|發生)")
_LANGUAGE = re.compile(rf"{_ZH}(?:使用|讲|講)([\u3400-\u9fff]{{1,20}}[语語])")


def _statements(clause: str) -> Iterator[tuple[str, str, str]]:
    """Match explicit encyclopedia introductions as well as short prose."""
    if "治" in clause and ((m := _RULED.fullmatch(clause)) or (m := _RULER.fullmatch(clause))):
        yield m[2], "统治", m[1]
        return
    if clause.endswith(("役", "斗", "突")) and (m := _EVENT.fullmatch(clause)):
        yield m[1], "属于", m[2]
        return
    if clause.endswith(("发", "發", "响", "生")) and (m := _BATTLE_AT.fullmatch(clause)):
        yield m[1], "发生于", m[2]
        return
    if clause.endswith(("语", "語")) and (m := _LANGUAGE.fullmatch(clause)):
        yield m[1], "使用", m[2]
        return
    if " and " in clause or "和" in clause or "与" in clause or "與" in clause:
        if m := _CHILD_OF.fullmatch(clause):
            first, second, role = m[2], m[3], m[4]
        elif m := _EN_CHILD_OF.fullmatch(clause):
            first, second, role = m[3], m[4], m[2]
        else:
            role = ""
        if role and _ROLES[role.casefold()] in ("儿子", "女儿"):
            yield _role(first, role, m[1])
            yield _role(second, role, m[1])
            return
    if "House " in clause:
        if m := _EN_HOUSE_AT.match(clause):
            yield m[1], "来自", m[2]
            return
        if m := _EN_SEAT.match(clause):
            yield m[2], "驻地", m[1]
            return
    if "家族" in clause and "是" in clause:
        if m := _HOUSE_AT.fullmatch(clause):
            if m[1]:
                yield m[2], "来自", m[1]
            yield m[2], "统治" if m[4].startswith(("统治", "統治")) else "来自", m[3]
            return
        if m := _HOUSE_FROM.match(clause):
            yield m[2], "来自", m[1]
            return
        if m := _FROM.fullmatch(clause):
            yield m[1], "出身于", m[2]
            return
        if m := _HEIRLOOM.fullmatch(clause):
            yield m[2], "驻地" if m[3] in ("城堡", "家堡", "居城") else "祖传器物", m[1]
            return
    if "是" in clause and "的" in clause and (m := _PLACE_IN.fullmatch(clause)):
        yield m[1], "位于", m[2]
        return
    if triple := _triple(clause):
        subject, predicate, target = triple
        if predicate == "出身于" and classify_label(subject) == "house":
            predicate = "来自"
        yield subject, predicate, target


_ACTOR = ("person", "house", "group")
_AREA = ("place", "region")
_AFFILIATION = ("house", "group")
# Strongly typed endpoints prevent accepting e.g. a place as someone's parent.
_TYPES = {
    "来自": (("house",), _AREA),
    "统治": (("house",), _AREA),
    "发生于": (("event",), _AREA),
    "属于": (("event",), ("event",)),
    "习俗": (("culture", "group", "house"), ("culture",)),
    "节日": (("culture", "group", "house"), ("culture",)),
    "使用": (("group", "house"), ("culture",)),
    "祖传器物": (("house",), ("object",)),
    "族长": (_AFFILIATION, ("person",)),
    "分支": (_AFFILIATION, _AFFILIATION),
    "封臣": (_ACTOR, _ACTOR),
    "出身于": (("person",), _AFFILIATION + _AREA),
    "出生于": (("person",), _AREA),
    "隶属于": (("person", "group"), _AFFILIATION),
    "效忠": (_ACTOR, _ACTOR),
    "位于": (_AREA, _AREA),
    "驻地": (_AFFILIATION, _AREA),
    "封地": (_AFFILIATION, _AREA),
    "参与": (_ACTOR, ("event",)),
    "阵亡于": (("person",), ("event",)),
    "起源于": (("culture",), _AREA),
    "信奉": (_ACTOR, ("culture",)),
    "持有": (_ACTOR, ("object",)),
    "联姻": (("house",), ("house",)),
    "结盟": (_ACTOR, _ACTOR),
    "敌对": (_ACTOR, _ACTOR),
}
_PEOPLE = (("person",), ("person",))
_SKIP = set(
    "我 你 他 她 它 我们 他们 她们 自己 两人 双方 此人 对方 前者 后者 有人 人们 "
    "父亲 母亲 妻子 丈夫 儿子 女儿 兄弟 姐妹 领主 国王 骑士 家族 城堡 这里 当地 此地 "
    "一个 一位 重要 观点 异议 责任 权利 意见 何人 何处 何地 什么 人物 谁人 "
    "目前 最终 基地 原来 上面 下面 原先 当时 重新 之前 当地 岛上 最小 最后 尤其 最初 如今 腰间 期间 "
    "一些 并称 一起 已经 之后 兄弟们 她们 两人 都成 现在 男爵 伯爵 公爵 爵士 国王 亲王 公主 王子 "
    "刚好 目前 同时 正式 惯用 要么 其余 长剑 战斧 床伴 常常 都是 也是 的确 高墙 城墙 一直 "
    "封地 家族封地 家堡 族堡 地区 首都 领地 统治者 统治家族 大王 女王 旧城 人类 部分 主要 长弓 "
    "前期 中期 晚期 后期 分别 小镇 河畔 城里 海岸 宏伟 神殿 王城 队伍 大军 "
    "he she it they we you him her his them their this that there who everyone someone "
    "house family father mother king lord lady prince queen".split()
)
_NOT_NAME = re.compile(
    r"的|或|以及|与|與|还是|還是|并且|而且|和|被|曾经|想要|将|將|已经|已經|准备|"
    r"真正|最后|最终|同意|答应|继续|一把|一柄|一名|一位|一只|一个|一系列|领军|交涉|改为|得知|提到了|"
    r"他|她|它|自己|之前|之后|期间|时期|历史上|后来|最初|一直|原本|首次|第一批|同時|宣誓|"
    r"出生于|位于|效忠|来自|统治|跟随|带领|曾经|已经|支持|提出|加入|之[父母子女]|有传|是|又称|也叫|"
    r"旧译|临近|靠近|邻近|领内|麾下|世纪|征服后|半叶|贵族家族|家族.+家族|旁边|以前|最高|最大|"
    r"率领|通过|召集|随后|向其|各个|发生在|发生于|代言人|[一二三四五六七八九十几多两数][座个名位条场处]|"
    r"最富|富有|第.任|人称|只能|现任|原来|王室.+家族|转而|允许|骑士团中|"
    r"^(?:而|但|一些|一名|一位|一座|一种|一个|其|该|这|那|如今|后来|关于|据|據|有些|许多|各种|"
    r"他|她|它|你|我|自己|当|以|为|令|使|派|随|从|虽然|由于|最|接着|两人|双方|都|前往|在|尽管|"
    r"并|于|由|向|有|直到|另|之前|随后|因此|后来|也|同时|人称|称|正是|原是|先后|旧时|揭示|发现|开始|"
    r"此|座|作|者|该役|国王|某|据传|另一|古代|历代|游戏中|统治时|正值)|"
    r"^(?:(?:King|Queen|Lady|Lord|Prince) of |(?:Her|His|Their|Another|My|This|That|Some) )|"
    r"(?:应该|应当|正在|随后|之后|之前|期间|以[东西南北]|[东西南北中]部|上面|下面|之间|附近|原本|"
    r"边缘|中心|左右|已久|骑士|称为|战中|前者|后者|附近|之中|曾|仍|也|则|却|已|在|才|时|后|"
    r"所|应|應|想|拟|擬|要|改|就|本|再|还|正|上|都|成|又|边|旁|中|了|们|其|于|作)$"
)
_CLAUSE = re.compile(r"[^，,]+(?:[，,]\s*是[^，,]*)?")
_RELATIVE_PLACE = re.compile(
    r"[东西南北](?:侧|岸|端|处|面|方|缘|海岸)$|[东西][南北]$|"
    r"(?:城|堡|岛|镇|郡|港)外$|(?:内|沿岸|河畔|四周|周围|上游|下游|年|年前|初期|末期)$"
)
_DATE = re.compile(
    r"[一二三四五六七八九十正腊]{1,3}月(?:初|中|末)?|[春夏秋冬][季天初末]|"
    r"[早初暮盛晚深寒][春夏秋冬]|凌晨|黄昏|傍晚|上午|下午|清晨|午夜|黎明|夜晚|"
    r"(?:(?:Early|Late|Mid) )?(?:January|February|March|April|May|June|July|August|"
    r"September|October|November|December|Spring|Summer|Autumn|Fall|Winter)",
    re.I,
)
_CUE = re.compile(
    r"[是乃为為身出生来來属屬忠位落处處驻駐参參阵陣死起源信持佩挥揮嫁娶与與同和在叫爆治语語]| [a-z]"
)


def _kind(
    label: str, allowed: tuple[str, ...], known: dict[str, str], *, explicit=False, strict=False
) -> str | None:
    key = label.casefold()
    if not 2 <= len(label) <= 108 or key in _SKIP or _NOT_NAME.search(label):
        return None
    if allowed == _AREA and (_RELATIVE_PLACE.search(label) or _DATE.fullmatch(label)):
        return None
    if "group" in allowed and 2 < len(label) <= 6 and label.endswith("人"):
        return "group"
    actual = known.get(key)
    if not actual or actual == "topic":
        actual = classify_label(label)
    if actual in allowed:
        return actual
    if explicit and allowed == _AREA and actual == "person" and label[0].isupper():
        # An unmarked two-word English place looks like a personal name.
        return "place"
    if strict or actual != "topic":
        return None
    # Unknown short names are useful inside a strict kinship or location
    # construction. An arbitrary noun after "参与" needn't be a named event.
    if "event" in allowed or "house" == allowed[0]:
        return None
    if not explicit and not label[0].isupper() and key not in known:
        if len(label) > 5 or allowed[0] in {"object", "culture"}:
            return None
    return allowed[0]


def _facts(sentence: str, known: dict[str, str]):
    for match in _CLAUSE.finditer(sentence):
        original = match[0].strip()
        if not 5 <= len(original) <= _MAX_CLAUSE:
            continue
        clause = _ANNOTATION.sub("", original)
        if not clause:
            continue
        if "是" in clause:
            clause = re.sub(r"\s*[,，]?\s*是", "是", clause)
        start = match.start() + len(match[0]) - len(match[0].lstrip())
        end = start + len(original)
        for source, predicate, target in _statements(clause):
            left, right = _label(source), _label(target)
            if left not in original or right not in original or left.casefold() == right.casefold():
                continue
            source_types, target_types = _TYPES.get(predicate, _PEOPLE)
            left_kind = _kind(left, source_types, known)
            named_weapon = predicate == "持有" and ("佩剑" in clause or "佩劍" in clause)
            # Dates, durations and unmarked descriptions also follow these
            # verbs. Only recognize a known or morphologically marked place.
            right_kind = _kind(
                right,
                target_types,
                known,
                explicit=predicate in ("来自", "祖传器物") or named_weapon,
                strict=predicate in ("发生于", "统治", "位于"),
            )
            if not left_kind or not right_kind:
                continue
            yield left, predicate, right, left_kind, right_kind, start, end
            # Only two narrowly scoped continuations may reuse an explicit
            # grammatical subject. No subject survives the sentence boundary.
            if predicate in ("统治", "来自") and (m := _SEAT_AFTER.match(sentence, match.end())):
                if end < m.end() <= start + _MAX_CLAUSE and (kind := _kind(m[1], _AREA, known)):
                    yield left, "驻地", m[1], left_kind, kind, start, m.end()
            if (
                predicate in ("儿子", "女儿")
                and clause.startswith(right)
                and (m := _ORIGIN_AFTER.match(sentence, match.end()))
            ):
                if end < m.end() <= start + _MAX_CLAUSE and _kind(m[1], ("house",), known):
                    yield right, "出身于", m[1], right_kind, "house", start, m.end()


def extract_relations(title: str, text: str, terms: list[dict]) -> list[dict]:
    """Return at most 40 distinct directed facts, ordered by first evidence."""
    known = {t["label"].casefold(): t["kind"] for t in terms}
    if title:
        known.setdefault(title.partition("〔")[0].strip().casefold(), "topic")
    results = []
    seen = set()
    for base, sentence in _sentences(text):
        if not _CUE.search(sentence) or sentence.lstrip().startswith((">", "#")):
            continue
        checked = False
        for left, predicate, right, left_kind, right_kind, start, end in _facts(sentence, known):
            edge = (left.casefold(), predicate, right.casefold())
            if edge in seen:
                continue
            if not checked and _UNCERTAIN.search(sentence):
                break
            checked = True
            results.append(
                {
                    "left": left,
                    "right": right,
                    "left_kind": left_kind,
                    "right_kind": right_kind,
                    "predicate": predicate,
                    "start": base + start,
                    "end": base + end,
                }
            )
            seen.add(edge)
            if len(results) >= _MAX_RELATIONS:
                return results
    return results
