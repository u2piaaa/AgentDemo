"""Local routing and bounded query rewriting, separate from provider execution."""

import asyncio
from dataclasses import dataclass
import json
import re
import unicodedata

from app.core.public_web import without_urls

# Only a leading polite question can make “能不能” non-negative. A blanket
# exemption for 能 before 不能 also lets “这项功能不能联网” reach search.
_GREETING = r"(?:(?:你|您)好[,!]?)?"
_QUESTION_SUBJECT = (
    r"(?:你们?)?(?:(?:(?:当前)?这个|(?:当前|所选|本地|现在|使用)的?)?(?:大?模型|助手|系统|agentdemo))?"
    r"(?:现在|目前|到底|今天)?"
)
_POLITE_REQUEST = re.compile(
    rf"^{_GREETING}(?:(?:请问|麻烦|请|可以的话),?)?{_QUESTION_SUBJECT}能不能"
    r"(?=(?:再)?(?:用|使用|调用|进行|访问|去)?(?:联网|上网|搜索|网络|网页|web_?search))", re.I,
)
_OFFLINE_ZH = re.compile(
    r"(?:不要|不用|别|勿|禁止|无需|不准|避免|不可|不允许|不需要?|不能|不必|不去|不希望你?|不想|不)"
    r"再?(?:自动)?(?:进行|去|从|用|使用|调用|启用|做|访问|连接|浏览|查(?:询)?)?(?:任何)?"
    r"(?:联网|上网|互联网|网络|网上|在线搜索|搜索|外网|外部(?:服务|资料|工具|搜索|网站)|网页|web_?search)"
    r"|(?:只|仅)(?:查|用|看|根据|使用|参考|检索|基于)(?:我|我的|本机|本地|内部|已上传|本次|当前对话|资料库|附件)"
    r"|离线(?:回答|模式|使用|查询)", re.I,
)
_OFFLINE_EN = re.compile(
    r"\b(?:offline only|stay offline|(?:no|do not|don['’]t|never|avoid|without|refrain from) "
    r"(?:(?:use|using|access|call|invoke|run|perform) )?(?:(?:any|an?|the|external|online) ){0,2}"
    r"(?:web[_-]?search|web|brows\w*|internet|network|search\w*|look (?:it )?up|go(?:ing)? online"
    r"|(?:external|online) (?:tools?|sources?))"
    r"|(?:use|check|search) only (?:my|local|the uploaded|internal))\b", re.I,
)
_EXPLICIT = re.compile(
    r"\b(?:web[_ ]?search|search(?:ing)? (?:the )?(?:internet|web|online)|look (?:up .{0,60} )?online"
    r"|online search|internet search|browse (?:the )?web|research online|google (?:it|for))\b"
    r"|(?:联网|上网|网上|网络|线上)(?:搜索|查询|搜|查|核对|确认|核实|检索|找|调研|看看)|请联网|帮我联网"
    r"|搜索一下|查最新|查官网|搜一搜|检索公开", re.I,
)
_SOURCES = re.compile(
    r"\b(?:sources|citations)\b|\b(?:find|provide|include|with|cite|list|give)\s+(?:the |some )?references\b|(?:cite|link to) (?:the |your )?source\b"
    r"|来源(?:链接)?|给出出处|附(?:上)?(?:参考)?链接|参考文献|核查事实|查证", re.I,
)
_RECENT = re.compile(
    r"\b(?:latest|recent(?:ly)?|today|this (?:week|month)|yesterday|last (?:week|month)|breaking|up.to.date)\b"
    r"|最新|最近|近期|今天|昨日|昨天|今日|近来|本周|上周|本月|刚刚|实时|当日", re.I,
)
_NEWS = re.compile(r"\b(?:news|headlines?)\b|新闻|要闻|资讯|快讯|头条", re.I)
_FACT = re.compile(
    r"\b(?:updates?|pric\w*|weather|forecasts?|scores?|stocks?|release\w*|versions?|status|models?|ceo|president|rates?|events?|trends?)\b"
    r"|价格|股价|行情|天气|气温|预报|比分|版本|发布|汇率|利率|政策|比赛|现状|模型|进展|状态|动态|消息|公告|排名|变化|董事长|首相|总统", re.I,
)
_QUESTION = re.compile(
    r"[?？]|\b(?:who|what|when|where|which|how|find|show|check|report|compare)\b"
    r"|什么|如何|多少|哪[里个些家]|怎样|是谁|比较|对比|查询|查一下|查查", re.I,
)
_LOCAL = re.compile(
    r"(?:当前(?:会话|对话|项目|资料|消息|设置|工作区|文档|页面)|(?:这个|这次|我的|这份|这段|本次|本地|本机|你的|我们|咱们|我上传的|刚才).{0,12}"
    r"(?:对话|会话|消息|项目|资料|文档|文件|附件|代码|记忆|笔记|日记|聊天|设置|模型|知识库|版本|空间|能力|工具|内容))"
    r"|(?:我|我们)(?:在)?(?:今天|最近|昨天|刚才|之前|上次).{0,16}(?:说|发|写|问|做|提|上传|决定|聊)"
    r"|(?:今天|昨天|最近)(?:我|我们).{0,16}(?:说|发|写|问|做|提|上传|决定|聊)|(?:资料库|附件里|本地文档|聊天记录|[这那]个项目|我刚|我之前|我的笔记|刚才的)"
    r"|\b(?:this|my|your|our|current|uploaded|attached|local)\s+(?:last |latest |current )?"
    r"(?:chat|messages?|conversation|project|repository|notes?|files?|documents?|knowledge base|attachments?|workspace|memory|settings?)\b"
    r"|\b(?:did|have) (?:i|we|you) (?:ask|say|write|decide|upload|do|mention)\b", re.I,
)
_STYLE = re.compile(
    r"你(?:现在)?是(?:一个|一名|我的)|扮演|以后说话|语气|口吻|写一(?:篇|首|段|个)|改写|润色|翻译|仿写|起草|编写|编个|话术"
    r"|\b(?:pretend|act as|roleplay|rewrite|translate|rephrase|draft|write|tone|style|compose|imagine|fictional)\b", re.I,
)
_INTERVAL = re.compile(r"(?:过去|最近|近|上|前)\s*(\d{1,3})\s*(天|日|周|个月|月)|\b(?:past|last)\s+(\d{1,3})\s+(day|week|month)s?\b", re.I)
_FORMAT = re.compile(
    r"(?:请|并|再)?(?:(?:标明|标注|注明|附上?|列出|给出|提供)(?:参考)?(?:来源(?:链接)?|出处|原文链接|链接)"
    r"|用中文|分条|分点|简要|逐条|列点|条列|并请|并且|并用|详细地|列出|列举|归纳|总结|概括|说明一下)(?:一下|回答)?"
    r"|\b(?:summari[sz]e|summary|bullet(?: points?)?s?|list|answer in (?:chinese|english)|respond in chinese|(?:with|cite|include|provide|show) (?:your |the )?(?:sources|citations))\b",
    re.I,
)
_WRAPPER = re.compile(r"^(?:search query|query|rewritten query|final query|搜索词|查询词?|检索词)\s*[:：]\s*", re.I)


