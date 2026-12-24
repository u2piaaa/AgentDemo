"""Bounded query planning. No model, user data cache or external calls."""
import re

from app.services.identifier_matching import identifiers


def focus(query: str) -> str:
    """Keep a trailing question ahead of pasted history or formatting instructions."""
    if identifiers(query) or not re.search(r"[\u3400-\u9fff]", query):
        return query
    header, sep, last = query.strip().rpartition("\n")
    if sep and 4 <= len(last) <= 180 and re.search(
        r"(?:根据|基于|使用|请|仅|只)[^\n]{0,40}(?:回答|输出|作答|给出|回复)", header
    ):
        return last.strip()
    parts = [s.strip() for s in re.split(r"(?<=[？?])", query) if s.strip()]
    if len(parts) < 2 or len(query) <= 32:
        return query
    # Preserve parallel questions. For a long series, prioritize the latest one
    # in the lexical channel, while retaining its nearest antecedent.
    if len(parts[-1]) < 12:
        return parts[-1].rstrip("？?") + " " + parts[-2][-48:].rstrip("？?")
    return query


def keyword_order(query: str) -> str:
    if len(query) < 24 or "？" not in query:
        return query
    questions = [s.strip() for s in query.split("？") if s.strip()]
    if len(questions) < 2:
        return query
    return "？".join(reversed(questions))


_EN_LINK = re.compile(
    r"\b(?:who|what|where|which|when|whose|how many|how long)\b.*"
    r"\b(?:that|who|whose|which|where|in which|of the|by the|from the|for the|"
    r"born|based|located|named|founded|directed|written|played|released)\b", re.I,
)
_MANY = re.compile(
    r"\b(?:compare|comparison|both|either|between|respectively|earlier|later|"
    r"before|after|more than|difference|how many|total|across)\b|对比|比较|各自|"
    r"区别|分别|先后|综合|汇总|哪[个家项]更|总共|一共|多个|所有", re.I,
)
_HAN_LINK = re.compile(r"(?:的[^，。？]{2,16}){2}|(?:谁|哪个).{2,24}(?:负责|创办|执导|主演|所在)")
_ENTITY = re.compile(r"\b[A-Z][a-zA-Z]{2,}(?:[ -](?:(?:of|the|and) )?[A-Z][a-zA-Z]{2,}){0,3}\b")
_NOISE = {"the", "this", "that", "when", "what", "where", "which", "other", "these",
          "there", "while", "with", "from", "after", "before", "however", "also", "during",
          "first", "about", "more", "some", "they", "most", "their", "only", "each"}


def relational(query: str) -> bool:
    return len(query) <= 512 and bool(_EN_LINK.search(query) or _HAN_LINK.search(query))


def broad(query: str) -> bool:
    return bool(_MANY.search(query) or relational(query))


def evidence_limit(query: str) -> int:
    if identifiers(query) or len(query) > 512:
        return 4
    return 8 if _MANY.search(query) else 6 if relational(query) else 4


def anchors(query: str, sources: list[str]) -> list[str]:
    """Extract short, literal candidate names. They can only issue a scoped local lookup."""
    names = []
    for text in sources:
        for match in re.finditer(r"《([^《》\n]{2,30})》|[“「]([\u3400-\u9fff]{2,12})[」”]", text):
            value = match[1] or match[2]
            if value not in query and value not in names:
                names.append(value)
        if not re.search(r"[a-zA-Z]", query):
            continue
        for match in _ENTITY.finditer(text):
            value = re.sub(r"^(?:The|This|During|In|After) ", "", match[0])
            if (len(value) < 5 or len(value) > 46 or value.lower() in _NOISE
                    or value.lower() in query.lower() or value in names):
                continue
            names.append(value)
    # Multiword names have fewer accidental matches than isolated capitalized words.
    return sorted(names, key=lambda s: " " not in s)[:5]


def unique_first(hits, width: int):
    """Make room for other sources, then let a document contribute another passage."""
    seen, front, tail = set(), [], []
    for hit in hits:
        if hit.document_id in seen or len(front) >= width:
            tail.append(hit)
        else:
            front.append(hit)
            seen.add(hit.document_id)
    return front + tail
