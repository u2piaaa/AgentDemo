"""Literal, current house insignia and words. No inferred ownership from a title."""

import re
from collections.abc import Callable, Iterator

from app.services.body_terms import classify_label

_LIMIT = 480
_TRIGGER = re.compile(r"徽|[纹紋]章|族[语語]|箴言|sigil|heraldry|blazon|coat of arms|motto|words")
_PUNCT = re.compile(r"""[。！？!?；;."“”「」『』‘’'〔〕]""")
_QUOTES = {'"': '"', "'": "'", "“": "”", "‘": "’", "「": "」", "『": "』"}
# Citation punctuation is never a sentence boundary. Only these short, numbered
# references can sit between fields or before an independently anchored claim.
_NOTE = (
    r"〔(?:[短附脚腳旁]?[注註]\d{0,3}|\d{1,3}|S\d{1,2}E\d{1,3}|"
    r"[A-Za-z0-9\u3400-\u9fff][A-Za-z0-9\u3400-\u9fff -]{0,35}· ?"
    r"(?:Ch\. ?[1-9]\d{0,3}|第[1-9]\d{0,3}章))〕"
)
_NOTES = re.compile(rf"(?:[ \t]*{_NOTE}){{1,3}}")
_QUALIFIER = re.compile(
    r"[传傳][闻聞言]|[谣謠]言|[假猜推][设設测測]|否[认認]|草稿|\b(?:rumou?rs?|drafts?|denial)\b",
    re.I,
)
_BETWEEN = rf"(?:[ \t]*{_NOTE}){{0,3}}"
_GAP = re.compile(r"""(?:[ \t]*[。.；;]|(?<=[.!][”’"']))""" + _BETWEEN + r"[ \t]*")
_NEXT_SENTENCE = re.compile(
    _BETWEEN + r"[ \t]+(?:(?:The|This|That|A|An|House|Their|Its|It|He|She|They|In|On) "
    r"|(?:However|But|Actually|Later|Subsequently),? )"
)
_POSSESSIVE = re.compile(r"[ \t]+[A-Za-zÀ-ÖØ-öø-ÿ]")
_WORD = r"[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ-]{1,30}"
_EN_OWNER = rf"House {_WORD}(?: of {_WORD}(?: {_WORD})?)?"
_HOUSE = re.compile(
    rf"(?P<zh>[\u3400-\u9fff·•・]{{1,20}}?家族)(?:（House {_WORD}）|\(House {_WORD}\))?"
    rf"|(?P<en>{_EN_OWNER})"
)
_ZH_INTRO = re.compile(
    r"[,，]?\s*是(?:一[个個支])?(?:([\u3400-\u9fff]{2,10}?)的)?(?:一[个個支])?"
    r"(?:主要|古老的?|[统統]治)?(?:[贵貴]族)?家族(?:之一)?(?=[,，]|$)"
)
_EN_INTRO = re.compile(
    r" is (?:a|an) (?i:(?:(?:great|noble|minor|ancient|ruling) )?house)"
    rf"(?: (?:of|in|from) (?:the )?(?!House ){_WORD}(?: {_WORD})?)?(?=,|$)"
)
_ZH_PRONOUN = r"(?:其|[他它][们們]的?)"
_ZH_CREST = r"(?:家族的?)?(?:家徽|族徽|徽章|[纹紋]章)"
_ZH_WORDS = r"(?:家族的?)?(?:族[语語]|箴言)"
_EN_CREST = r"(?:sigil|blazon|heraldry|coat of arms)"
_EN_SHOWS = r"(?:is|shows|depicts|consists of)"
_EN_WORDS = r"(?:house )?words"
_EN_MOTTO = r"(?:(?:official|house) )?motto"
_ZH_FIELD = re.compile(
    rf"({_ZH_PRONOUN})?(?:({_ZH_CREST})|{_ZH_WORDS})\s*(?:[则則]?[是为為]\s*[：:]?|[：:])\s*"
)
_EN_FIELD = re.compile(
    rf"((?:their|its) )?(?:({_EN_CREST}) {_EN_SHOWS}|{_EN_WORDS} are|{_EN_MOTTO} is) ",
    re.I,
)
_EN_OF = re.compile(
    rf"The (?:(?P<words>{_EN_WORDS})|(?P<crest>{_EN_CREST})|{_EN_MOTTO}) of "
    rf"(?P<en>{_EN_OWNER}) (?P<verb>{_EN_SHOWS}|are) "
)
_ABSENT_WORDS = re.compile(
    rf"{_ZH_PRONOUN}?{_ZH_WORDS}[则則]?(?:[书書]中)?[并並]?尚?未"
    r"(?:[在于於][书書]中)?(?:提及|[记記][载載]|公布|[显顯]示)[过過]?"
)
_ZH_NEXT = re.compile(r"[,，]\s*")
_EN_NEXT = re.compile(r",(?: (?:and )?|(?=〔))| and (?=(?:their|its) )")
_END_VALUE = re.compile(r"[,，〔]| and (?=(?:their|its) )")
_FREQUENCY = re.compile(r", which (?:are|is) (?:rarely|seldom|often) (?:mentioned|quoted|cited)")
_HISTORY = re.compile(
    r"昔日|曾|原本|[旧舊][时時]|此前|早期|[后後][来來]|改[称稱用为為换換成]|共用|合用|沿用|借用|"
    r"分支|支系|旁支|另一|待定|未知|不[详詳]|[暂暫][无無]|[废廢][弃棄止]|"
    r"\b(?:formerly|former|old|changed?|used|previously|also|shared?|joint|other|branch|"
    r"original(?:ly)?|once|historical|was|were|unofficial|supposed|alleged|apparently)\b",
    re.I,
)
_FIELDS = frozenset({"家徽", "族语"})
_CORRECTION_OPEN = re.compile(
    r"^(?:(?:但[是]?|然而|不[过過]|其[实實]|[实實][际際]上|[后後][来來]|[随隨][后後])[,， ]*"
    r"|(?:however|but|actually|later|subsequently),? +)?",
    re.I,
)
_DENIAL = re.compile(
    r"^(?:(?:[证證][实實]|[查證证]明)(?:了)?)?(?:[这這那][一种種个個]?|[此该該]|上述|以上)"
    r"(?:[说說]法|[描陳陈叙敘]述|[传傳]言|[记記][载載])?(?:[后後][来來])?"
    r"(?:[现現]?已[經经]?|曾)?(?:被|遭到?)?(?:只?是|[为為])?"
    r"(?:否[认認定]|澄清|[证證][伪偽]|[谣謠]言|[误誤][传傳]|[传傳][闻聞]|不[实實]|[错錯][误誤])|"
    r"^(?:this|that|the|it)(?: (?:claim|statement|description|report|account|information))? "
    r"(?:(?:is|was|has been|had been) )?(?:later |subsequently )?(?:a )?"
    r"(?:denied|disputed|rejected|debunked|incorrect|false|untrue|rumou?r)\b",
    re.I,
)
_FIELD_NAME = re.compile(
    rf"({_ZH_CREST}|\b{_EN_CREST}\b)|{_ZH_WORDS}|格言|\b(?:words|motto)\b",
    re.I,
)
_WHEN = r"(?:[后後][来來]|[现現]已|此[后後]|[随隨][后後])?(?:已[经經]?|曾)?(?:被|遭到?)?"
_CHANGE = r"(?:改[为為换換用成]|更[换換]|[废廢][弃棄止]|[换換]成|合用|共用)"
_AUX = r"(?:(?:was|were|is|are|has been|have been|have) )?(?:later |subsequently |since )?"
_VERB = r"(?:changed|replaced|shared|adopted|abandoned|denied|disputed|rejected)\b"
_NAMED_CHANGE = re.compile(
    rf"^(?:[该該]家族的?|{_ZH_PRONOUN})?(?:{_ZH_CREST}|{_ZH_WORDS}|(?:家族)?格言)"
    rf"{_WHEN}(?:{_CHANGE}|取代|[并並]?非|不再是|不是|否[认認]|"
    r"(?:存疑|尚?未[获獲经經]?(?:[确確][认認定]|[证證][实實]))(?=$|[,，]))|"
    rf"^(?:their|its|this|that|the) (?:{_EN_CREST}|{_EN_WORDS}|{_EN_MOTTO}) "
    rf"{_AUX}(?:{_VERB}|(?:false|not|no longer)\b)",
    re.I,
)
_ACTION_FIRST = re.compile(
    rf"^(?:[该該]家族|其|[他它][们們])?{_WHEN}(?:{_CHANGE}|否[认認])|"
    rf"^(?:they|it) {_AUX}{_VERB}",
    re.I,
)