# Match the whole question. A topic, a follow-up command or a request for
# sources turns "can you search" into a concrete task.
_SEARCH_NAME = (
    r"(?:实时)?(?:web_?search|(?:联网|上网|网络|在线|网页)(?:搜(?:索)?|查(?:询)?|检索)?|搜索(?:网络|网页)?)"
    r"(?:的?(?:工具|功能|能力|服务))?"
)
_SEARCH_CAPABILITY_ZH = re.compile(
    rf"{_GREETING}(?:(?:请问|请?检查(?:一下)?|我想知道),?)?{_QUESTION_SUBJECT}"
    r"(?:(?:是否)?(?:有没有|有|支不支持|支持|具备|具有|能不能|能否|可不可以|可以|能)(?:使用|调用|用|进行)?"
    rf"(?:{_SEARCH_NAME}|(?:联网|上网)?(?:搜(?:索)?|查(?:询)?)(?:最新|实时)?的?(?:新闻|资讯))(?:吗|么|嘛)?"
    rf"|{_SEARCH_NAME}(?:是否|已经)?(?:可用|开启|配置好|启用|能用)了?(?:吗|么)?)"
)
_MODEL = r"(?:agentdemo|(?:this|the|your) (?:(?:current|selected) )?(?:model|assistant|agent))"
_SEARCH_NAME_EN = r"(?:web[ _]?(?:search|browsing|access)|internet (?:search|access)|online search)"
_SEARCH_CAPABILITY_EN = re.compile(
    rf"(?:(?:(?:do you|does {_MODEL}) (?:have|support)|can (?:you|{_MODEL}) (?:use|run|perform)) "
    rf"(?:a |the )?{_SEARCH_NAME_EN}(?: tool| capability)?"
    rf"|(?:can (?:you|{_MODEL})|are you able to|is {_MODEL} able to) "
    r"(?:(?:browse|search|access) (?:the )?(?:web|internet)|(?:search|browse) online"
    r"|search (?:for )?(?:the )?(?:latest |current )?(?:news|headlines))"
    rf"|is (?:the |your )?{_SEARCH_NAME_EN}(?: tool)? (?:available|enabled|configured|working))"
)


