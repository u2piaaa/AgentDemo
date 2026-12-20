"""Resolve heraldic statements in the opening paragraph of a house article.

The heading can disambiguate a name already spelled out as the introductory
subject. It can never replace that subject in an evidence span.
"""

import re
from collections.abc import Callable

from app.services.body_heraldry import _GAP, _fields, _sentences, invalidated_fields
from app.services.body_terms import classify_label

_NAME = r"[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ-]{1,30}"
_HAN = r"[\u3400-\u9fff]"
_OPEN = re.compile(
    r"\A[ \t\r\n]{0,32}(?:#{1,3} [^\r\n]{1,100}\r?\n[ \t\r\n]{0,20})?([^\r\n]{1,681})"
)
_TRANSLATION = re.compile(
    rf"^(?:（House[ _]{_NAME}(?: of [A-Z][A-Za-z’' -]{{1,32}})?）"
    rf"|\(House[ _]{_NAME}(?: of [A-Z][A-Za-z’' -]{{1,32}})?\))?[,，]?是"
)
_GENERIC = re.compile(
    r"“守[护護]家族”|的家族|(?:主要|古老|重要|[统統]治|[贵貴]族|守[护護])家族|[,，]家族族堡"
)
_UNSAFE = re.compile(
    r"""[“”「」『』"：:；;?!？！<>】\x60\x00]|[传傳][闻聞]|[支分]系|分支|旁支|共同|追[随隨]|"""
    r"盟友|下文|以下|介[绍紹]|描述|[叙敘]述|下[条條]|[转轉]向|[骑騎]士[团團]|[团團]体|[组組][织織]|"
    r"[战戰][团團]|[团團][队隊]|[对對]手|[敌敵]人|[联聯]盟|[仆僕]从|[信使]者|[教公商]会|[宾賓]客|"
    r"族[长長]|子女|儿子|女[儿兒]|妻子|父[亲親]|母[亲親]|[变變]更|[旧舊]徽|家徽|族徽|[纹紋]章|"
    r"另[一有]|[旧舊]称|[声聲]称|[现現][为為]|[改沿借共合]用|[改换換]成|[其该該]中|"
    r"\b(?:son|daughter|wife|widow|founder|changed?|other|sigil|motto|replaced|"
    r"his|hers?|this family|another family|branch|branches|either|they say|army|guard|"
    r"allies|rivals?|order|guild|ambassadors?|envoys?|visitors?|captains?|council|guilds|"
    r"company|companions?|mentioned|describes?|introduc(?:e|es|ed)|following|the next|"
    r"next entry|clans?|delegations?|individuals?|knights?|instead)\b",
    re.I,
)
_ZH_SEAT = re.compile(
    rf"^(?:[他它][们們]的|其)(?:居城|[驻駐]地)是(?:牢不可破的)?({_HAN}{{2,10}})[,，]"
)
_EN_INTRO = re.compile(
    r"^(?: of [A-Z][A-Za-z'’ -]{1,38}?)? is (?:one of the (?:[A-Za-z]+ ){0,4}[Hh]ouses\b"
    r"|an? (?:[A-Za-z]+ ){0,3}(?:house|family)\b)"
)
_ORIGINAL = re.compile(
    r"(?<=[”」』])〔[\u3400-\u9fffA-Za-z -]{1,32} · [1-9]\d{0,3} · "
    r"(?:箴言|族[语語]|格言)原文[为為][：:][ \t]*[A-Za-z][A-Za-z ,!?'’.-]{1,100}〕"
    r"(?:〔[\u3400-\u9fffA-Za-z -]{1,32} · 第[1-9]\d{0,3}章〕){0,2}"
    r"(?:(?:此外|另外)[,，]?(?:[还還]有)?(?:一句)?(?:[广廣][为為]流[传傳]的)?非正式(?:格言|箴言)[：:]"
    r"[“「][\u3400-\u9fff]{2,30}[”」](?:——[^。？！\n]{1,50})?)?$"
)


def _next_field(line: str, end: int, start: int) -> bool:
    return _GAP.fullmatch(line, end, start) is not None


def _surname_crest(clause: str, label: str) -> bool:
    return clause.startswith(
        tuple(f"The {label[6:]} {noun} " for noun in ("sigil", "blazon", "coat of arms"))
    )


def _after_seat(sentences, line: str, label: str, uncertain: re.Pattern[str]) -> bool:
    # Do not bind "their" across a second sentence. Only a repeated, literal
    # surname in the following subject can resume a named declaration.
    if len(sentences) < 3:
        return False
    seat = sentences[1][1]
    return (
        seat.startswith(("Their seat is ", "Their seat, "))
        and not uncertain.search(seat)
        and not _UNSAFE.search(seat)
        and not re.search(r"\b(?:adopted|abandoned|shared|rumored|possibly)\b", seat, re.I)
        and _surname_crest(sentences[2][1], label)
        and line.count(label) == 1
    )