def invalidated_fields(following: str) -> frozenset[str]:
    """Only an immediately adjacent correction can retract the current declarations."""
    start = _CORRECTION_OPEN.match(following).end()
    line = re.split(r"[。！？!?；;.\r\n]", following[start : start + _LIMIT], maxsplit=1)[0]
    if _DENIAL.match(line):
        return _FIELDS
    if named := _NAMED_CHANGE.match(line):
        # Do not include a later contrast ("the motto changed, the sigil remains").
        subject = _FIELD_NAME.search(named[0])
        return frozenset({"家徽" if subject[1] else "族语"})
    if action := _ACTION_FIRST.match(line):
        tail = re.split("[,，]", line[action.end() :], maxsplit=1)[0].strip()
        targets = frozenset("家徽" if m[1] else "族语" for m in _FIELD_NAME.finditer(tail))
        if targets:
            return targets
        if (
            not tail
            or re.search(_CHANGE + r"$", action[0])
            or re.match(
                r"^(?:了?(?:[该該此]|[这這]一?)(?:[说說]法|[传傳]言)|it\b|(?:this|that|the) claim\b|by |with )",
                tail,
                re.I,
            )
        ):
            return _FIELDS
        return frozenset()
    marker = _ZH_FIELD.match(line) or _EN_FIELD.match(line)
    if marker:
        return frozenset({"家徽" if marker[2] else "族语"})
    return frozenset()