def asks_search_capability(message: str) -> bool:
    if len(message) > 160:
        return False
    text = " ".join(unicodedata.normalize("NFKC", message).casefold().replace("`", "").split())
    text = text.rstrip(" ?!.。")
    return bool(_SEARCH_CAPABILITY_EN.fullmatch(text) or _SEARCH_CAPABILITY_ZH.fullmatch(text.replace(" ", "")))


def text_of(message: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", without_urls(message)).split())


def _offline_text(text: str) -> bool:
    text = text.replace("`", "")
    compact = _POLITE_REQUEST.sub("", text.replace(" ", ""), count=1)
    return bool(_OFFLINE_ZH.search(compact) or _OFFLINE_EN.search(text))


def offline(message: str) -> bool:
    return _offline_text(text_of(message))


@dataclass(frozen=True)
class SearchIntent:
    reason: str
    days: int | None
    query: str

    async def arguments(self, gateway, message: str, *, rewrite: bool, timeout: float) -> dict:
        query = self.query
        if rewrite and len(message) <= 2400:
            try:
                async with asyncio.timeout(timeout):
                    candidate = await gateway.normalize_web_search_query(message)
                query = clean_query(candidate, self.query) or self.query
            except Exception:
                # Rewriting is optional. Never retry with a different service.
                pass
        return {"query": query, **({"recency_days": self.days} if self.days else {})}


def search_intent(message: str) -> SearchIntent | None:
    text = text_of(message)
    if not text or _offline_text(text) or asks_search_capability(message):
        return None
    if re.search(r"\bwithout (?:[\w.-]+ ){0,2}(?:references|sources|citations)\b"
                 r"|(?:无需|不用|不需要)(?:附上|列出|提供)?来源"
                 r"|\bweb[_ ]search\b.{0,18}(?:available|enabled|configured|可用|开启|配置)"
                 r"|(?:支持|启用|有哪些|可用的)\s*web[_ ]search", text, re.I):
        return None
    explicit = _EXPLICIT.search(text)
    local = _LOCAL.search(text)
    style = _STYLE.search(text)
    sources = _SOURCES.search(text)
    recent = _RECENT.search(text) or _INTERVAL.search(text)
    facts = _FACT.search(text)
    news = _NEWS.search(text)
    if explicit and not (local and explicit[0] in {"搜索一下", "搜一搜", "查最新"}):
        reason = "requested"
    elif local or style or (
        not news and re.search(
            r"(?:我们?|自己|你)(?:把|的|今天|昨天|现在|最近|上次|有|要|在|刚|做|说|放|记|发|\s*和)"
            r"|文件(?!格式)|待办|日程|会议纪要|日历|我家|\b(?:mine|my|our|your|myself|we|i)\b",
            _FORMAT.sub(" ", text), re.I,
        ) and not re.search(r"天气|气温|汇率|价格|\b(?:weather|rates?|prices?)\b", text, re.I)
    ):
        return None
    elif sources:
        reason = "sources"
    elif news or (recent and (facts or _QUESTION.search(text) or len(text) <= 45 and
                              re.search(r"\blatest\b|最新", text, re.I))):
        reason = "freshness"
    elif facts and re.search(r"\b(?:current|now)\b|当前|现在|目前|此刻", text, re.I):
        reason = "current"
    else:
        return None
    query = fallback_query(text)
    if not query:
        return None
    return SearchIntent(reason, recency(text), query)


def recency(message: str) -> int | None:
    interval = _INTERVAL.search(message)
    if interval:
        n, unit, en_n, en_unit = interval.groups()
        factor = {"周": 7, "week": 7, "月": 30, "个月": 30, "month": 30}.get((unit or en_unit).lower(), 1)
        return max(1, min(365, int(n or en_n) * factor))
    if re.search(r"(?<!\d)(?:19|20)\d\d(?!\d)", message):
        return None
    if re.search(r"\b(?:today|now)\b|今天|现在|今日|实时", message, re.I):
        return 1
    if re.search(r"昨天|昨日|\byesterday\b", message, re.I):
        return 2
    if re.search(r"本月|近一个月|\bthis month\b", message, re.I):
        return 31
    if re.search(r"上周|\blast week\b", message, re.I):
        return 14
    return 7 if _RECENT.search(message) or _NEWS.search(message) else None


def fallback_query(text: str) -> str:
    # Keep specific places, organizations and version numbers. Only the
    # unqualified, common AI news query uses a language-neutral shortcut.
    cleaned = _FORMAT.sub(" ", _EXPLICIT.sub(" ", text))
    cleaned = re.sub(
        r"\b(?:please|could you|can you|tell me|find|look up)\b|请|帮我|查一下|一下|有什么|有哪些|搜索|查询",
        " ", cleaned, flags=re.I,
    )
    cleaned = " ".join(re.sub(r"[,，。!?？；;、]", " ", cleaned).split()).strip(" :：.")
    compact = re.sub(r"\s|的|领域|重要|有何|是什么", "", cleaned).lower()
    if re.fullmatch(r"(?:今日|今天|最近|最新)?(?:ai|人工智能)(?:新闻|消息|资讯)", compact):
        return "AI news today" if recency(text) == 1 else "latest AI news"
    return cleaned[:300].strip()


def clean_query(candidate: object, fallback: str) -> str:
    if not isinstance(candidate, str) or not candidate.strip() or len(candidate) > 1200:
        return ""
    text = re.sub(r"^\x60{3}(?:text|json)?\s*|\s*\x60{3}$", "", candidate.strip(), flags=re.I)
    if text.startswith(("{", '"', "[")):
        try:
            value = json.loads(text)
        except (ValueError, RecursionError):
            return ""
        if isinstance(value, dict):
            value = next((value[k] for k in ("query", "search_query", "q") if k in value), None)
        if not isinstance(value, str):
            return ""
        text = value.strip()
    text = _WRAPPER.sub("", text).strip(" \x60\"'‘’“”")
    if (not text or len(text) > 300 or len(text.split()) > 35 or _FORMAT.search(text)
            or re.search(r"[\r\n<>?？{}|｜]|https?://|有什么|有哪些|什么是|\b(?:here is|query should|i would search)\b", text, re.I)):
        return ""
    for anchor in re.findall(r"(?<![a-zA-Z0-9])(?:[a-zA-Z]*[A-Z][a-zA-Z]*[A-Z][a-zA-Z0-9]*|[a-zA-Z]+\d[a-zA-Z0-9_.-]*|\d+(?:\.\d+)*)(?![a-zA-Z0-9])", fallback):
        if anchor.casefold() not in text.casefold():
            return ""
    return " ".join(text.split())
