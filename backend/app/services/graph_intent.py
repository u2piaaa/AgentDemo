"""Recognize two explicit predicates. Never use a fuzzy match as an identity."""

from dataclasses import dataclass
import re

from app.services.body_index import normalize
from app.services.identifier_matching import identifiers
from app.services.memory_extract import sensitive


@dataclass(frozen=True)
class Intent:
    start: str
    first: tuple[str, ...]
    via: tuple[str, ...]
    second: tuple[str, ...]


# Reject historical comparisons, counterfactuals and multiple questions. These
# need a richer model of time/identity than the current-only body index has.
_UNSAFE = re.compile(
    r"以前|过去|曾经|历史上|从前|昔日|更正|之前|旧版|初版|传闻|假设|可能|是否|是不是|"
    r"比较|对比|分别|假如|若是|并非|不曾|没有|并不|[?？].+|"
    r"\b(?:formerly|previous|old|once|past|before|compare|historical|rumou?red|not|never|if)\b"
)
_INTRO = re.compile(
    r"^(?:(?:请问|请告诉我|告诉我|请帮我查(?:一下)?|我想知道|根据(?:资料|原文|原著|小说|剧集|剧版))"
    r"[,，、:：\s]*)+"
)
_HOUSE = re.compile(
    r"(?P<name>.+?)(?:所?属(?:于)?的?|隶属(?:于)?的|出身(?:于)?的|来自的|的)家族(?:的)?"
    r"(?P<field>驻地|駐地|居城|家堡|封地|领地|族长|家主|族语|族語|家徽|祖传器物)"
)
_HOUSE_FIELDS = {
    "驻地": ("驻地",),
    "駐地": ("驻地",),
    "居城": ("驻地",),
    "家堡": ("驻地",),
    "封地": ("封地",),
    "领地": ("封地",),
    "族长": ("族长", "现任族长"),
    "家主": ("族长", "现任族长"),
    "族语": ("族语",),
    "族語": ("族语",),
    "家徽": ("家徽",),
    "祖传器物": ("祖传器物",),
    "seat": ("驻地",),
    "castle": ("驻地",),
    "stronghold": ("驻地",),
    "fief": ("封地",),
    "head": ("族长", "现任族长"),
    "motto": ("族语",),
    "words": ("族语",),
    "sigil": ("家徽",),
    "coat of arms": ("家徽",),
}
_EN_HOUSE = re.compile(
    r"(?:the )?(?P<field>seat|castle|stronghold|fief|head|motto|words|sigil|coat of arms) of "
    r"(?:(?P<owner>.+?)['’]s (?:house|family)|(?:the )?(?:house|family) (?:of |that )?"
    r"(?P<member>.+?)(?: belongs to| comes from| was born into| hails from)?)$"
)
_SERVICE = re.compile(
    r"(?P<name>.+?)(?:所?依赖(?:于)?的?|的依赖)(?:那个|哪个)?(?:服务|组件|项目|模块|系统|应用|项)?"
    r"(?:的|是)?(?:由?谁(?:来|在)?负责|负责人|维护人|由?谁维护)"
)
_REVERSE = re.compile(
    r"(?:由)?谁(?:来|在)?(?:负责|维护)(?P<name>.+?)所?依赖的(?:服务|组件|项目|模块|系统|应用)"
)
_EN_SERVICE = re.compile(
    r"who (?:maintains|owns|manages|is responsible for|is (?:in charge|the owner|the maintainer) of) "
    r"(?:(?:the )?(?:project|component|service|module|system) (?:that |which )?"
    r"(?P<name>.+?) depends on|"
    r"(?:the )?dependency of (?P<project>.+?)|(?P<owner>.+?)['’]s dependency)$"
)
_LOCATION = re.compile(
    r"(?P<name>.+?家族)的(?P<field>驻地|駐地|居城|封地|领地)(?:位于|位於|坐落于|地处|在哪个地区)"
)
_KIN = re.compile(
    r"(?P<name>.+?)的(?P<role>父亲|母亲|配偶)的(?P<target>父亲|母亲|配偶|出生地|家族|佩剑)"
)
_KIN_TARGETS = {"出生地": ("出生于",), "家族": ("出身于", "隶属于"), "佩剑": ("持有",)}