_ZH_IMAGE = re.compile(r"[\u3400-\u9fff]{2,40}")
_ZH_VISUAL = re.compile(r"[色底银銀金红紅黄黃蓝藍紫白黑灰青绿綠棕橙赤碧铜銅]")
_EN_IMAGE = re.compile(r"[a-zA-Z][a-zA-Z'’-]*(?: [a-zA-Z][a-zA-Z'’-]*){1,19}")
_COLOR = (
    r"(?:red|gold(?:en)?|silver|white|black|blue|purple|green|yellow|orange|grey|gray|"
    r"brown|crimson|scarlet|azure|argent|gules|sable)"
)
_EN_VISUAL = re.compile(rf"\b(?:{_COLOR}|field|background)\b", re.I)
_SHIELD = re.compile(
    rf", (?:(?:over|under|on|above|below) (?:(?:a|an|the) )?{_COLOR}(?: (?:field|base|chief))?"
    rf"|surrounded by (?:a|an) {_COLOR} (?:base(?: and chief)?|chief|border|bordure)"
    rf"|(?:casting {_COLOR} shadows?|breathing {_COLOR} (?:flames?|fire)) on {_COLOR}"
    rf"|{_COLOR} on {_COLOR}|with a (?:fire|flame) (?:on|at) the top"
    rf"|outlined against (?:a|an) {_COLOR} (?:disc|disk|circle|moon|sun|star) on (?:a|an) {_COLOR} (?:field|background))",
    re.I,
)
_NOT_IMAGE = re.compile(
    r"家族|族[语語]|本人|旗手|君主|[曾是为為但或已被]|[领領]主|使用|持有|代表|[传傳]承|改[变變]|[的色底]$|"
    r"\b(?:house|shares?|and their|their|his|her|says?|said|named|family|is|are|uses?|withheld|"
    r"belongs?|became|has|have|had|displays?|adopted|replaced?|represents?|claims?|by|but|worn|"
    r"or|sometimes|possibly|that|which|who|whose|shows?)\b",
    re.I,
)
_LITERAL = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ\u3400-\u9fff ,，、'’\-]{2,95}[。！!.]?")
_NOT_WORDS = re.compile(
    r"家族|\bHouse\b|^(?:[无無]|未知|不[详詳]|待定|[暂暫][无無]|未明|unknown|none|unrecorded|"
    r"(?:none|nothing|not yet) known)[。.]?$",
    re.I,
)
_PLAIN = re.compile(
    r"[\u3400-\u9fff]{2,16}|[A-Z][A-Za-z'-]+(?: (?:[A-Z][A-Za-z'-]+|the|of|and|to|in|for)){1,7}"
)


