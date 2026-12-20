"""Locate the named battle of a short article lead, never its background war."""

import re

from app.services.body_terms import classify_label

_OPEN = re.compile(r"\A[ \t\r\n]{0,32}(?:#{1,3} (?P<heading>[^\r\n]{1,160})\r?\n[ \t\r\n]{0,20})?")
_SOURCE = re.compile(r"〔[^〔〕\r\n]{1,160}〕\s*\Z")
_HAN = r"[\u3400-\u9fff]"
_WORD = r"[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ’'-]{1,30}"
_NAME = rf"{_WORD}(?: {_WORD}){{0,4}}"
_BATTLE = rf"(?:(?:First|Second|Third) )?(?:Battle|Siege) (?:of|at) (?:the )?{_NAME}"
_NOTE = rf"〔(?:{_HAN}{{1,30}} · (?:第[0-9]{{1,4}}章|序章|附[录錄])|S[0-9]{{1,2}}E[0-9]{{1,2}})〕"
_ZH_EVENT = re.compile(rf"{_HAN}{{2,14}}(?:之[战戰役]|[战戰]役|(?:攻防|保[卫衛]|[会會])[战戰])")
_GENERIC = re.compile(
    r"^(?:[这這那此本该該另]|一[次场場]|[初早晚末后後]期|最后|最後|首[次场場]|"
    r"收尾|小[规規]模|大[规規]模)"
)
_ZH_INTRO = re.compile(
    rf"(?:（{_BATTLE}）|\({_BATTLE}\))?(?:{_NOTE}){{0,2}}[ \t]{{0,4}}[,，]?[ \t]{{0,4}}是"
    rf"(?:(?P<campaign>{_HAN}{{1,14}}(?:之[战戰]|[战戰][争爭]|[内內][战戰]|叛[乱亂]|起[义義]))"
    r"(?:期[间間]|中)?的)?"
    r"(?:(?:初|早|末|晚|后|後)期|一[次场場]|第一[场場])?(?:[战戰][役斗鬥]|[会會][战戰])"
    rf"(?:也是{_HAN}{{1,8}}家族的第一[场場][战戰]役)?。[ \t]{{0,4}}"
)
_ZH_NEXT = re.compile(
    r"(?:[这這][场場][战戰][役斗鬥]|[该該此][战戰]役?|它)"
    r"(?:(?P<direct>[发發]生[于於在]|爆[发發][于於在])|"
    r"(?:[发發]生[于於][0-9]{1,4} *(?:年|AC|BC)[，,] *)?[于於在])"
    rf"(?P<area>[东東西南北]境|{_HAN}{{1,8}}?(?:郡|省|州|[间間]地|[公王][国國]))"
    rf"(?:的?(?P<river>{_HAN}{{1,8}}河)(?:[区區]域|流域|的(?:一[个個处處])?渡口))?"
    r"(?(direct)|(?:打[响響]|爆[发發]))(?=。|\Z)"
)
_ZH_UNSAFE = re.compile(
    r"[从從向赴至到在于於的及或与與和疑未不]|附近|以[东南西北]|[传傳][说說闻聞]|"
    r"引述|相[传傳]|吟唱|可能|[据據][称稱]|[来來]自|[领領]主|[军軍][队隊]|攻打|前往"
)
_RELATIVE = re.compile(
    r"(?:[郡省州]|[间間]地|[公王][国國]).|外|之[东東南西北]|[东東南西北][边邊方面侧側]"
)
_EN_EVENT = re.compile(_BATTLE)
_EN_INTRO = re.compile(
    r" (?:is|was) (?:a|an|the) (?:(?:early|major|minor|first|last|final|decisive) )?"
    r"(?:battle|siege|engagement)"
    rf"(?: (?:in|of|during) (?:the )?{_NAME} (?:War|Rebellion|Uprising))?\. +"
    r"(?:It|(?:This|The) (?P<subject>battle|siege|engagement)) "
    r"(?:took place|occurred|was fought) (?:in [0-9]{1,4} (?:AC|BC),? )?"
    rf"(?:at a ford on the {_NAME} River )?in (?:the )?"
    rf"(?P<area>{_NAME}|north|south|east|west)(?: in [0-9]{{1,4}} (?:AC|BC))?(?=\.|\Z)"
)
_EN_UNSAFE = re.compile(
    r"\b(?:And|Or|No|Not|Near|Formerly|Alleged|Some|After|Before|During|Lord|Lady|Troops)\b"
)
_RETRACTION = re.compile(
    r"(?:地点|地點|位置|[说說]法|此[说說]|此[战戰]|[战戰]役).{0,16}"
    r"(?:有[误誤]|否[认認]|错误|錯誤|不成立|撤[销銷]|并未|並未|并非|並非|存疑|[争爭][议議])|"
    r"\b(?:location|site|claim|account|assertion|battle|siege|this|it)\b.{0,48}"
    r"\b(?:disputed|incorrect|inaccurate|mistaken|false|denied|disprove[dn]|refuted|not)\b",
    re.I,
)


