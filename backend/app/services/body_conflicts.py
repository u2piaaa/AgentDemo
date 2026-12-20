"""Read one explicitly named battlefield or population, with no inferred location."""

import re

from app.services.body_terms import classify_label

_ZH_AREA = r"(?P<area>[\u3400-\u9fff]{2,16}?)"
_ZH_EVENT = (
    r"(?P<event>[\u3400-\u9fff]{1,16}(?:[-·][\u3400-\u9fff]{1,8})?"
    r"(?:之[战戰]|[战戰]役|[战戰][争爭]|叛[乱亂]|起[义義]|保[卫衛][战戰]|[会會][战戰]))"
)
_ZH_PEOPLE = r"(?:居民|百姓|民[众眾]|市民|村民|住民)"
_ZH_RESIDENT = _ZH_AREA + r"的?" + _ZH_PEOPLE
_ZH_OUTBREAK = r"(?:爆[发發]|[发發]生|打[响響])"
_ZH_PLACE = (
    re.compile(rf"(?:[在于於])?{_ZH_AREA}(?:[,，]\s*)?{_ZH_OUTBREAK}了?{_ZH_EVENT}"),
    re.compile(rf"{_ZH_EVENT}[于於]{_ZH_AREA}{_ZH_OUTBREAK}"),
    re.compile(rf"{_ZH_EVENT}爆[发發]在{_ZH_AREA}"),
    re.compile(rf"{_ZH_AREA}是{_ZH_EVENT}的[发發]生地"),
)
_ZH_PARTICIPATION = (
    re.compile(rf"{_ZH_RESIDENT}[参參][加与與]了?{_ZH_EVENT}"),
    re.compile(rf"{_ZH_RESIDENT}在{_ZH_EVENT}中(?:作[战戰]|[参參][战戰])"),
)

_WORD = r"[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ’'-]{1,30}"
_NAME = rf"{_WORD}(?: {_WORD}){{0,4}}"
_EN_AREA = rf"(?P<area>{_NAME})"
_BATTLE = (
    rf"(?:(?:First|Second|Third|Fourth|Fifth) )?"
    rf"(?:(?:Battle|Siege|War|Revolt|Rebellion|Invasion|Uprising) of (?:the )?{_NAME}"
    rf"|{_NAME} (?:Battle|Siege|Wars?|Revolt|Rebellion|Invasion|Uprising))"
)
_EN_EVENT = rf"(?P<event>{_BATTLE})"
_EN_PEOPLE = r"(?:[Rr]esidents|[Ii]nhabitants|[Pp]eople)"
_EN_FIGHT = r"(?:fought|participated|took part) in"
_EN_LOCATION = r"(?:was fought|were fought|took place|occurred|broke out)"
_EN_PLACE = (
    re.compile(
        rf"(?:The )?{_EN_EVENT} {_EN_LOCATION} (?:at|in|across) (?:the )?{_EN_AREA}"
        rf"(?: (?:during|before|after) (?:the )?{_BATTLE})?"
    ),
    re.compile(rf"(?:In|At) (?:the )?{_EN_AREA}, (?:the )?{_EN_EVENT} {_EN_LOCATION}"),
    re.compile(rf"(?:The )?{_EN_AREA} (?:was|is) the site of (?:the )?{_EN_EVENT}"),
)
_EN_PARTICIPATION = (
    re.compile(rf"(?:The )?{_EN_PEOPLE} of (?:the )?{_EN_AREA} {_EN_FIGHT} (?:the )?{_EN_EVENT}"),
    re.compile(rf"(?:The )?{_EN_AREA} {_EN_PEOPLE} {_EN_FIGHT} (?:the )?{_EN_EVENT}"),
)

# A place suffix alone does not make a trail, a troop movement, or a
# quantity followed by a location into the name of a single region.
_MODIFIER = re.compile(
    r"所[谓謂]|[纪紀]念|悼念|重演|研究|模[拟擬]|[重再][现現]|回[顾顧]|描述|[讨討][论論]|演[练練]|"
    r"包括|大批|很多|[在于於]|^[两兩一二三四五六七八九十百千万萬数數]{1,5}[十百千万萬名位户戶]|"
    r"部分|少[数數]|多[数數]|若干|全[体體]|所有|[战戰][后後前]|路[过過]|[经經][过過]|"
    r"前往|途[经經]|抵[达達]|[进進]入|撤[离離]|[来來]自|[从從]|[驻駐][扎紮]|[来來]到|"
    r"附近|沿途|[东東西南北]面|[东西東南北]方|[另某][一场場]|[、及]|"
    r"\b(?:After|Before|During|Some|All|Most|Many|Nearby|Residents|People|Inhabitants|Troops)\b"
)
_COLLECTIVE = re.compile(
    r"[难難]民|流民|士卒|[骑騎]兵|步兵|"
    rf"{_ZH_PEOPLE}|派兵|出兵|援兵|士兵|兵士|[军軍][队隊]|[领領][军軍]|[驻駐][军軍]|"
    rf"\b(?:{_EN_PEOPLE}|[Ss]oldiers|[Tt]roops)\b"
)


def collective_actor(name: str) -> bool:
    """Prevent the generic short-name rule from inventing a person or ally."""
    return bool(_COLLECTIVE.search(name))


def conflict_claim(sentence: str) -> tuple[str, str, str] | None:
    """Only a whole assertion can pair a location with an event or its residents."""
    if not sentence:
        return None
    if sentence[0].isupper():
        if not any(
            w in sentence
            for w in (
                " fought ",
                " participated ",
                " took ",
                " site of ",
                " occurred ",
                " broke out",
            )
        ):
            return None
        patterns = _EN_PLACE + _EN_PARTICIPATION
        residents = _EN_PARTICIPATION
    else:
        if not any(w in sentence for w in ("战", "戰", "役", "叛", "起义", "起義")):
            return None
        patterns = _ZH_PLACE + _ZH_PARTICIPATION
        residents = _ZH_PARTICIPATION
    for pattern in patterns:
        if not (m := pattern.fullmatch(sentence)):
            continue
        area, event = m["area"], m["event"]
        if (
            _MODIFIER.search(area)
            or _MODIFIER.search(event)
            or classify_label(area) not in {"region", "place"}
            or classify_label(event) != "event"
        ):
            return None
        if pattern in residents:
            return area, "居民参与", event
        return event, "发生于", area
    return None