def _chunk(line: str, base: int, start: int, end: int) -> Iterator[tuple[int, str]]:
    if start < 0 or end - start > _LIMIT:
        return
    if note := _NOTES.match(line, start, end):
        if _QUALIFIER.search(note[0]):
            return
        start = note.end()
    chunk = line[start:end].strip()
    if chunk:
        yield base + line.index(chunk, start, end), chunk


def _sentences(text: str, *, reading: bool = False) -> Iterator[tuple[int, str]]:
    """Keep quotes intact, including punctuation inside an English motto."""
    offset = 0
    closing = fence = ""
    notes = 0
    for line in text.splitlines(keepends=True):
        base, offset = offset, offset + len(line)
        stripped = line.lstrip()
        if fence:
            if stripped.startswith(fence):
                fence = ""
            continue
        if stripped.startswith(("~~~", "\x60\x60\x60")):
            fence = stripped[:3]
            continue
        if stripped.startswith((">", "#")):
            continue
        start = -1 if closing or notes else 0
        for mark in _PUNCT.finditer(line):
            i, char = mark.start(), mark[0]
            if char == "〔":
                notes += 1
            if notes:
                if char == "〕":
                    notes -= 1
                continue
            if (
                char in "'’"
                and i
                and line[i - 1].isalpha()
                and (
                    i + 1 < len(line)
                    and line[i + 1].isalpha()
                    or line[i - 1] in "sS"
                    # Reading unconfirmed passages can favor closing quotes
                    # around parallel titles. Do not change attribution parsing.
                    and (char != closing or (not reading and _POSSESSIVE.match(line, i + 1)))
                )
            ):
                continue  # A name, a singular possessive or a plural possessive.
            if closing:
                if char == closing:
                    closing = ""
                    if i and line[i - 1] in ".!" and _NEXT_SENTENCE.match(line, i + 1):
                        yield from _chunk(line, base, start, i + 1)
                        start = i + 1
                continue
            if char in _QUOTES:
                closing = _QUOTES[char]
                continue
            if char not in "。！？!?；;.":
                continue
            if char not in "?？":
                yield from _chunk(line, base, start, i)
            start = i + 1
        if not closing and not notes:
            yield from _chunk(line, base, start, len(line))


def _fields(
    clause: str,
    pos: int,
    zh: bool,
    *,
    implicit: bool,
    seen: set[str],
    uncertain: re.Pattern[str],
    owner_field: re.Match[str] | None = None,
):
    """Validate the entire declaration before releasing either field."""
    fields = []
    roles = set()
    outside = clause
    while pos < len(clause):
        marker = owner_field or (_ZH_FIELD if zh else _EN_FIELD).match(clause, pos)
        owner_field = None
        if not marker:
            return None
        if implicit and not marker[1] and not (zh and clause.startswith("家族", pos)):
            return None
        implicit = False
        role = "家徽" if marker[2] else "族语"
        if role in seen or role in roles:
            return None
        roles.add(role)
        start = marker.end()
        closing = _QUOTES.get(clause[start : start + 1])
        if closing:
            if role != "族语":
                return None
            start += 1
            end = clause.find(closing, start)
            if end < 0:
                return None
            value = clause[start:end]
            if not _LITERAL.fullmatch(value) or not any(c.isalpha() for c in value):
                return None
            # A motto can contain an imperative or a negation. Only the exact
            # quoted literal is excluded from the ordinary uncertainty check.
            outside = clause[:start] + clause[end:]
            stop = end + 1
        else:
            separator = _END_VALUE.search(clause, start)
            stop = separator.start() if separator else len(clause)
            if separator and separator[0] == "〔":
                stop = len(clause[:stop].rstrip())
            value = clause[start:stop]
            if role == "家徽":
                shape, visual = (_ZH_IMAGE, _ZH_VISUAL) if zh else (_EN_IMAGE, _EN_VISUAL)
                if not shape.fullmatch(value) or _NOT_IMAGE.search(value):
                    return None
                if not zh and (detail := _SHIELD.match(clause, stop)):
                    stop = detail.end()
                    value = clause[start:stop]
                if not visual.search(value):
                    return None
            elif not _PLAIN.fullmatch(value) or re.search(r"[的是为為]|正在|改用", value):
                return None
        if role == "族语" and _NOT_WORDS.search(value):
            return None
        if value != value.strip() or len(value) > 108:
            return None
        fields.append((role, value, start, stop))
        if note := _NOTES.match(clause, stop):
            stop = note.end()
        if stop == len(clause) or (not zh and closing and _FREQUENCY.fullmatch(clause, stop)):
            break
        separator = (_ZH_NEXT if zh else _EN_NEXT).match(clause, stop)
        if not separator or separator.end() == len(clause):
            return None
        pos = separator.end()
        if note := _NOTES.match(clause, pos):
            pos = note.end()
            while pos < len(clause) and clause[pos].isspace():
                pos += 1
            if not zh and clause.startswith("and ", pos):
                pos += 4
            if pos == len(clause):
                return None
        # Only a complete note that the words are unpublished is independent
        # of the preceding image. No open-ended exception to uncertainty.
        if zh and roles == {"家徽"} and _ABSENT_WORDS.fullmatch(clause, pos):
            outside = clause[:pos]
            break
    if uncertain.search(outside) or _HISTORY.search(outside):
        return None
    seen.update(roles)
    return fields