def _chinese(name: str, rest: str, campaign: str):
    intro = _ZH_INTRO.match(rest)
    # Parenthetical disambiguators can omit the generic "civil war" suffix.
    # Keep the name exact, without accepting an arbitrary prefix as a match.
    if not intro or (
        campaign
        and campaign != intro["campaign"]
        and not (
            re.fullmatch(rf"{_HAN}{{2,12}}", campaign)
            and intro["campaign"] in {campaign + "内战", campaign + "內戰"}
        )
    ):
        return None
    where = _ZH_NEXT.match(rest, intro.end())
    if not where or _GENERIC.match(name) or _ZH_UNSAFE.search(name + (intro["campaign"] or "")):
        return None
    if any(
        _RELATIVE.search(part) or _ZH_UNSAFE.search(part)
        for part in (where["area"], where["river"] or "")
    ):
        return None
    return where


def _english(name: str, rest: str):
    where = _EN_INTRO.match(rest)
    if not where or _EN_UNSAFE.search(name) or _EN_UNSAFE.search(where["area"]):
        return None
    if where["subject"] in ("battle", "siege") and where["subject"].title() not in name.split():
        return None
    if " " not in where["area"] and where["area"].casefold() not in {
        "north",
        "south",
        "east",
        "west",
    }:
        return None
    return where


def battle_location(title: str, text: str) -> dict | None:
    """Return one literal region, keeping both sentences and their original offsets."""
    if not 2 <= len(title) <= 260:
        return None
    entry = _SOURCE.sub("", title.strip()).rstrip()
    name, campaign = entry, ""
    if suffix := re.search(r"（([^（）]{2,20})）$|\(([^()]{2,20})\)$", entry):
        name = entry[: suffix.start()].rstrip()
        campaign = suffix[1] or suffix[2]
    english = _EN_EVENT.fullmatch(name)
    if not (english or _ZH_EVENT.fullmatch(name)) or len(name) > 108:
        return None
    opening = _OPEN.match(text)
    if opening["heading"] and opening["heading"].strip() not in {entry, name}:
        return None
    start = opening.end()
    # Never accept a cut-off location at the end of a long introductory line.
    lead = text[start : start + 481]
    prefix = "The " if english and lead.startswith("The ") else ""
    if not lead.startswith(prefix + name):
        return None
    rest = lead[len(prefix) + len(name) :]
    if english:
        location = None if campaign else _english(name, rest)
    else:
        location = _chinese(name, rest, campaign)
    if not location or classify_label(location["area"]) != "region":
        return None
    end = start + len(prefix) + len(name) + location.end()
    if end - start > 480:
        return None
    # Do not present a location immediately retracted in the same paragraph.
    following = re.split(r"[。.!?！？\r\n]", text[end + 1 : end + 161], maxsplit=1)[0]
    if _RETRACTION.search(following):
        return None
    return {
        "left": name,
        "right": location["area"],
        "left_kind": "event",
        "right_kind": "region",
        "predicate": "发生于",
        "start": start,
        "end": end,
    }