def _introduced(tail: str, zh: bool, uncertain: re.Pattern[str]) -> bool:
    if zh:
        marker = _TRANSLATION.match(tail)
        if not marker:
            return False
        rest = tail[marker.end() :]
        if not re.search(r"家族|[贵貴]族", rest):
            return False
        # A following proper subject could own the pronoun. Accept only
        # continuations describing this house, its position or its domain.
        extra = re.split("[,，]", rest)[1:]
        if any(
            not re.match(
                r"(?:亦?是|[又也更][为為是]|手下封臣|封地|家族族堡|其[领領]地|世代|"
                r"地[处處]|居[于於]|坐落|[辖轄]有|[驻駐]地|[拥擁]有|[统統]治|位[于於]|"
                r"在[\u3400-\u9fff]{1,12}[前后後][更]?是)",
                part.strip(),
            )
            for part in extra
        ):
            return False
        rest = _GENERIC.sub("", rest)
        if "家族" in rest or re.search(r"[·•・]|[A-Za-z]|〔|〕", rest):
            return False
    else:
        if not _EN_INTRO.match(tail):
            return False
        rest = tail
        if re.search(r"\bHouse\b|\b(?:and|next|then) (?:the )?[A-Z]", rest):
            return False
    return not (_UNSAFE.search(rest) or uncertain.search(rest))


def lead_declarations(
    title: str, text: str, *, is_house: Callable[[str], bool], uncertain: re.Pattern[str]
) -> list[dict]:
    """Require a written subject, a single introductory assertion and contiguous fields."""
    label = title.partition("〔")[0].strip()
    zh = label.endswith("家族")
    if not (zh or re.fullmatch("House " + _NAME, label)) or not is_house(label):
        return []
    first = _OPEN.match(text)
    if not first:
        return []
    base, original = first.start(1), first[1]
    line = original
    # Never parse a truncated value or title, even if it ends on a word.
    if len(line) > 480:
        stop = max(line.rfind("。", 0, 480), line.rfind(". ", 0, 480))
        if stop < 0:
            return []
        line = line[: stop + 1]
    if not (
        "徽" in line
        or "章" in line
        or "族语" in line
        or "族語" in line
        or "箴言" in line
        or re.search(r"sigil|blazon|heraldry|words|motto|coat of arms", line)
    ):
        return []
    offset = line.find(label)
    if offset < 0:
        return []
    if offset:
        # A locative in the body can qualify the shorter entry name. A
        # different title or a named branch never licenses a parent claim.
        location = line[: offset - 1]
        if (
            not zh
            or line[offset - 1] != "的"
            or not re.fullmatch(r"[\u3400-\u9fff]{2,9}", location)
            or classify_label(location) not in {"place", "region"}
            or uncertain.search(location)
        ):
            return []
    sentences = list(_sentences(line))
    if len(sentences) < 2 or sentences[0][0] != 0:
        return []
    intro = sentences[0][1]
    if not _introduced(intro[offset + len(label) :], zh, uncertain):
        return []
    end = len(intro)
    results = []
    seen = set()
    begin = 1
    if not zh and _after_seat(sentences, line, label, uncertain):
        begin = 2
        position, seat = sentences[1]
        if not _next_field(line, end, position):
            return []
        end = position + len(seat)
    for index, (start, clause) in enumerate(sentences[begin : begin + 2]):
        if not _next_field(line, end, start):
            break
        pos = 0
        if index == 0 and zh and (seat := _ZH_SEAT.match(clause)):
            if classify_label(seat[1]) not in {"place", "region"}:
                break
            pos = seat.end()
        if not zh and index == 0 and _surname_crest(clause, label):
            pos = len("The " + label[6:] + " ")
        # A numbered translation of a quoted motto is source metadata,
        # never a second motto. Keep the citation out of the literal value.
        if (
            zh
            and (note := _ORIGINAL.search(clause))
            and not re.search(
                r"否[认認]|[改弃棄换換]用|[并並]非|此前|传闻|傳聞|谣言|謠言|[错錯][误誤]|[变變]更|存疑|曾[经經]",
                note[0],
            )
        ):
            clause = clause[: note.start()]
        if (
            not zh
            and index
            and clause.startswith(("The house words are ", "The house motto is "), pos)
        ):
            pos += 4
        fields = _fields(
            clause[pos:], 0, zh, implicit=not zh and pos == 0, seen=seen, uncertain=uncertain
        )
        if not fields:
            break
        for role, value, at, stop in fields:
            results.append(
                {
                    "left": label,
                    "left_kind": "house",
                    "right": value,
                    "right_kind": "object" if role == "家徽" else "culture",
                    "predicate": role,
                    "start": base,
                    "end": base + start + pos + stop,
                    "right_start": base + start + pos + at,
                }
            )
        end = start + len(clause)
        if len(seen) == 2:
            break
    following = original[end:].lstrip("。 .\t")
    invalid = invalidated_fields(following)
    if invalid:
        return [field for field in results if field["predicate"] not in invalid]
    if re.match(
        r"(?:但|然而|其实|其實|實則|实则|同[时時]|另[有一]|(?:其|他们的|他們的)?(?:家徽|族徽|[纹紋]章|族[语語]|家族箴言)"
        r"|(?:but|however|actually|their (?:sigil|words|motto))\b)",
        following,
        re.I,
    ):
        return []
    return results
