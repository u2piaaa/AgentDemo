"""Resolve Chinese holding clauses against literal objects from the same document."""

import re

_HOLDING = {"手持", "持有", "佩戴", "佩带", "佩帶", "挥舞", "揮舞"}
_DESCRIPTOR = re.compile(r"(?:[佩族钢鋼宝寶巨神][剑劍]|[宝寶]刀|家[传傳][兵武]器)")
_DURATION = re.compile(
    r"(?:已有|已[经經]|[长長][达達]|整整|足足|[达達共近约約])?"
    r"[零〇一二两兩三四五六七八九十百千万萬几幾数數多半]{1,8}[余餘]?[个個]?"
    r"(?:年|月|周|日|天|夜|[时時]辰|小[时時]|刻[钟鐘])(?:之久|有?[余餘])?$"
)
_AT = re.compile(r"[在于於]")
_UNSAFE = re.compile(r"[的或和与與給给被让讓不没沒未]|[仿複复][品製制]|[转轉]交|[赠贈]")


def holding_stem(verb: str, fragment: str) -> str:
    """Keep a temporal suffix out of the name, even in a sentence fragment."""
    if verb not in _HOLDING:
        return fragment
    if period := _DURATION.search(fragment):
        stem = fragment[: period.start()]
    elif fragment.endswith(("时", "時")) and _DESCRIPTOR.match(fragment) and len(fragment) > 4:
        stem = fragment[:-1]
    else:
        return fragment
    return stem if len(stem) >= 2 and not _DESCRIPTOR.fullmatch(stem) else ""


def held_item(verb: str, phrase: str, known: dict[str, str]) -> tuple[str, str] | None:
    """Only shorten a target to an independently typed name at a grammatical boundary.

    Unmodified names still go through the caller's strict endpoint classification.
    The text of an existing object alone is never used as a prefix match.
    """
    if verb not in _HOLDING or not 2 <= len(phrase) <= 32 or _UNSAFE.search(phrase):
        return None
    body = phrase[1:] if phrase.startswith(("着", "著")) else phrase
    marker = _DESCRIPTOR.match(body)
    name = body[marker.end() :] if marker else body
    # A name can contain a preposition. Test the longest spelling against
    # the grammar once. Never fall back to a shorter homonym on failure.
    end = next((i for i in range(len(name), 1, -1) if name[:i] in known), 0)
    if end:
        name, tail = name[:end], name[end:]
        if known[name] != "object":
            return None
        if tail and not (_DURATION.fullmatch(tail) or (len(tail) >= 3 and _AT.match(tail))):
            return None
    elif name != phrase or _AT.search(name) or _DURATION.search(name):
        return None
    if len(name) < 2 or _DESCRIPTOR.fullmatch(name):
        return None
    return ("曾手持" if verb == "手持" else "持有"), name
