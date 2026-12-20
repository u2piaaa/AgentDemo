"""Short English introductions with a named house, officer or weapon.

The caller checks the literal spans, possible uncertainty and endpoint types.
Each pattern consumes the complete sentence, including any allowed apposition.
"""

import re

_WORD = r"[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ-]{1,30}"
_TITLE = r"(?:Ser|Sir|Lord|Lady|Prince|Princess|King|Queen|Captain|Commander)"
_LABEL = rf"(?!(?:{_TITLE}|The|An|Some|Another|House|His|Her|Our|Their|This|That|It|He|She|They)\b){_WORD}"
_PERSON = rf"(?:{_TITLE} )?({_LABEL} (?:[IVX]{{1,6}} )?{_WORD})"
_HOUSE = rf"(House {_WORD})"
_OFFICE = re.compile(
    rf"{_PERSON} (is|was) a knight of {_HOUSE}"
    rf"(?:, the (?:sister|brother) of {_WORD}(?: and {_WORD})? {_WORD})?"
)
_SIBLING = re.compile(
    rf"{_PERSON} (?:is|was) the (?:older|elder|younger|eldest|youngest) (brother|sister) of {_PERSON}"
    r" and one of (?:his|her|their) (?:most )?(?:(?:loyal|trusted|close|respected)(?: and "
    r"(?:loyal|trusted|close|respected))? )?(?:advis[eo]rs|friends|allies|councillors|commanders|supporters|officers)"
    rf"(?: in (?:the )?{_WORD} (?:army|armies|forces|guard|fleet))?"
    rf"(?: during (?:the )?(?:{_WORD} )?(?:War|Rebellion|Siege|Battle)(?: of (?:the )?{_WORD}(?: {_WORD}){{0,2}})?)?"
)
_ITEM = rf"({_LABEL}(?:(?:['’]s)? {_WORD})?)"
_TYPE = r"(?:weapon|sword|longsword|greatsword|blade|dagger|axe|spear|shield)"
_DEFINITION = rf"an? (?:(?:(?:{_WORD}|[a-z]{{2,20}}) )?steel |silver |iron |bronze )?{_TYPE}"
_ANCESTRAL = re.compile(
    rf"{_ITEM} (is|was) (?:{_DEFINITION} (?:that|which) (is|was) )?the ancestral {_TYPE} of {_HOUSE}"
)
_OWNED = re.compile(
    rf"{_ITEM} (is|was) {_DEFINITION} (?:(?:that|which) (is|was) )?owned by {_PERSON}"
)


def household_claim(sentence: str) -> tuple[str, str, str] | None:
    """Do not infer kinship from service, or present ownership from historic use."""
    if " knight of House " in sentence and (m := _OFFICE.fullmatch(sentence)):
        return m[1], "曾任家族骑士" if m[2] == "was" else "家族骑士", m[3]
    if " and one of " in sentence and (m := _SIBLING.fullmatch(sentence)):
        return m[3], "兄弟" if m[2] == "brother" else "姐妹", m[1]
    if " ancestral " in sentence and (m := _ANCESTRAL.fullmatch(sentence)):
        if m[2] == "was" and m[3] == "is":
            return None
        return m[4], "昔日祖传器物" if "was" in m.groups()[1:3] else "祖传器物", m[1]
    if " owned by " in sentence and (m := _OWNED.fullmatch(sentence)):
        if m[2] == "was" and m[3] == "is":
            return None
        return m[4], "曾持有" if "was" in m.groups()[1:3] else "持有", m[1]
    return None