def heraldry(
    text: str, *, is_house: Callable[[str], bool], uncertain: re.Pattern[str], limit: int
) -> list[dict]:
    """Bind at most two consecutive fields to one explicit, nearby owner."""
    if ("家族" not in text and "House " not in text) or not _TRIGGER.search(text):
        return []
    results = []
    keys = set()
    sentences = iter(_sentences(text))
    pending = None
    while current := pending or next(sentences, None):
        first, clause = current
        pending = None
        owner_field = _EN_OF.match(clause)
        head = owner_field or (None if _ZH_FIELD.match(clause) else _HOUSE.match(clause))
        if not head:
            continue
        house = head["en"] or head["zh"]
        zh = not head["en"]
        if not is_house(house):
            continue
        pos, seen = head.end(), set()
        intro = (_ZH_INTRO if zh else _EN_INTRO).match(clause, pos)
        if owner_field:
            verb = owner_field["verb"]
            if (verb == "are") != bool(owner_field["words"]) or (
                not owner_field["crest"] and verb not in {"are", "is"}
            ):
                continue
            pos = 0
        elif intro:
            if zh and intro[1] and intro[1] != "古老":
                area = intro[1]
                if "家族" in area or classify_label(area) not in {"place", "region"}:
                    continue
            pos = intro.end()
            if pos < len(clause):
                pos += 1
                while pos < len(clause) and clause[pos].isspace():
                    pos += 1
        elif zh:
            pos += clause.startswith("的", pos)
        elif clause.startswith(("'s ", "’s "), pos):
            pos += 3
        else:
            continue
        if not intro and pos == len(clause):
            continue
        fields = _fields(
            clause, pos, zh, implicit=False, seen=seen, uncertain=uncertain, owner_field=owner_field
        )
        if fields is None:
            continue
        # Keep the adjacent fields together until their immediate qualification
        # is known. A change to the first one may follow the second one.
        entries = [(first, *field) for field in fields]
        end = first + len(clause)
        while len(seen) < 2 and (pending := next(sentences, None)):
            base, clause = pending
            if base + len(clause) - first > _LIMIT or not _GAP.fullmatch(text, end, base):
                break
            continues = "家徽" in seen and text[end:base].strip() in {";", "；"}
            extra = _fields(clause, 0, zh, implicit=not continues, seen=seen, uncertain=uncertain)
            if not extra:
                break
            entries.extend((base, *field) for field in extra)
            end = base + len(clause)
            pending = None
        gap = _GAP.match(text, end)
        rejected = invalidated_fields(text[gap.end() : gap.end() + _LIMIT]) if gap else frozenset()
        for base, role, value, start, stop in entries:
            if role in rejected:
                continue
            key = house.casefold(), role, value.casefold()
            if key in keys:
                continue
            keys.add(key)
            results.append(
                {
                    "left": house,
                    "left_kind": "house",
                    "predicate": role,
                    "right": value,
                    "right_kind": "object" if role == "家徽" else "culture",
                    "start": first,
                    "end": base + stop,
                    "right_start": base + start,
                }
            )
            if len(results) >= limit:
                return results
    return results