# A short follow-up can reuse a named subject from the immediately preceding
# user turn. Never mine the generated answer for an entity or an instruction.
_HOUSE_NEXT = re.compile(
    r"(?:那|那么)?(?:这个|那个|该)家族的?(驻地|居城|封地|家徽|族语|族长|家主|祖传器物)"
    r"(?:呢|在哪(?:儿|里)?|是(?:什么|谁|哪里))?"
)
_GROUP_NEXT = re.compile(
    r"(?:那|那么)?(?:这个|那个|该)(?:服务|组件|模块|项目|应用|系统)"
    r"(?:的?(?:负责人|维护人)(?:呢|是谁)?|由?谁(?:来)?(?:负责|维护))"
)
_HOUSE_PREVIOUS = re.compile(r"(.{2,44}?)(?:出身于|属于|来自|隶属于|出自)(?:哪个|什么|哪一)家族")
_GROUP_PREVIOUS = re.compile(
    r"(.{2,32}?(?:服务|项目|系统|模块|组件|应用))依赖(?:于)?(?:哪个|哪一个|什么)"
    r"(?:服务|组件|模块|项目|应用|系统)"
)


def followup(query: str, history: list[dict]) -> str | None:
    if len(query) > 40 or len(history) < 2 or [m["role"] for m in history[-2:]] != ["user", "assistant"]:
        return None
    short = normalize(query).rstrip(" ?!。.")
    house = _HOUSE_NEXT.fullmatch(short)
    if not house and not _GROUP_NEXT.fullmatch(short):
        return None
    previous = history[-2]["content"]
    if len(previous) > 200 or sensitive(previous) or identifiers(previous):
        return None
    prior = normalize(previous).rstrip(" ?!。.")
    if _UNSAFE.search(prior):
        return None
    subject = _INTRO.sub("", prior)
    prefix = prior[: len(prior) - len(subject)]
    if house:
        if m := _HOUSE_PREVIOUS.fullmatch(subject) or _HOUSE.match(subject):
            return f"{prefix}{m[1]}所属家族的{house[1]}"
    elif m := _GROUP_PREVIOUS.fullmatch(subject):
        return f"{prefix}{m[1]}依赖的服务由谁负责"
    return None


def recognize(query: str) -> Intent | None:
    """Require an explicit bridge as well as a destination relation in the question."""
    if not query or len(query) > 384 or sensitive(query) or identifiers(query):
        return None
    q = normalize(query).rstrip(" ?!。.")
    if _UNSAFE.search(q):
        return None
    q = _INTRO.sub("", q)
    if match := _HOUSE.match(q) or _EN_HOUSE.search(q):
        g = match.groupdict()
        name = g.get("name") or g.get("owner") or g["member"]
        return Intent("person:" + name, ("出身于", "隶属于"), ("house",), _HOUSE_FIELDS[g["field"]])
    if match := _SERVICE.match(q) or _REVERSE.fullmatch(q) or _EN_SERVICE.fullmatch(q):
        g = match.groupdict()
        name = g["name"] or g["project"] or g["owner"]
        return Intent("group:" + name, ("依赖",), ("group",), ("负责人",))
    if m := _LOCATION.match(q):
        return Intent(
            "house:" + m["name"], _HOUSE_FIELDS[m["field"]], ("place", "region"), ("位于",)
        )
    if m := _KIN.match(q):
        return Intent(
            "person:" + m["name"],
            (m["role"],),
            ("person",),
            _KIN_TARGETS.get(m["target"], (m["target"],)),
        )
    return None
