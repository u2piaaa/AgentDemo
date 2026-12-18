"""One definition of a complete identifier for SQL, quotations and history."""

import re

from sqlalchemy import func, or_


# A similar-looking ticket must never outrank a precise identifier.
# Do not cut a date or version into a shorter code (Release-2026-12, SDK-24.1).
# Keep full-width digits distinct, but count them as part of a number in both engines.
_CODE_LEFT = r"(?<![a-z0-9０-９])"
_CODE_RIGHT = r"(?![a-z0-9０-９]|[._-][0-9０-９])"
IDENTIFIER = re.compile(
    _CODE_LEFT + r"[a-z][a-z0-9]{1,18}[-_][0-9０-９]{2,12}" + _CODE_RIGHT, re.I | re.ASCII
)
MAX_KEYWORD_TERMS = 32


def identifiers(query: str) -> tuple[str, ...]:
    """Keep explicit codes within the lexical budget, even late in a long question."""
    if "-" not in query and "_" not in query:
        return ()
    codes = {}
    for match in IDENTIFIER.finditer(query):
        codes[match[0].casefold()] = None
        if len(codes) == MAX_KEYWORD_TERMS:
            break
    return tuple(codes)


def evidence_identifiers(title: str, content: str) -> set[str]:
    """Only the displayed title and excerpt count, without the query term cap."""
    return {
        match[0].casefold()
        for field in (title, content)
        for match in IDENTIFIER.finditer(field)
    }


def identifier_match(codes: tuple[str, ...], *fields):
    """Constrain SQL candidates before the shortlist. CJK text may touch a code."""
    pattern = _CODE_LEFT + "(?:" + "|".join(map(re.escape, codes)) + ")" + _CODE_RIGHT
    return or_(*(func.lower(field).regexp_match(pattern) for field in fields))


def identifier_offset(text: str, codes: tuple[str, ...]) -> int | None:
    return next(
        (match.start() for match in IDENTIFIER.finditer(text) if match[0].casefold() in codes),
        None,
    )


def identifier_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    """Trim apparent codes at a slice boundary if the source disagrees."""
    end = min(len(text), end)
    if not start and end == len(text):
        return start, end
    left, right = start, end
    for visible in IDENTIFIER.finditer(text[start:end]):
        first, last = start + visible.start(), start + visible.end()
        # Only these matches can have lost a neighbour, including the digit
        # after the dot in a version cut immediately after "SDK-24.".
        if first != start and last < end - 1:
            continue
        whole = IDENTIFIER.match(text, first)
        if whole and whole.end() == last:
            continue
        # Retest with the real left neighbour but the slice's right edge.
        if first == start and not IDENTIFIER.match(text, first, end):
            left = last
        else:
            right = first
    return left, right
