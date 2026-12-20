"""Explicit statements about residents, preserving both population and time scope."""

import re

from app.services.body_terms import classify_label

_WORD = r"[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ’'-]{0,29}[A-Za-zÀ-ÖØ-öø-ÿ]"
_NAME = rf"{_WORD}(?: (?:of (?:the )?)?{_WORD}){{0,5}}"
_PRESENT = r"worships?|follows?|holds? to|adheres? to|practi[cs]es?"
_PAST = r"worshipped|worshiped|followed|held to|adhered to|practi[cs]ed"
_DECLARATION = re.compile(
    r"(?:(?P<most>[Mm]ost(?: of the)?|(?:[Tt]he|[Aa]) majority of(?: the)?) |[Tt]he )?"
    r"(?:[Rr]esidents|[Ii]nhabitants|[Pp]eople|[Pp]opulation) of (?:the )?"
    rf"(?P<area>{_NAME}|north|south|east|west) "
    rf"(?:(?:still |now )?(?:{_PRESENT})|"
    rf"(?P<past>(?:once |previously |still )?(?:{_PAST})|"
    r"used to (?:worship|follow|hold to|adhere to|practi[cs]e))) "
    rf"(?:the )?(?P<faith>{_NAME})"
)
_COLLECTIVE = r"(?:residents?|inhabitants?|people|population)"
_RESIDENT = re.compile(rf"^(?:the )?{_COLLECTIVE}$|\b{_COLLECTIVE} (?:of|in|from)\b", re.I)
_NOT_NAME = re.compile(
    r"\b(?:The|Lady|Lord|Sir|Ser|Prince|Princess|King|Queen|Captain|Commander|And|Or|Not|No)\b"
)
_DIRECTION = re.compile(r"(?:north|south|east|west) of ", re.I)


def is_resident_subject(source: str) -> bool:
    """Keep an unresolved collective out of the generic named-person parser."""
    return bool(_RESIDENT.search(source))


def resident_faith(sentence: str) -> tuple[str, str, str] | None:
    """Read a whole unpunctuated sentence. Never infer a dominant religion."""
    if " of " not in sentence or not (match := _DECLARATION.fullmatch(sentence)):
        return None
    area, faith = match["area"], match["faith"]
    if len(area) > 108 or len(faith) > 108 or _NOT_NAME.search(area) or _NOT_NAME.search(faith):
        return None
    # A generic "County" or a direction relative to a named region isn't a
    # place name. Single cardinal names also occur as independent regions.
    if " " not in area and area.casefold() not in {"north", "south", "east", "west"}:
        return None
    if _DIRECTION.match(area) or classify_label(area) not in {"region", "place"}:
        return None
    if " of " in area and classify_label(area.partition(" of ")[0]) not in {"region", "place"}:
        return None
    # The wider culture class also contains languages, feasts and customs.
    if not faith.endswith((" Faith", " Gods", " God")) and not faith.startswith(
        ("Faith of ", "Gods of ", "God of ")
    ):
        return None
    if classify_label(faith) != "culture":
        return None
    predicate = "居民曾信奉" if match["past"] else "居民信奉"
    return area, ("多数" if match["most"] else "") + predicate, faith
