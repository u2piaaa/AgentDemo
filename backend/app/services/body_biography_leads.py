"""Read a dated house office or membership from one complete biographical sentence."""

import re

from app.services.body_terms import valid_house

_HAN = r"[\u3400-\u9fff]"
_NAME = rf"{_HAN}{{1,6}}[·•・]{_HAN}{{1,6}}?"
_WORD = r"[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ’'-]{1,24}"


def _note(content: str) -> str:
    return rf"(?:（{content}）|\({content}\))"


_TRANSLATION = _note(rf"{_WORD} (?:[IVX]{{1,6}} )?{_WORD}")
_BYNAME = _note(rf"(?:the )?{_WORD}(?: {_WORD}){{0,2}}")
_RANK = r"(?:[国國]王|女王|[亲親]王|王子|公主|夫人|[公侯伯子男]爵|爵士)"
_ASIDE = rf"[,，] *(?:被[称稱][为為]|人[称稱]){_HAN}{{2,8}}(?:{_BYNAME})? *[,，]"

# Neither an office in somebody else's reign nor membership during it
# establishes that the person left office or ceased to be a member.
_ERA_NAME = rf"(?:(?![的与與和或及是曾在]){_HAN}){{1,8}}"
_REIGN = (
    rf"{_ERA_NAME}[一二三四五六七八九十]世(?:[统統]治|在位|[执執]政)"
    r"(?:[时時]期|期[间間]|[初中晚后後]期)"
)
_PAST = (
    rf"(?:{_ERA_NAME}(?:征服|建[国國]|之[战戰]|[战戰][争爭]|起[义義])(?:之)?前"
    rf"|[历歷]史上(?:生活在{_ERA_NAME}(?:世[纪紀]|[纪紀]元|[时時]代))?)"
)
_CO_OFFICE = rf"{_ERA_NAME}(?:之王|(?:城|堡|[岛島]|港|郡)(?:公爵|伯爵|[领領]主))[和与與兼及、]"
# An appended parentage clause can follow a complete historical role. It
# supplies context only. Do not resolve that pronoun to a second graph edge.
_PARENT_ASIDE = (
    rf"[,，] *[他她]是(?:{_ERA_NAME}(?:城|堡|[岛島]|港|郡)[领領]主)?{_NAME}"
    rf"{_RANK}?的(?:[长長次幼独獨]|第[一二三四五六七八九十])?(?:[儿兒]子|女[儿兒]|子|女)"
)
_DECLARATION = re.compile(
    rf"(?P<person>{_NAME})(?: *{_TRANSLATION})?(?: *{_RANK})?"
    rf"(?: *(?:(?P<aside>{_ASIDE})|[,，]))? *是"
    rf"(?:(?P<reign>{_REIGN})|(?P<past>{_PAST}))的?(?:一[名位])?"
    rf"(?:{_CO_OFFICE})?(?P<house>{_HAN}{{1,10}}家族)的?"
    r"(?:(?P<head>族[长長]|家主)|(?:一[名位])?(?:[男女]性)?成[员員]|一[员員])"
    rf"(?:{_PARENT_ASIDE})?"
)
_UNSAFE = re.compile(
    r"[据據][传傳]|提[议議]|扮演|自封|[传傳][闻聞言]|假[称稱]|冒充|可能|疑似|指控|"
    r"[拟擬未非不]|[计計][划劃畫]|假[设設]|希望|暗示|支持|[听聽][说說]|"
    r"冒牌|假冒|冒名|[伪偽]造|代理|代任|候[选選]|[临臨][时時]|[暂暫]代|名[义義]上"
)


def biography_claim(sentence: str) -> tuple[str, str, str] | None:
    """The caller retains the whole original sentence and checks speech and uncertainty."""
    if len(sentence) > 200 or "家族" not in sentence:
        return None
    match = _DECLARATION.fullmatch(sentence)
    if (
        not match
        or _UNSAFE.search(sentence)
        or match["house"].startswith(("前", "原任", "新任", "旧任", "舊任"))
        or not valid_house(match["house"])
    ):
        return None
    # Ordinary short forms already have a parser that also handles continuation clauses.
    if match["past"] in ("历史上", "歷史上") and not match["aside"]:
        return None
    if match["head"]:
        predicate = "时任族长" if match["reign"] else "曾任族长"
    else:
        predicate = "当时隶属于" if match["reign"] else "曾隶属于"
    return match["person"], predicate, match["house"]
