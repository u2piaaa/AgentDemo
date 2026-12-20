"""Conservative directed edges for handover notes and engineering documents."""

import re

# A project-type suffix on both ends distinguishes a dependency from two
# arbitrary co-occurring names. Only whole, present-tense statements qualify.
_ZH = r"([一-鿿A-Za-z0-9_-]{2,16}?(?:项目|服务|组件|模块|系统|应用))"
_EN = r"([A-Z][\w-]{1,25}(?: [A-Z][\w-]{1,25}){0,2} (?:Project|Service|Component|Module|System))"
_DEPENDS = (re.compile(rf"{_ZH}依赖(?:于)?{_ZH}"), re.compile(rf"{_EN} depends on {_EN}"))
_PERSON = r"([一-鿿]{2,4}|[A-Z][a-z-]{1,24}(?: [A-Z][a-z-]{1,24}){1,3})"
_OWNERS = (
    re.compile(rf"{_ZH}的(?:负责人|维护人)(?:是|为){_PERSON}"),
    re.compile(rf"{_ZH}由{_PERSON}(?:负责|维护)"),
    re.compile(rf"{_EN} is (?:maintained|owned|managed) by {_PERSON}"),
)
_AMBIGUOUS = re.compile(
    r"原先|之前|曾经|原本|临时|未来|打算|预计|待定|待确认|未知|待补充|另行|未定|暂无|后来|如果|原来|"
    r"这些|部分|多个|其他|以及|任何|所有|负责团队|负责人选|运维|团队|部门|小组|同事|其他人|不详|"
    r"等人|暂代|在任|计划中|之一|或|二选一|仅为|^(?:旧|曾|请|据|除|当|本|任一|假|示例|例子|待|原有)|"
    r"(?:服务|项目|系统|组件|应用|模块)(?:和|与|及|或|等|还)|"
    r"\b(?:Former|New|Old|If|Example|Future|Unknown|Nobody|Staff|Team|Someone|Not Assigned)\b",
    re.I,
)


def project_claim(sentence: str) -> tuple[str, str, str, str, str] | None:
    """Return subject, predicate, object and their graph types, never inferred links."""
    if not any(word in sentence for word in ("依赖", "负责", "维护", "depends on", " by ")):
        return None
    if _AMBIGUOUS.search(sentence):
        return None
    for pattern in _DEPENDS:
        if m := pattern.fullmatch(sentence):
            if m[1].casefold() != m[2].casefold():
                return m[1], "依赖", m[2], "group", "group"
    for pattern in _OWNERS:
        if m := pattern.fullmatch(sentence):
            if not re.search(r"[和与及或]|等$|^(?:某人|员工|同学|经理|一名)", m[2]):
                return m[1], "负责人", m[2], "group", "person"
    return None
