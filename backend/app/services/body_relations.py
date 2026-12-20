"""Conservative, offline relation extraction from explicit bilingual statements.

A role points from the referent to the person or object filling it. For
example, 'A is B's son' gives (B, 儿子, A). It says nothing about B's sex.
Evidence spans always refer to unmodified Python string offsets in the body.
"""

import re
from collections.abc import Iterator

from app.services.body_battle_leads import battle_location
from app.services.body_biography_leads import biography_claim
from app.services.body_conflicts import collective_actor, conflict_claim
from app.services.body_held_item import held_item, holding_stem
from app.services.body_heraldry import heraldry
from app.services.body_projects import project_claim
from app.services.body_house_leads import lead_declarations
from app.services.body_inhabitants import is_resident_subject, resident_faith
from app.services.body_item_use import EN_IMPACT, ZH_IMPACT, named_item_use
from app.services.body_named_roles import household_claim
from app.services.body_terms import GENERIC_PLACES, classify_label, same_spelling, valid_house

_MAX_RELATIONS = 40
_MAX_CLAUSE = 200
_PUNCT = re.compile(r"""[。！？!?；;.\r\n"“”「」『』‘’']""")
_QUOTES = {'"': '"', "'": "'", "“": "”", "‘": "’", "「": "」", "『": "』"}
_NAMED_CATEGORY = re.compile(r"“[\u3400-\u9fff]{1,6}家族”")
_NICKNAME = re.compile(r"[,，]\s*(?:昵称|綽號|绰号|暱稱)“[\u3400-\u9fff]{1,8}”(?=\s*[,，]\s*是)")
_SPECULATIVE_HEADING = re.compile(
    r"(?:^|[（(【〔\[])\s*(?:[^()（）【】〔〕\[\]\n]{1,8}[与和/])?"
    r"(?:假说|假說|推测|推測|猜想|计划稿|計劃稿|(?:早期)?草稿|初稿|(?:early )?draft|theor(?:y|ies)|speculation)"
    r"(?=\s*(?:$|[:：·）)】〕\]]))",
    re.I,
)
_UNCERTAIN = re.compile(
    r"初稿|草稿|旧稿|原稿|手稿|假定|假想|早期设定|(?:另一|某)(?:个)?版本|曾计划|即将(?![\u3400-\u9fff]{2,7}之际[，,])|尚待|(?:^|[，,])\s*若|"
    r"不|没|沒|未|非|无证|無證|无从|無從|否[认認]|谎|謊|谣|謠|[传傳][闻聞言]|"
    r"[相深坚堅确確]信|以[为為]|[猜推][测測]|[推臆][断斷]|猜想|否定|[提建拟擬商][议議]|提倡|"
    r"主[张張]|[预預][期计計]|[请請]求|[声聲]言|[称稱拟擬](?=[\u3400-\u9fff]{1,12}家族)|"
    r"[据據][称稱传傳悉信]|说|說|[自声聲宣号號假佯伪偽指][称稱]|听闻|聽聞|流传|流傳|"
    r"(?:[称稱]|提出|要求|命令|支持|拜[访訪]|反[对對]|宣布|邀[请請])\s*[,，:：]|"
    r"有人|写道|寫道|道[，,]|表示|提到|有传|有傳|认为(?!是[\u3400-\u9fff]{2,12}的(?:首府|都城|首都)(?:[，,]|$))|"
    r"認為|记载|記載|疑|冒充|冒名|假扮|假冒|假装|假意|伪造|造假|[误誤][传傳认認]|拒[绝絕]|希望|[试試][图圖]|允许|同意|"
    r"伪装|偽裝|虚构|虚假|争议|爭議|待[考定查]|成谜|成謎|真伪|真偽|有望|愿意|願意|"
    r"可能|或许|或許|也许|也許|似乎|大概|如果|假如|假[设設]|据载|据记载|是否|吗|嗎|"
    r"将要|將要|打算|[计計][划劃畫]|准备|準備|[应應][该該当當]|本应|本應|尚无|尚無|"
    r"\b(?:drafts?|unpublished|unverified|outline|hypothetical|alternate|retconn?ed|"
    r"(?:early|earlier|initial|original|previous|another) versions?|"
    r"not|never|no|cannot|rumou?rs?|reported(?:ly)?|alleged(?:ly)?|disputed|"
    r"claims?|claimed|denied|denies|according to|said|says?|told|legend|states?|stated|informs?|reports?|"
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
        # Skip a strictly delimited nickname aside, preserving source positions.
        # Never treat the nickname itself as a second usable name.
        if "“" in line:
            line = _NICKNAME.sub(lambda m: " " * len(m[0]), line)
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
        "子女": "孩子|child",
        "配偶": "妻子|妻|丈夫|配偶|夫人|wife|husband|spouse",
        "兄弟": "兄长|兄長|哥哥|弟弟|兄|弟|brother",
        "姐妹": "姐姐|妹妹|姐|妹|sister",
        "驻地": "居城|家堡|族堡|城堡|家族城堡|驻地|駐地|驻所|seat|stronghold|castle",
        "封地": "封地|领地|領地|fief|domain",
        "持有": "佩剑|佩劍|武器|宝剑|寶劍|sword|weapon",
        "成员": "成员|成員|一员|一員|member",
        "族长": "族长|族長|家主|head",
        "分支": "分支|旁支|支系|branch",
        "封臣": "封臣|vassal",
        "节日": "节日|節日|传统节日|傳統節日",
        "习俗": "习俗|習俗|传统习俗|傳統習俗",
    }
)
_VERBS = _aliases(
    {
        "出身于": "出身于|出身於|出自|来自于|来自|來自|was born into|comes from|hails from",
        "出生于": "出生于|出生於|生于|生於|was born in|was born at",
        "发生于": "发生于|發生於|发生在|發生在|爆发于|爆發於|took place at|took place in|occurred in",
        "统治": "统治|統治|统治着|統治著|rules",
        "曾统治": "ruled|formerly ruled|once ruled",
        "隶属于": "隶属于|隸屬於|隶属|隸屬|belongs to",
        "效忠": "效忠于|效忠於|效忠|宣誓效忠|is sworn to|was sworn to|swore allegiance to|serves",
        "位于": "位于|位於|坐落在|坐落于|坐落於|地处|地處|lies in|is located in|is situated in|stands in",
        "驻地": "驻扎在|駐紮在|is based in|is based at",
        "参与": "参与|參與|参加|參加|fights in|fought in|participates in|participated in|takes part in|took part in",
        "加入": "加入|joined|joins",
        "选择加入": "选择加入|選擇加入|chose to join",
        "抵达": "抵达|抵達|到达|到達|arrived at|arrived in|arrives at|arrives in|reaches",
        "返回": "返回|回到|returned to|returns to|arrives back in|arrives back at",
        "前往": "travels to|sails to|rides to|journeys to",
        "成长于": "成长于|grew up in|was raised at|was raised in",
        "收养": "收养|收養|adopted",
        "离开": "离开|離開|departed from|departs from|leaves",
        "阵亡于": "战死于|戰死於|阵亡于|陣亡於|fell in|died fighting in",
        "起源于": "起源于|起源於|发源于|發源於|originated in|originated at",
        "信奉": "信奉|信仰|worships|worshipped|practices|practises",
        "持有": "持有|佩戴|佩带|佩帶|手持|挥舞|揮舞|wields|wielded|carries|owns",
        "配偶": "嫁给|嫁給|迎娶|娶|married|is married to|was married to",
        "结盟": "is allied with|was allied with|allied with",
        "会面": "meets with|met with",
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
_EN_NAME = rf"{_WORD}(?: (?:of (?:the )?|the |de |van |von |I )?{_WORD}){{0,6}}"
_EN = rf"({_EN_NAME})"
_ROLE = rf"({_options(_ROLES)})"
_EN_ROLE = rf"(?i:(?:(?:eldest|youngest|only|first|second|firstborn|ancestral|older|elder|younger) )?({_options(_ROLES, english=True)}))"
_POSSESSIVE = re.compile(rf"{_ZH}(?:的|之){_ROLE}(?:是|为|為|叫|名为|名為){_ZH}")
_LOCATED_SEAT = re.compile(rf"{_ZH}的[驻駐]地在{_ZH}")
_NUM = r"(?:一[名位个個]|第[一二三四五六七八九十]{1,3}[个個位]?)?"
_ROLE_OF = re.compile(
    rf"{_ZH}(?:是|乃|为|為){_ZH}(?:的|之){_NUM}"
    rf"(?:女性|男性)?{_ROLE}(?:和继承人|和繼承人)?"
)
_PAIR = re.compile(rf"{_ZH}(?:与|與|和|同){_ZH}({_options(_PAIRS)})")
_IN_BATTLE = re.compile(rf"{_ZH}在{_ZH}中(阵亡|陣亡|战死|戰死|作战|作戰)")
_ACTION = re.compile(
    rf"{_ZH}(?:曾)?(?:(?:率军|率軍|安全|顺利|平安)(?=返回|回到|到达|抵达|抵達))?"
    rf"({_options(_VERBS)})(?:了|过|過)?{_ZH}"
)
_EN_POSSESSIVE = re.compile(rf"{_EN}['’]s {_EN_ROLE} (?:is|was) {_EN}")
_EN_ROLE_OF = re.compile(rf"{_EN} (?:is|was) (?:(?:a|an|the) )?{_EN_ROLE} of (?:the )?{_EN}")
_CHILD_OF = re.compile(rf"{_ZH}是{_ZH}(?:和|与|與){_ZH}(?:的|之){_NUM}{_ROLE}")
_EN_CHILD_OF = re.compile(
    rf"{_EN} (?:is|was) the {_EN_ROLE} of {_EN} and (?:(?:his wife|her husband) )?{_EN}"
)
_EN_ACTION = re.compile(
    rf"{_EN} ({_options(_VERBS, english=True)}) (?:the )?(?:sword |blade |weapon )?{_EN}"
)
_EN_MEMBER = re.compile(
    rf"{_EN} (is|was) (?:a |the )?((?:sworn )?member|sworn brother|commander|captain|Lord Commander)"
    rf" of (?:the )?{_EN}"
)
_EN_MEMBER_WHO = re.compile(
    rf"({_WORD}(?: {_WORD}){{0,2}} (?:[IVX]{{1,6}} )?{_WORD}) was a member of "
    rf"(House {_WORD}(?: {_WORD})?) who (?:ruled|governed|served|fought|lived|died|became) [^,]{{2,96}}"
)
_EN_BELIEF = re.compile(
    rf"{_EN} (?:follows|worships?|practices) the (Faith of (?:the )?{_EN_NAME}|(?:old|new) gods)"
)
_EN_JOURNEY = re.compile(
    rf"{_EN} (arrives at|arrives in|returns to|travels to|sails to|rides to) (?:the )?{_EN}"
    r" (?:with|on|after|aboard|accompanied by|and (?:reunites|finds|meets|sees|heads)) .+"
)
_EN_JOINS = re.compile(
    rf"{_EN} joins (?:the )?{_EN} and is (?:later )?(?:elected|appointed|named) .+"
)
_PREFIX = re.compile(
    r"^(?:The |Sir |Ser |Lady |Lord Commander |Commander |Captain |Lord |King |"
    r"(?:Queen|Prince) Consort |Queen |(?:Crown )?Prince |Princess |"
    r"(?:Duke|Duchess|Baron|Baroness|Viscount|Viscountess|Count|Countess|Earl|Marquess|Marchioness) "
    rf"(?={_WORD} (?:I )?{_WORD}))"
)
_TITLE = re.compile(
    r"(?<=[\u3400-\u9fff·•・][\u3400-\u9fff])(?:爵士|伯爵|公爵|侯爵|男爵|子爵|夫人|[国國]王|"
    r"女王|王后|王妃|王子|公主|[亲親]王)$"
)
_TITLED_PERSON = re.compile(
    r"^(?:[\u3400-\u9fff]{2,12}(?:家族|城|堡|湾|岛|港|郡)(?:的)?"
    r"(?:领主|家主|族长|伯爵|公爵|侯爵|亲王)|父亲|母亲|前国王|国王|领主)"
    r"(?=[\u3400-\u9fff]{1,6}[·•・])"
)


def _label(raw: str) -> str:
    name = _TITLE.sub("", _PREFIX.sub("", raw))
    return _TITLED_PERSON.sub("", name)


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
            # Only the whole-sentence heirloom reader may award this role.
            # Dropping "ancestral" (or the past tense) would imply possession.
            if " ancestral " in clause.casefold() and _ROLES[m[2].casefold()] == "持有":
                return None
            return _role(m[3], m[2], m[1])
        if m := _EN_ACTION.fullmatch(clause):
            return m[1], _VERBS[m[2]], m[3]
    elif "\u3400" <= clause[0] <= "\u9fff":
        if "的" in clause or "之" in clause:
            if m := _POSSESSIVE.fullmatch(clause):
                return _role(*m.groups())
            if (m := _LOCATED_SEAT.fullmatch(clause)) and valid_house(m[1]):
                return m[1], "驻地", m[2]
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
_ZH_VERB = re.compile(
    r"[身生来來属屬忠位落处處驻駐参參死起源信持佩挥揮嫁娶爆治抵返离離养養]|出自|成长于|加入|回到|到[達达]"
)
_HOUSE = r"([\u3400-\u9fff·]{1,22}?家族)"
_QUALIFIED = r"(?:(?:(?!的)[\u3400-\u9fff]){2,10}的)?(?!贵族)(?:(?!的)[\u3400-\u9fff]){1,10}家族"
_ACTION_HOUSE = rf"((?![及了拟擬]){_QUALIFIED})"
_UNITED = re.compile(rf"{_ACTION_HOUSE}[联聯]合了?{_ACTION_HOUSE}")
_DECLARATION = re.compile(rf"{_ACTION_HOUSE}[向对對]{_ACTION_HOUSE}宣[战戰]了?")
_PARENT_HOUSE = rf"({_QUALIFIED})(?:在[\u3400-\u9fff]{{2,10}})?的(?:一个|一支)?(?:皇室|王室|次要)?(?:旁支|支系|分支)"
_BRANCH = re.compile(rf"({_QUALIFIED})是{_PARENT_HOUSE}")
_BRANCH_AFTER = re.compile(rf"[,，]\s*(?:也|亦|他们|它们|该家族|其)?是{_PARENT_HOUSE}(?=$|[,，])")
_CO_TITLE = (
    r"(?:(?:(?![前后後]的|一[名位]|[时時]期|[历歷]史)[\u3400-\u9fff]){1,10}"
    r"(?:(?:城|堡|[岛島]|港|郡)(?:公爵|伯爵|[领領]主)|之王)"
    r"[和与與兼及、])?"
)
_PAST = r"(?:一[名位])?(?:[历歷]史上|昔日|[过過]去|此前)的?(?:一[名位])?"
_PERSON_NOTE = (
    rf"(?:[（(]{_WORD} (?:[IVX]{{1,6}} )?{_WORD} \((?:son|daughter) of {_WORD}"
    rf"(?: (?:[IVX]{{1,6}}|{_WORD}))?\)[)）])?"
)
_HOUSE_POSITION = re.compile(
    rf"{_ZH}{_PERSON_NOTE}(曾[经經]?)?是({_PAST})?{_CO_TITLE}{_HOUSE}的?"
    r"(?:一[名位])?(?:女性|男性)?(?:成[员員]|一[员員]|骑士)"
)
_FIEF_IN = re.compile(rf"{_HOUSE}的(?:封地|领地)(?:位于|坐落于|在){_ZH}")
_OFFICE = re.compile(
    rf"(?:这使得)?{_ZH}(?:出任|担任|成为|被任命为|当选为)了?"
    rf"(?:第[零一二三四五六七八九十百千\d]{{1,8}}任)?{_ZH}的?(?:总司令|首席指挥官|指挥官|队长|军团长)"
)
# Read the time words before the place in a list of titles can absorb them.
_HEAD = re.compile(
    rf"{_ZH}(?:[（(](?:别名|又名)(?:[:：]?[\u3400-\u9fff·•・]{{1,12}})?[)）])?"
    rf"(此前(?:曾[经經]?)?|曾[经經]?)?(?:任|[担擔]任|出任|是)"
    rf"(?:({_PAST})|([当當][时時]的?|[\u3400-\u9fff]{{1,7}}[一二三四五六七八九十]世(?:[统統]治[时時]期|在位期[间間])的)|一[名位])?"
    rf"{_CO_TITLE}{_HOUSE}的?(前任|现任)?(?:一[名位])?(?:女性|男性)?(?:族[长長]|家主)"
)
_HEAD_REVERSE = re.compile(rf"{_HOUSE}的(现任|前任)(?:族长|家主)是{_ZH}")
_EN_HEAD = re.compile(
    rf"{_EN} (was|is|served as) (?:the )?(?:(?:Lord|Lady) of (?:the )?{_EN_NAME} and (?:the )?)?"
    rf"(?:(former|current) )?head of (?:the )?{_EN}"
)
_EN_PAST_HEAD = re.compile(rf"{_EN}['’]s head was {_EN}")
_RAISED = re.compile(rf"{_ZH}由{_ZH}(?:在{_ZH})?(?:抚养|撫養)(长大|長大)?")
_GROW = re.compile(rf"{_ZH}在{_ZH}(?:长大|長大)")
_EN_RAISED = re.compile(rf"{_EN} was raised by {_EN}")
_HOUSE_AT = re.compile(
    rf"(?:{_ZH}的)?{_HOUSE}是(?:一?[个支])?(来自于?|來自)?{_ZH}的(?:一?[个支])?"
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
_CAPITAL = re.compile(rf"{_ZH}(被认为是|曾是|是){_ZH}的(?:首府|首都|都城)")
_CAPITAL_AFTER = re.compile(rf"[,，]\s*(被认为是|曾是|也是){_ZH}的(?:首府|首都|都城)(?=$|[,，])")
_EN_AREA = rf"(?:the )?({_EN_NAME}|north|south|east|west)"
_EN_PLACE = re.compile(
    rf"{_EN} is (?:a|the) (?:(?:small|large|coastal|fortified) )?"
    rf"(?:castle|town|village|city|port|fortress|island) (?:(?:located|situated) )?in {_EN_AREA}"
)
_CAPITAL_VERB = r"(is considered (?:to be )?|is |was )the (?:regional )?capital of "
_EN_CAPITAL = re.compile(rf"{_EN} {_CAPITAL_VERB}{_EN_AREA}(?=$| and the (?:ancestral )?seat )")
_EN_CAPITAL_AFTER = re.compile(rf" and {_CAPITAL_VERB}{_EN_AREA}$")
_EN_HOUSE_AT = re.compile(
    rf"(House {_WORD}(?: {_WORD}){{0,2}}) of {_EN} (?:is|was) "
    r"(?:one of the (?:Great|noble|major) [Hh]ouses|a (?:Great|noble|major) [Hh]ouse)\b"
)
_EN_FEALTY = re.compile(
    rf"(?: (?:of|from) {_EN_AREA})? that holds fealty to (House {_WORD})(?=$| of )"
)
_EN_HOUSE_INTRO = re.compile(rf"(?: (?:of|from) {_EN_AREA})?$")
_EN_REPEAT_SEAT = re.compile(
    rf"\.[ \t]+(?:Their|Its) (?:ancestral )?(?:seat|castle) (is|was) (?:the )?{_EN}"
    r"(?:, [A-Za-z ’'-]+)?\."
)
_EN_SEAT = re.compile(
    rf"{_EN} (is|was) the (?:capital of [A-Za-z ]{{2,52}} and the )?"
    rf"(?:ancestral castle and )?seat(?: of power| and the ancestral home)? of (?:the royal )?"
    rf"(House {_WORD}(?: {_WORD}){{0,2}})(?=$| and )"
)
_SEAT_AFTER = re.compile(
    r"[,，]\s*(?:其|他们的|家族的?)?(?:居城|家堡|驻地|族堡)(?:是|为|在)" + _ZH + r"(?=$|[,，])"
)
_HOUSE_DESCRIPTORS = re.compile(
    r"(?:[,，]\s*(?:[亦也]?是[\u3400-\u9fff]{2,14}的家族(?:之一)?|"
    r"(?:家徽|族徽|封地|领地|辖地|势力|封臣|手下)(?:(?!家族)[\u3400-\u9fff]){1,12})){1,3}"
)
_ORIGIN_AFTER = re.compile(r"[,，]\s*(?:来自|出身于|出自)" + _HOUSE + r"(?=$|[,，])")
_FIEF_AFTER = re.compile(r"[,，]\s*其(?:封地|领地)(?:是|为)" + _ZH + r"(?=$|[,，])")
_PARENT_AFTER = re.compile(
    rf"[,，]\s*{_ZH}(?:的|之){_NUM}(儿子|女儿|次子|长子|次女|长女|孩子)(?=$|[,，])"
)
_RULED = re.compile(
    rf"{_ZH}(?:[数几一二三四五六七八九十百千\d]{{1,8}}年来)?(?:历来|一直|长期|世代)?"
    rf"(曾[经經]?)?由((?:[\u3400-\u9fff]{{2,12}}的)?{_HOUSE})(?:统治|統治)"
)
_ONCE_RULED = re.compile(rf"{_HOUSE}(?:曾[经經]?[统統]治[过過]?|[统統]治[过過]){_ZH}")
_EN_RULED = re.compile(rf"{_EN} (was|were|is|are) (formerly )?ruled by {_EN}")
_RULER = re.compile(rf"{_ZH}的(?:统治|統治)家族是{_HOUSE}")
_EVENT = re.compile(
    rf"{_ZH}是(?:发生在|发生于|發生於)?{_ZH}(?:期间|中)(?:规模最大|最大|最早|最后)?的"
    r"(?:一场|一次)?(?:战役|戰役|战斗|冲突)(?:之一)?"
)
_EN_EVENT = re.compile(
    rf"{_EN} (?:is|was) (?:a |an |the |one of the )(?:(?:first|last|final|early|major|minor|decisive|military) )?"
    rf"(?:battle|engagement|conflict)s? (?:of|in|during) (?:the )?{_EN}"
)
# Bind the location to the named conflict, not an event used as a date.
_EN_CONFLICT = re.compile(
    rf"{_EN} (?:is|was|are|were) (?:a |an |the )?(?:(?:long |short )?series of )?"
    r"(?:battle|conflict|engagement|campaign|war)s? (?:that |which )?"
    rf"(?:took place|occurred|fought)(?: near (?:the )?{_EN_NAME})? (?:in|at|across) {_EN_AREA}"
    r"(?=$| (?:during|before|after|(?:some |many )?years (?:prior to|before|after)) )"
)
_ZH_CONFLICT = re.compile(
    r"([\u3400-\u9fff]{1,14}(?:[-·][\u3400-\u9fff]{1,10})?(?:之战|战争|战役|叛乱|起义|暴动))"
    rf"(?:[（(](?:battle|war|siege) (?:at|in|of) {_EN_NAME}[)）])?"
    rf"(?:是(?:一次|一场|一系列)?)?(?:发生在|发生于|爆发于){_ZH}"
    r"(?:的(?:地方|地区性|大规模|小规模)?(?:战争|战斗|战役|叛乱|起义|冲突|暴动))?"
)
_REGION_FAITH = re.compile(rf"{_ZH}的(?:主要|主流)(?:信仰|宗教)是{_ZH}")
_EN_REGION_FAITH = re.compile(
    rf"{_EN}(?:,|,? is(?: still)?) the (?:dominant|main|predominant|primary) "
    rf"(?:religion|faith) (?:of|in) {_EN_AREA}(?=$|,)"
)
_RESIDENTS = re.compile(
    rf"(大多数|大部分|多数|绝大多数)?{_ZH}的?(居民|百姓|民众|人)(仍然|仍|曾)?"
    rf"(?:信奉|信仰|崇拜){_ZH}"
)
_LOCAL_RELIGION = re.compile(
    rf"(?:^| in |: |(?<=\)) and )(?:the )?{_EN} "
    r"(?:where (most of the |most )?|(?P<aside>\(whose ))(?:inhabitants|population|people|residents) "
    rf"(?:still )?(?:worships?|follows?|holds? to|adheres? to) (?:the )?{_EN}(?(aside)\)|$)"
)
_BATTLE_AT = re.compile(rf"{_ZH}在{_ZH}(?:爆发|爆發|打响|发生|發生)")
_LANGUAGE = re.compile(rf"{_ZH}(?:使用|讲|講)([\u3400-\u9fff]{{1,20}}[语語])")


def _capital_role(verb: str) -> str:
    if verb.startswith(("被认为", "is considered")):
        return "被视为首府"
    return "曾为首府" if verb.strip() in ("曾是", "was") else "作为首府"


def _leadership(clause: str) -> tuple[str, str, str] | None:
    if m := _HEAD.fullmatch(clause):
        member, house, when = m[1], m[5], "曾任" if m[2] or m[3] else m[6]
        if m[4] and when not in ("曾任", "前任"):
            return member, "时任族长", house
    elif m := _HEAD_REVERSE.fullmatch(clause):
        member, house, when = m[3], m[1], m[2]
    elif m := _EN_HEAD.fullmatch(clause):
        member, house, when = m[1], m[4], m[3] if m[2] == "is" else "was"
    elif m := _EN_PAST_HEAD.fullmatch(clause):
        member, house, when = m[2], m[1], "was"
    else:
        return None
    past = when in ("former", "was", "前任", "曾任")
    if " head " in clause and classify_label(house) == "group":
        return member, "曾任职于" if past else "任职于", house
    if past:
        return member, "曾任族长", house
    return house, "现任族长" if when in ("current", "现任") else "族长", member


def _statements(clause: str) -> Iterator[tuple[str, str, str]]:
    """Match explicit encyclopedia introductions as well as short prose."""
    if "家族" in clause:
        if clause.endswith("家族") and (m := _UNITED.fullmatch(clause)):
            yield m[1], "联合", m[2]
            return
        if "宣" in clause and (m := _DECLARATION.fullmatch(clause)):
            yield m[1], "宣战", m[2]
            return
    if (" gives " in clause or " gave " in clause) and (m := _HANDOVER.fullmatch(clause)):
        yield m[1], "交付", m[2]
        yield m[3], "收到", m[2]
        return
    if " receive" in clause and (m := _RECEIVED.fullmatch(clause)):
        yield m[1], "收到", m[2]
        yield m[3], "交付", m[2]
        return
    if (" use" in clause and (m := _EN_TOOL.fullmatch(clause))) or (
        "用" in clause and (m := _ZH_TOOL.fullmatch(clause))
    ):
        yield m[1], "使用过", m[2]
        return
    if "手持" in clause and (m := _HELD.search(clause)):
        yield m[2], "曾手持", m[1]
        return
    if clause.endswith(("重铸", "熔毁", "熔化")) and (m := _REFORGED.search(clause)):
        yield m[1], "曾持有", m[2]
        return
    if any(v in clause for v in (" took place ", " fought ", " occurred ")):
        if m := _EN_CONFLICT.match(clause):
            yield m[1], "发生于", m[2]
            return
    if "信奉" in clause or "信仰" in clause or "崇拜" in clause:
        if (m := _RESIDENTS.fullmatch(clause)) and (kind := classify_label(m[2])) in _AREA:
            # A demonym alone need not denote a geographical area.
            if (m[3] != "人" or kind == "region") and not m[2].startswith(
                (
                    "部分",
                    "少部分",
                    "少量",
                    "小部分",
                    "大量",
                    "少数",
                    "一些",
                    "许多",
                    "大批",
                    "不少",
                    "有些",
                    "远古",
                    "早期",
                    "过去",
                    "当时",
                )
            ):
                verb = "居民曾信奉" if m[4] == "曾" else "居民信奉"
                yield m[2], "多数" + verb if m[1] else verb, m[5]
            return
    if "首" in clause or "都城" in clause:
        if m := _CAPITAL.fullmatch(clause):
            yield m[1], _capital_role(m[2]), m[3]
            return
    if "信仰" in clause or "宗教" in clause:
        if m := _REGION_FAITH.fullmatch(clause):
            yield m[1], "主要信仰", m[2]
            return
    if (" religion " in clause or " faith " in clause) and (
        m := _EN_REGION_FAITH.fullmatch(clause)
    ):
        yield m[2], "主要信仰", m[1]
        return
    if " the " in clause and (m := _EN_BELIEF.fullmatch(clause)):
        yield m[1], "信奉", m[2]
        return
    if " was a member of House " in clause and (m := _EN_MEMBER_WHO.fullmatch(clause)):
        if not re.search(r" [IVX]+$", m[1]):
            yield m[1], "曾隶属于", m[2]
        return
    if " of " in clause and (m := _EN_MEMBER.fullmatch(clause)):
        member = "member" in m[3] or m[3] == "sworn brother"
        if member:
            yield m[1], "曾隶属于" if m[2] == "was" else "隶属于", m[4]
        else:
            yield m[1], "曾任职于" if m[2] == "was" else "任职于", m[4]
        return
    if " joins " in clause and (m := _EN_JOINS.fullmatch(clause)):
        yield m[1], "加入", m[2]
        return
    if clause[0].isupper() and (m := _EN_JOURNEY.fullmatch(clause)):
        yield m[1], _VERBS[m[2]], m[3]
        return
    if " in " in clause and (m := _EN_PLACE.fullmatch(clause)):
        yield m[1], "位于", m[2]
        return
    if (" battle" in clause or " engagement" in clause or " conflict" in clause) and (
        m := _EN_EVENT.fullmatch(clause)
    ):
        yield m[1], "属于", m[2]
        return
    if "族长" in clause or "族長" in clause or "家主" in clause or " head " in clause:
        if role := _leadership(clause):
            yield role
            return
    if "抚养" in clause or "撫養" in clause:
        if m := _RAISED.fullmatch(clause):
            if _SEPARATOR.search(m[2]):
                yield m[2], "抚养", m[1]
                if m[3] and m[4]:
                    yield m[1], "成长于", m[3]
            return
    if clause.endswith(("长大", "長大")) and (m := _GROW.fullmatch(clause)):
        yield m[1], "成长于", m[2]
        return
    if " raised " in clause and (m := _EN_RAISED.fullmatch(clause)):
        yield m[2], "抚养", m[1]
        return
    if "任" in clause or "成为" in clause or "当选" in clause:
        if m := _OFFICE.fullmatch(clause):
            yield m[1], "任职于", m[2]
            return
    if "家族" in clause and (m := _FIEF_IN.fullmatch(clause)):
        yield m[1], "封地所在", m[2]
        return
    if "治" in clause and (m := _RULED.fullmatch(clause)):
        if valid_house(m[3]):
            yield m[4], "曾统治" if m[2] else "统治", m[1]
        return
    if "治" in clause and (m := _ONCE_RULED.fullmatch(clause)):
        yield m[1], "曾统治", m[2]
        return
    if "治" in clause and (m := _RULER.fullmatch(clause)):
        yield m[2], "统治", m[1]
        return
    if " ruled by " in clause and (m := _EN_RULED.fullmatch(clause)):
        yield m[4], "曾统治" if m[2] in ("was", "were") or m[3] else "统治", m[1]
        return
    if clause.endswith(("役", "斗", "突", "之一")) and (m := _EVENT.fullmatch(clause)):
        yield m[1], "属于", m[2]
        return
    if ("发生" in clause or "爆发" in clause) and (m := _ZH_CONFLICT.fullmatch(clause)):
        yield m[1], "发生于", m[2]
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
        if role and _ROLES[role.casefold()] in ("儿子", "女儿", "子女"):
            yield _role(first, role, m[1])
            yield _role(second, role, m[1])
            return
    if " capital of " in clause and (m := _EN_CAPITAL.match(clause)):
        yield m[1], _capital_role(m[2]), m[3]
    if "House " in clause:
        if m := _EN_HOUSE_AT.match(clause):
            yield m[1], "地域关联", m[2]
            if target := _EN_FEALTY.match(clause, m.end()):
                yield m[1], "效忠", target[2]
            return
        if m := _EN_SEAT.match(clause):
            yield m[3], "昔日驻地" if m[2] == "was" else "驻地", m[1]
            if capital := _EN_CAPITAL_AFTER.match(clause, m.end()):
                yield m[1], _capital_role(capital[1]), capital[2]
            return
    if "家族" in clause and "是" in clause:
        if m := _BRANCH.fullmatch(clause):
            yield m[2], "分支", m[1]
            return
        if m := _HOUSE_AT.fullmatch(clause):
            family = m[2]
            prefix, _, branch = family.partition("的")
            # Check the entire mention before separating its place qualifier.
            # A titled owner's town may itself qualify a separate branch.
            if (
                m[1]
                and not (branch and _TITLE.search(m[1]))
                and not valid_house(clause[: m.end(2)])
            ):
                return
            if branch and prefix in GENERIC_PLACES:
                # A settlement description is neither a branch name nor
                # evidence that its owner is another geographical location.
                family = branch
            elif m[1] and not _TITLE.search(m[1]):
                yield m[2], "地域关联", m[1]
            relation = "来自" if m[3] else "地域关联"
            yield family, "统治" if m[5].startswith(("统治", "統治")) else relation, m[4]
            return
        if m := _FROM.fullmatch(clause):
            yield m[1], "出身于", m[2]
            return
        if m := _HOUSE_POSITION.fullmatch(clause):
            yield m[1], "曾隶属于" if m[2] or m[3] else "隶属于", m[4]
            return
        if m := _HOUSE_FROM.match(clause):
            if valid_house(clause[: m.end(2)]):
                yield m[2], "地域关联", m[1]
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
_BELIEF = {"居民信奉", "居民曾信奉", "多数居民信奉", "多数居民曾信奉"}
_EQUIPMENT = {"使用过", "曾手持", "曾持有", "交付", "收到"}
_HOUSE_ROLES = {
    "族长",
    "时任族长",
    "现任族长",
    "曾任族长",
    "隶属于",
    "曾隶属于",
    "当时隶属于",
    "家族骑士",
    "曾任家族骑士",
}
_ROLE_DOUBT = re.compile(
    r"扮演|[饰飾]演|主演|自封|所[谓謂]|[据據][报報]|[骗騙]子|\b(?:a lie|fraud|played by)\b", re.I
)
_SCOPED = (
    _BELIEF
    | _EQUIPMENT
    | {
        "主要信仰",
        "发生于",
        "居民参与",
        "当时任职于",
        "祖传器物",
        "昔日祖传器物",
        "持有",
    }
    | _HOUSE_ROLES
)
_NONFACT = re.compile(
    r"舞台|画中|画着|描绘|描繪|梦中|(?:拟|会|欲|能|可|將要|应当)(?:使?用|[将把])|"
    r"\b(?:believe[sd]?|purported(?:ly)?|falsely|formerly|dream|story|fiction|portrays?|"
    r"depicts?|inscription|proposed|intended|pretends?|replica|imitation|joke)\b",
    re.I,
)
# Strongly typed endpoints prevent accepting e.g. a place as someone's parent.
_TYPES = {
    "来自": (("house",), _AREA),
    "地域关联": (("house",), _AREA),
    "作为首府": (_AREA, _AREA),
    "被视为首府": (_AREA, _AREA),
    "曾为首府": (_AREA, _AREA),
    "主要信仰": (_AREA, ("culture",)),
    **dict.fromkeys(_BELIEF, (_AREA, ("culture",))),
    **dict.fromkeys(_EQUIPMENT, (("person",), ("object",))),
    "获赠": (("person",), ("object",)),
    "赠出": (("person",), ("object",)),
    **dict.fromkeys(("统治", "曾统治"), (("house",), _AREA)),
    "封地所在": (("house",), _AREA),
    "加入": (("person",), ("group", "house")),
    "选择加入": (("person",), ("group", "house")),
    "任职于": (("person",), ("group", "house")),
    "当时任职于": (("person",), ("group",)),
    "曾任职于": (("person",), ("group", "house")),
    "曾隶属于": (("person",), ("group", "house")),
    "当时隶属于": (("person",), ("house",)),
    "家族骑士": (("person",), ("house",)),
    "曾任家族骑士": (("person",), ("house",)),
    "抵达": (("person",), _AREA),
    "前往": (("person",), _AREA),
    "返回": (("person",), _AREA),
    "离开": (("person",), _AREA),
    "发生于": (("event",), _AREA),
    "居民参与": (_AREA, ("event",)),
    "属于": (("event",), ("event",)),
    "习俗": (("culture", "group", "house"), ("culture",)),
    "节日": (("culture", "group", "house"), ("culture",)),
    "使用": (("group", "house"), ("culture",)),
    "祖传器物": (("house",), ("object",)),
    "昔日祖传器物": (("house",), ("object",)),
    "族长": (_AFFILIATION, ("person",)),
    "现任族长": (_AFFILIATION, ("person",)),
    "时任族长": (("person",), ("house",)),
    "曾任族长": (("person",), _AFFILIATION),
    "成长于": (("person",), _AREA),
    "分支": (_AFFILIATION, _AFFILIATION),
    "封臣": (_ACTOR, _ACTOR),
    "出身于": (("person",), _AFFILIATION + _AREA),
    "出生于": (("person",), _AREA),
    "隶属于": (("person", "group"), _AFFILIATION),
    "效忠": (_ACTOR, _ACTOR),
    "位于": (_AREA, _AREA),
    "驻地": (_AFFILIATION, _AREA),
    "昔日驻地": (_AFFILIATION, _AREA),
    "封地": (_AFFILIATION, _AREA),
    "参与": (_ACTOR, ("event",)),
    "阵亡于": (("person",), ("event",)),
    "起源于": (("culture",), _AREA),
    "信奉": (_ACTOR, ("culture",)),
    "持有": (_ACTOR, ("object",)),
    "联姻": (("house",), ("house",)),
    "联合": (("house",), ("house",)),
    "宣战": (("house",), ("house",)),
    "结盟": (_ACTOR, _ACTOR),
    "敌对": (_ACTOR, _ACTOR),
}
_PEOPLE = (("person",), ("person",))
_SKIP = GENERIC_PLACES | set(
    "对手 甚至 安全 其他人 其父 此时 曾经 现在 目前 前任 "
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
    r"因为|考虑|鼓励|建议|委派|授意|邀请|宁愿|希望|想让|决定|命令|率军|打算|选择|^领主|"
    r"时代|游戏中|初代|历任|曾译|转而|进军|回到|抵达|带着|首战|领军|命令|强迫|阻止|要求|之所以|"
    r"一旦|顶替|率领|以便|随后|前往|前任|出任|任命|当天|近代|追随|^个|^让|^多名|^率|^前国王|"
    r"^(?:Once|There|After|Before|Then|When|Where|While|Until|As|Later|Among|Upon|During|Following|Since|However|Instead|Other|Meanwhile|Even|Also|Finally|Now|That|But|And|Although) |"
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
    r"边缘|中心|左右|已久|骑士|称为|战中|前者|后者|附近|之中|起初|曾|仍|也|则|却|已|在|才|时|后|"
    r"所|应|應|想|拟|擬|要|改|就|本|再|还|正|上|都|成|又|边|旁|中|了|们|其|于|作)$"
)
_BIRTH_ASIDE = (
    rf",\s*(?:〔S\d{{1,2}}E\d{{1,3}}〕\s*)?born {_EN_NAME},\s*(?:〔S\d{{1,2}}E\d{{1,3}}〕\s*)?"
)
_CLAUSE = re.compile(rf"[^，,]+(?:[，,]\s*是[^，,]*|{_BIRTH_ASIDE}(?:is|was) the [^，,]+)?")
_BIRTH_NAME = re.compile(rf"^({_EN_NAME}),\s*born {_EN_NAME},\s*(?=(?:is|was) the )")
_BIO_INTRO = re.compile(
    rf"\s*({_WORD} {_WORD})(?:{_BIRTH_ASIDE}| )(?:is|was) (?:the |an? )?"
    r"(?:(?:eldest|firstborn|only|youngest|bastard) )?"
    r"(?:daughter|son|child|member|commander|captain|knight|soldier|wife|husband|brother|sister)\b"
)
_RELATIVE_PLACE = re.compile(
    r"(?:较为|比較|比较|极为|尤为|非常|最)(?:年轻|年輕|古老|悠久|富有|强大|重要|新兴|著名)$|"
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
    r"[是乃为為身出生来來属屬忠位落处處驻駐参參阵陣死起源信持佩挥揮嫁娶与與同和在叫爆治语語抵返离離任养養用]|"
    r"[联聯]合|宣[战戰]|打[响響]|成长于|加入|回到|到[達达]|重铸|崇拜|依赖|负责|维护| [a-z]"
)


def _kind(
    label: str,
    allowed: tuple[str, ...],
    known: dict[str, str],
    *,
    explicit=False,
    strict=False,
    subject="",
) -> str | None:
    key = label.casefold()
    if not 2 <= len(label) <= 108 or key in _SKIP:
        return None
    if label.endswith("家族") and not valid_house(label):
        return None
    if _NOT_NAME.search(label) and not (
        "house" in allowed
        and re.fullmatch(_QUALIFIED, label)
        and label.partition("的")[0] not in GENERIC_PLACES
        and not _NOT_NAME.search(label.replace("的", ""))
        and (label == subject or classify_label(label.partition("的")[0]) in _AREA)
    ):
        return None
    if allowed == _AREA and (_RELATIVE_PLACE.search(label) or _DATE.fullmatch(label)):
        return None
    if allowed == _AREA and label.endswith(("民", "人", "一族", "家族")):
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


_PERSONAL_EVENTS = {
    "加入",
    "选择加入",
    "任职于",
    "当时任职于",
    "时任族长",
    "曾任职于",
    "曾隶属于",
    "当时隶属于",
    "家族骑士",
    "曾任家族骑士",
    "离开",
    "返回",
    "抵达",
    "前往",
    "成长于",
}
_SEPARATOR = re.compile("[·•・]")


def _person_ok(name: str, predicate: str, subject: str, known: dict[str, str], short: str) -> bool:
    # Require full English personal names. A genuine mononym must match its
    # own article, not just a given name in another biography.
    if name[0].isupper():
        if predicate in _PERSONAL_EVENTS or predicate == "参与":
            if "'s " in name or "’s " in name:
                return False
            if " " not in name:
                return name == short or (name == subject and known.get(name.casefold()) == "person")
        return " " in name or name.casefold() == subject.casefold()
    if _SEPARATOR.search(name):
        return True
    if predicate in ("结盟", "敌对"):
        return False
    # Bare modifiers can occupy the subject position in a journey clause.
    # Accept a short form only within its own article and return it verbatim.
    if predicate in _PERSONAL_EVENTS:
        return (name == subject and known.get(name) == "person") or (
            _SEPARATOR.search(subject) is not None
            and name == _SEPARATOR.split(subject, maxsplit=1)[0]
        )
    return True


_OFFICE_ASIDE = re.compile(
    rf"(?:^|\b(?:convince|persuade|meets?|against|by|under|with) )[Tt]he (?:(former|new|current|late) )?"
    rf"(?:Lord Commander|[Cc]ommander|[Cc]aptain|[Ll]eader) of (?:the )?{_EN}, {_EN}(?=,|$)"
)
_GIFT = re.compile(
    rf"(?:At (?:the )?{_EN_NAME}, )?{_EN} (?:gives|gave) {_EN} (?:a|an) "
    rf"(?:{_WORD} )?(?:(?:steel|silver|golden|bronze|iron) )?"
    rf"(?:sword|dagger|axe|spear|shield|bow|crown)(?: named |, ){_EN}"
    r"(?:,? (?:in thanks|as a reward|as a gift) .+)?"
)
_HANDOVER = re.compile(rf"{_EN} (?:gives|gave) (?:the )?{_EN} to {_EN}")
_RECEIVED = re.compile(
    rf"{_EN} (?:receives|received) (?:a|the) (?:{_WORD} )?(?:(?:silver|iron|steel|golden) )?"
    rf"(?:sword|longsword|greatsword|dagger|axe|spear|shield|bow|crown) {_EN} from {_EN}"
)
_EN_TOOL = re.compile(rf"{_EN} (?:uses|used) (?:the )?{_EN} to {EN_IMPACT} .+")
_FULL_PERSON = r"([\u3400-\u9fff]{1,6}[·•・][\u3400-\u9fff]{1,6}?)(?:公爵|伯爵|亲王|爵士|夫人)?"
_NAMED_WEAPON = (
    rf"(?:[\u3400-\u9fff]{{0,6}}?[钢银铁金])?(?:巨剑|长剑|宝剑|佩剑|剑|匕首|战斧|弓|长枪|长矛){_ZH}"
)
_ZH_TOOL = re.compile(
    rf"{_FULL_PERSON}(?:使用|用){_NAMED_WEAPON}(?:将|把)[\u3400-\u9fff·•・]{{1,20}}{ZH_IMPACT}"
)
_HELD = re.compile(
    rf"(?:^|遇见|见到|、|与)(?:同样)?手持{_NAMED_WEAPON}的{_FULL_PERSON}"
    r"(?=$|展开|交战|对峙)"
)
_REFORGED = re.compile(rf"(?:将|把){_FULL_PERSON}的{_NAMED_WEAPON}(?:重铸|熔毁|熔化)$")
_PARENTS = re.compile(rf"{_EN} (?:also )?fathered {_EN} with {_EN}(?:, whom .+)?")
_EN_ACTION_HOUSE = rf"(House {_WORD})(?<!['’]s)"
_EN_HOUSE_ACTION = re.compile(
    rf"{_EN_ACTION_HOUSE} (declare[sd]? war on|join(?:s|ed)? forces with) {_EN_ACTION_HOUSE}"
)


def _scene(sentence: str):
    """Read complete sentences without resolving pronouns or dropping a reporting clause."""
    if sentence.startswith("House ") and (m := _EN_HOUSE_ACTION.fullmatch(sentence)):
        yield m[1], "宣战" if m[2].startswith("declare") else "联合", m[3]
    elif "fathered " in sentence and (m := _PARENTS.fullmatch(sentence)):
        yield m[3], "子女", m[2]
        if m[1] != "He":
            yield m[2], "父亲", m[1]
    elif (" gives " in sentence or " gave " in sentence) and (m := _GIFT.fullmatch(sentence)):
        yield m[1], "赠出", m[3]
        yield m[2], "获赠", m[3]
    elif ", " in sentence and (" religion " in sentence or " faith " in sentence):
        if (m := _EN_REGION_FAITH.search(sentence)) and not re.search(
            r"\b(?:and|or)(?: the)? $", sentence[: m.start()]
        ):
            yield m[2], "主要信仰", m[1]
    elif ", " in sentence and " of " in sentence and (m := _OFFICE_ASIDE.search(sentence)):
        yield m[3], "曾任职于" if m[1] in ("former", "late") else "任职于", m[2]


_AUTHORITY = re.compile(
    r"族[长長]|家主|[统統]治|成[员員]|一[员員]| member of House | head | rule[sd] "
)
_ERA = (
    rf"(?:the )?(?:(?:(?:(?:first|second|third) )?reign of )?{_EN_NAME}|"
    r"war|battle|reign|siege|rebellion|campaign|\d{3,4}s?)"
)
_DURING = re.compile(r"\s*During\b")
_TIME_INTRO = re.compile(
    rf"\s*(?:(?P<past>[历歷]史上|昔日|[过過]去|此前|Historically)|[当當][时時]|During {_ERA})[,，]\s*"
)
_TIME_LEAD = re.compile(r"^(?:(?P<past>[历歷]史上|昔日|[过過]去|此前)|[当當][时時])的?")
_RULE_END = (
    r"(?:直到|直至)[^，,]{0,42}(?:战败|落败|败北|被击败|覆灭|灭亡)(?:为止)?"
    r"| until (?:their defeat|they were defeated|its fall)"
)
_TIME_END = re.compile(rf"(?: during {_ERA}|(?P<past>{_RULE_END}))$")
_TIME_ASIDE = re.compile(
    rf"(?:[,，]\s*(?P<past>{_RULE_END})|"
    rf"(?:, (?:and )?(?:Lord|Lady|Warden|Protector) of (?:the )?{_EN_NAME}){{1,3}} during {_ERA})"
    r"(?=$|[,，])"
)


def _dated_authority(sentence: str, start: int, end: int, clause: str, *, after_intro: bool):
    """Keep the qualifier in the quote. Never scan a second person's clause for dates."""
    intro = (
        _TIME_INTRO.fullmatch(sentence, 0, start) if after_intro and start <= _MAX_CLAUSE else None
    )
    if after_intro and not intro and " head " in clause and _DURING.match(sentence):
        return start, end, clause, ()  # A time-qualified role must not become an undated one.
    aside = _TIME_ASIDE.match(sentence, end)
    ending = _TIME_END.search(clause)
    lead = _TIME_LEAD.match(clause)
    if not (intro or aside or ending or lead):
        return None
    offset, tail = 0 if intro else start, aside.end() if aside else end
    core = clause[lead.end() if lead else 0 : ending.start() if ending else None]
    if not core:
        return None
    if tail - offset > _MAX_CLAUSE:
        # Do not assert an undated office when its full evidence cannot fit.
        return start, end, clause, ()
    # A named period locates a present-tense office. It does not say the
    # period has ended. An explicit past in the core still takes precedence.
    past = any(m and m["past"] for m in (lead, intro, aside, ending))
    for left, role, right in _statements(core):
        if role in ("族长", "现任族长"):
            return offset, tail, core, [(right, "曾任族长" if past else "时任族长", left)]
        if role in ("隶属于", "曾隶属于") and (past or role == "曾隶属于"):
            return offset, tail, core, [(left, "曾隶属于", right)]
        if role == "统治":
            return offset, tail, core, [(left, "曾统治", right)]
        if " head " in core and role == "任职于":
            return offset, tail, core, [(left, "曾任职于" if past else "当时任职于", right)]
        if role in ("曾任族长", "曾任职于", "曾统治"):
            return offset, tail, core, [(left, role, right)]
    return None


def _readings(sentence: str):
    # A fronted location can end in a comma. Read the complete statement
    # before splitting it and keep the resident qualifier inside the evidence.
    if len(sentence) <= _MAX_CLAUSE and (
        fact := conflict_claim(sentence.strip())
        or resident_faith(sentence.strip())
        or named_item_use(sentence.strip())
        or biography_claim(sentence.strip())
        or household_claim(sentence.strip())
    ):
        yield 0, len(sentence), sentence.strip(), (fact,)
        return
    # Local parentheses can be complete even in a long list. Keep each
    # qualifier with its own area and still vet the whole sentence below.
    if "(whose " in sentence or " where " in sentence:
        for m in _LOCAL_RELIGION.finditer(sentence):
            if m.end() - m.start(1) <= _MAX_CLAUSE:
                fact = m[1], "多数居民信奉" if m[2] else "居民信奉", m[4]
                yield m.start(1), m.end(), m[0], (fact,)
    if len(sentence) <= _MAX_CLAUSE and (claims := list(_scene(sentence.strip()))):
        yield 0, len(sentence), sentence.strip(), claims
    for index, match in enumerate(_CLAUSE.finditer(sentence)):
        original = match[0].strip()
        if not 5 <= len(original) <= _MAX_CLAUSE:
            continue
        clause = _ANNOTATION.sub("", original)
        if "born " in clause and "," in clause:
            clause = _BIRTH_NAME.sub(r"\1 ", clause)
        if not clause:
            continue
        if "是" in clause:
            clause = re.sub(r"\s*[,，]?\s*是", "是", clause)
        if _AUTHORITY.search(clause) and (
            dated := _dated_authority(
                sentence, match.start(), match.end(), clause, after_intro=index == 1
            )
        ):
            yield dated
            continue
        yield match.start(), match.end(), clause, _statements(clause)


def _facts(sentence: str, known: dict[str, str], subject: str, short: str, preview: str):
    if len(sentence) <= _MAX_CLAUSE and (claim := project_claim(sentence.strip())):
        if not _NONFACT.search(sentence):
            yield (*claim, len(sentence) - len(sentence.lstrip()), len(sentence.rstrip()))
        return
    nonfact = None
    doubtful_role = None
    for offset, tail, clause, claims in _readings(sentence):
        raw = sentence[offset:tail]
        original = raw.strip()
        start = offset + len(raw) - len(raw.lstrip())
        end = start + len(original)
        for source, predicate, target in claims:
            if predicate == "信奉" and is_resident_subject(source):
                continue
            if (
                predicate == "持有"
                and (action := _ACTION.fullmatch(clause))
                and action[1] == source
                and action[3] == target
            ):
                if re.search(
                    r"命(?:人|令|手下)|指[挥揮]|吩咐|派遣|派人|[让讓][护護][卫衛]", source
                ):
                    continue
                resolved = held_item(action[2], target, known)
                if resolved is None:
                    continue
                predicate, target = resolved
            if predicate in _SCOPED:
                if nonfact is None:
                    nonfact = bool(_NONFACT.search(sentence))
                if nonfact:
                    continue
            if predicate in ("交付", "收到") and (
                tail != len(sentence)
                or (
                    offset
                    and not re.fullmatch(
                        r"\s*In (?:gratitude|return|thanks) for [^,]+,", sentence[:offset]
                    )
                )
            ):
                continue
            left, right = _label(source), _label(target)
            if predicate in _HOUSE_ROLES:
                if doubtful_role is None:
                    doubtful_role = bool(_ROLE_DOUBT.search(sentence))
                if doubtful_role:
                    continue
                house = left if predicate in ("族长", "现任族长") else right
                if re.search(r"(?:征服|建[国國]|之[战戰]|[战戰][争爭]|起[义義])(?:之)?前", house):
                    continue
                if house.startswith(("一员", "一員")) or (
                    house.startswith("House ") and re.search(r"['’]s(?: |$)", house)
                ):
                    continue
            if predicate in ("参与", "阵亡于", "结盟", "敌对") and (
                collective_actor(left)
                or (predicate in ("结盟", "敌对") and collective_actor(right))
            ):
                continue
            # If an article explicitly uses a place-qualified family name,
            # keep it intact. Several branches can share the same surname.
            if (
                predicate in ("来自", "地域关联", "统治", "曾统治")
                and subject.endswith("的" + left)
                and original.startswith(subject)
                and subject.partition("的")[0] not in GENERIC_PLACES
                and re.fullmatch(_QUALIFIED, subject)
            ):
                left = subject
            if left not in original or right not in original or left.casefold() == right.casefold():
                continue
            source_types, target_types = _TYPES.get(predicate, _PEOPLE)
            # "Religion of X" may name a people. Only a locative preposition
            # can support an unclassified place in a direct statement.
            left_kind = _kind(
                left,
                source_types,
                known,
                subject=subject,
                strict=predicate in _BELIEF
                or predicate == "居民参与"
                or (predicate == "主要信仰" and f" in the {left}" not in clause),
            )
            named_weapon = (
                predicate == "持有"
                and ("佩剑" in clause or "佩劍" in clause)
                and bool(_POSSESSIVE.fullmatch(clause) or _ROLE_OF.fullmatch(clause))
            )
            if named_weapon and (stem := holding_stem("持有", right)) != right:
                if known.get(stem) != "object":
                    continue
                right = stem
            deity = predicate in _BELIEF and right.endswith("神") and len(right) <= 7
            # Dates, durations and unmarked descriptions also follow these
            # verbs. Only recognize a known or morphologically marked place.
            right_kind = _kind(
                right,
                target_types,
                known,
                explicit=predicate
                in ("来自", "地域关联", "祖传器物", "昔日祖传器物", "赠出", "获赠")
                or named_weapon
                or deity,
                strict=predicate in _PERSONAL_EVENTS
                or (predicate == "持有" and clause[0] >= "\u3400" and not named_weapon)
                or predicate in _EQUIPMENT
                or (predicate in _BELIEF and not deity)
                or predicate
                in ("发生于", "居民参与", "统治", "曾统治", "位于", "封地所在", "主要信仰")
                or predicate.endswith("首府"),
                subject=subject,
            )
            if not left_kind or not right_kind:
                continue
            # Stripping a personal title must not assign its holder's actions
            # to a family or to the place from which the title is taken.
            if (left_kind != "person" and _TITLE.search(source)) or (
                right_kind != "person" and _TITLE.search(target)
            ):
                continue
            if (
                left_kind == "person"
                and (
                    source.startswith("The ")
                    or not _person_ok(left, predicate, subject, known, short)
                )
            ) or (
                right_kind == "person" and not _person_ok(right, predicate, subject, known, short)
            ):
                continue
            if not (predicate == "地域关联" and left.startswith(right + "的")):
                yield left, predicate, right, left_kind, right_kind, start, end
            # Only narrowly scoped continuations may reuse an explicit
            # grammatical subject. No subject survives the sentence boundary.
            if (
                predicate in ("来自", "地域关联")
                and left == subject
                and (m := _BRANCH_AFTER.match(sentence, tail))
            ):
                if (
                    m.end() <= start + _MAX_CLAUSE
                    and m[1] != left
                    and _kind(m[1], ("house",), known)
                ):
                    yield m[1], "分支", left, "house", left_kind, start, m.end()
            if predicate in ("统治", "来自", "地域关联") and (
                m := _SEAT_AFTER.match(sentence, tail)
            ):
                if end < m.end() <= start + _MAX_CLAUSE and (kind := _kind(m[1], _AREA, known)):
                    yield left, "驻地", m[1], left_kind, kind, start, m.end()
            # "House A of B" by itself is not a seat. Require an explicit
            # repeat of B after a single, unambiguous introduction of A.
            if predicate == "地域关联" and left == subject and not sentence[:start].strip():
                if (
                    clause.startswith(right + "的" + left + "是")
                    and (intro := _HOUSE_DESCRIPTORS.match(sentence, tail))
                    and (m := _SEAT_AFTER.match(sentence, intro.end()))
                    and m[1] == right
                    and m.end() <= start + _MAX_CLAUSE
                ):
                    yield left, "驻地", right, left_kind, right_kind, start, m.end()
                if (
                    (intro := _EN_HOUSE_AT.match(clause))
                    and _EN_HOUSE_INTRO.match(clause, intro.end())
                    and not sentence[tail:].strip()
                    and (m := _EN_REPEAT_SEAT.match(preview, len(sentence)))
                    and m[2] == right
                    and not _UNCERTAIN.search(m[0])
                ):
                    yield (
                        left,
                        "昔日驻地" if m[1] == "was" else "驻地",
                        right,
                        left_kind,
                        right_kind,
                        start,
                        m.end() - 1,
                    )
            if (
                predicate == "驻地"
                and clause.startswith(right)
                and (m := _CAPITAL_AFTER.match(sentence, tail))
                and m.end() <= start + _MAX_CLAUSE
                and m[2] != right
                and (kind := _kind(m[2], _AREA, known, strict=True))
            ):
                yield right, _capital_role(m[1]), m[2], right_kind, kind, start, m.end()
            if (
                predicate == "驻地"
                and left_kind == "house"
                and (m := _FIEF_AFTER.match(sentence, tail))
            ):
                if m.end() <= start + _MAX_CLAUSE and (
                    kind := _kind(m[1], _AREA, known, strict=True)
                ):
                    yield left, "封地", m[1], left_kind, kind, start, m.end()
            if (
                predicate == "隶属于"
                and clause.startswith(left)
                and (m := _PARENT_AFTER.match(sentence, tail))
            ):
                parent = _label(m[1])
                if (
                    m.end() <= start + _MAX_CLAUSE
                    and parent != left
                    and re.search("[·•・]", parent)
                    and _kind(parent, ("person",), known)
                ):
                    yield parent, _ROLES[m[2]], left, "person", left_kind, start, m.end()
            if (
                predicate in ("儿子", "女儿")
                and clause.startswith(right)
                and (m := _ORIGIN_AFTER.match(sentence, tail))
            ):
                if end < m.end() <= start + _MAX_CLAUSE and _kind(m[1], ("house",), known):
                    yield right, "出身于", m[1], right_kind, "house", start, m.end()


_PAIR_NAME = re.compile(
    rf"\s*([\u3400-\u9fff·•・]{{2,38}})\s*[（(]{_EN}[）)]"
    r"(?=\s*[,，]?\s*(?:是|为|為|乃|出身|出生|发生|位于|坐落|被认为是))"
)
_NOT_TRANSLATION = re.compile(
    r"饰演|扮演|演员|出演|配音|主演|化名|绰号|别名|扮作|译注|冒充|假名|"
    r"\b(?:Actor|Actress|See|Also|Season|Chapter|Episode|Part|Volume|Book|Note|"
    r"Draft|Title|Former|Early|The|Nickname|Unknown|Version|Summary|Appendix)\b"
)


def _translation(subject: str, sentence: str, base: int) -> dict | None:
    """Record a literal pairing, never merge entities by name or infer identity."""
    if subject.partition("的")[0] in GENERIC_PLACES:
        return None
    match = _PAIR_NAME.match(sentence)
    if not match or _label(match[1]) != subject or match.end() - match.start(1) > _MAX_CLAUSE:
        return None
    foreign = _PREFIX.sub("", match[2])
    if len(foreign) > 108 or _NOT_TRANSLATION.search(sentence[: match.end() + 30]):
        return None
    kind = classify_label(subject)
    foreign_kind = classify_label(foreign)
    if kind == foreign_kind == "topic" and " " not in foreign:
        # A named heirloom may not carry an object suffix in either language.
        description = sentence[match.end() : match.start(1) + _MAX_CLAUSE]
        role = _HEIRLOOM.fullmatch(subject + re.split("[,，]", description, maxsplit=1)[0])
        if role and role[3] not in ("城堡", "家堡", "居城") and not _UNCERTAIN.search(sentence):
            kind = foreign_kind = "object"
    if kind == "person" and (not re.search("[·•・]", subject) or " " not in foreign):
        return None
    if kind == "house" and not foreign.startswith("House "):
        return None
    if subject.endswith("家族") and (subject != match[1] or not valid_house(subject)):
        return None
    if kind == "topic" or kind != foreign_kind:
        return None
    # Only the two printed names are evidence for this edge. A qualification
    # of the subsequent biography is never a qualification of its spelling.
    return {
        "left": subject,
        "right": foreign,
        "predicate": "文中对译",
        "left_kind": kind,
        "right_kind": kind,
        "start": base + match.start(1),
        "end": base + match.end(),
    }


def _prefer_seats(rows: list[dict]) -> list[dict]:
    """A precise seat supersedes a weaker association, never a different date or origin."""
    seats = {
        (r["left"].casefold(), r["right"].casefold())
        for r in rows
        if r["predicate"] in ("驻地", "昔日驻地")
    }
    return [
        r
        for r in rows
        if r["predicate"] != "地域关联"
        or (r["left"].casefold(), r["right"].casefold()) not in seats
    ]


# Limit the corrective construction to short names. A longer free-form span
# can contain another place or a modifier even when its suffix looks valid.
_CORRECTION_SITE = r"([\u3400-\u9fff]{2,3}|[\u3400-\u9fff]{2}(?:城堡|庄园|港口|要塞))"
_CORRECTION = re.compile(
    rf"({_QUALIFIED})的(封地|[驻駐]地)([并並]非|不是)"
    rf"{_CORRECTION_SITE}\s*[,，]\s*而是{_CORRECTION_SITE}"
)
_MODIFIED_NAME = re.compile(
    r"[及并並跟]|^[原前旧舊昔今昨现現曾暂暫拟擬另该該这這那即已刚剛仅僅乃尚只]|"
    r"^(?:近期|[过過]去|死前|[远遠]古|附近|[当當]地|古老|新建|新修|[后後][来來]|"
    r"[临臨][时時]|偏[远遠]|[废廢][弃棄]|著名|高[贵貴]|重要|整[个個])|"
    r"^(?:[边邊]境|[领領]地|河谷|[城村]鎮|[一两兩几幾大小古新主废廢](?:城堡|城|堡|镇|鎮|郡))$"
)


def _corrected_place(sentence: str):
    """Keep a whole, literal correction as evidence for the second place only."""
    if len(sentence) > _MAX_CLAUSE or "而是" not in sentence:
        return None
    clause = sentence.strip()
    if not (m := _CORRECTION.fullmatch(clause)):
        return None
    house, role, _, old, new = m.groups()
    # The contrast licenses exactly one negative marker. All other uncertainty
    # rules still apply to both halves, including the place being rejected.
    if _UNCERTAIN.search(clause, 0, m.start(3)) or _UNCERTAIN.search(clause, m.end(3)):
        return None
    if same_spelling(old, new) or any(_MODIFIED_NAME.search(s) for s in (house, old, new)):
        return None
    # Neither a heading nor inferred term hints can turn an untyped name into
    # a confirmed house, fief or seat in a sentence containing negation.
    if not _kind(house, ("house",), {}, strict=True):
        return None
    before = _kind(old, _AREA, {}, strict=True)
    after = _kind(new, _AREA, {}, strict=True)
    predicate = "封地" if role == "封地" else "驻地"
    if not before or not after or (predicate == "驻地" and (before != "place" or after != "place")):
        return None
    start = len(sentence) - len(sentence.lstrip())
    return house, predicate, new, "house", after, start, start + len(clause)


def extract_relations(title: str, text: str, terms: list[dict]) -> list[dict]:
    """Return at most 40 distinct directed facts, ordered by first evidence."""
    if _SPECULATIVE_HEADING.search(title):
        return []
    rows = _ordinary_relations(title, text, terms)

    # Read literal declarations separately. In particular, the permission to
    # quote a motto must never expose dialogue to the ordinary fact parser.
    def is_house(name):
        return _kind(name, ("house",), {}, strict=True) == "house"

    fields = heraldry(text, is_house=is_house, uncertain=_UNCERTAIN, limit=_MAX_RELATIONS)
    if len(fields) < _MAX_RELATIONS:
        written = {(f["left"].casefold(), f["predicate"]) for f in fields}
        assigned = {(f["predicate"], f["right_start"]) for f in fields}
        for field in lead_declarations(title, text, is_house=is_house, uncertain=_UNCERTAIN):
            # Prefer direct attribution. The introduction adds no second
            # interpretation to an already attributed field.
            if (field["left"].casefold(), field["predicate"]) not in written and (
                field["predicate"],
                field["right_start"],
            ) not in assigned:
                fields.append(field)
    # A pronoun in a lead can refer to the article battle only in this
    # tightly bounded introduction. Prefer a direct location in the body.
    if lead := battle_location(title, text):
        passage = text[lead["start"] : lead["end"]]
        if not (
            _UNCERTAIN.search(passage)
            or _NONFACT.search(passage)
            or any(
                row["predicate"] == "发生于" and row["left"].casefold() == lead["left"].casefold()
                for row in rows
            )
        ):
            fields.append(lead)
    if not fields:
        return rows
    return sorted(rows + fields, key=lambda row: row["start"])[:_MAX_RELATIONS]


def _ordinary_relations(title: str, text: str, terms: list[dict]) -> list[dict]:
    known = {t["label"].casefold(): t["kind"] for t in terms}
    subject = title.partition("〔")[0].strip()
    if subject:
        known.setdefault(subject.casefold(), "topic")
    pairing = None
    short = ""
    first = True
    results = []
    seen = set()
    for base, sentence in _sentences(text):
        if not _CUE.search(sentence) or sentence.lstrip().startswith((">", "#")):
            continue
        if first:
            first = False
            if (
                (bio := _BIO_INTRO.match(sentence))
                and bio[1] == subject
                and not _UNCERTAIN.search(sentence)
            ):
                short = subject.partition(" ")[0]
        elif (
            short
            and short in sentence
            and re.search(
                rf"\b{re.escape(short)} (?!{re.escape(subject.partition(' ')[2])}\b){_WORD}",
                sentence,
            )
        ):
            short = ""
        if not pairing and subject and ("（" in sentence or "(" in sentence):
            pairing = _translation(subject, sentence, base)
        correction = _corrected_place(sentence)
        checked = correction is not None
        claims = (
            (correction,)
            if correction
            else _facts(
                sentence,
                known,
                subject,
                short,
                text[base : base + _MAX_CLAUSE] if subject.startswith("House ") else "",
            )
        )
        for left, predicate, right, left_kind, right_kind, start, end in claims:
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
                return _prefer_seats(results)
    if pairing:
        results.append(pairing)
    return _prefer_seats(results) if results else []
