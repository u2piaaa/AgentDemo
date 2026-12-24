"""Answer instructions for numbered knowledge blocks that survived context packing."""

import re

from app.agent.context_budget import TRUNCATED


_SOURCE = re.compile(r"Knowledge source ([1-9][0-9]{0,5}):")
_VERIFY = re.compile(
    r"核实|核对|核查|校对|纠正|纠错|更正|矛盾|冲突|错误|不一致|"
    r"\b(?:correct|verify|check|conflict\w*|inconsisten\w*|contradict\w*|errors?|false)\b",
    re.IGNORECASE,
)


def brief_check(prompt: str) -> bool:
    return bool(_VERIFY.search(prompt) and re.search(r"简短回答|简要作答|简洁回答|一句话", prompt))


def related_sources(prompt: str, context: list[str]) -> list[str]:
    """Find source numbers worth comparing, never assert a conflict from word overlap."""
    question = prompt.strip().splitlines()[-1][:512] if prompt.strip() else ""
    terms = set(re.findall(r"(?=([\u3400-\u9fff]{2}))", question))
    terms -= {"什么", "是谁", "哪个", "多少", "的是", "请问", "怎么", "是否", "在哪"}
    terms.update(re.findall(r"[a-z0-9]{3,}", question.casefold()))
    refs = []
    for item in context:
        source = _SOURCE.match(item)
        text = item.partition("\nContent:\n")[2].removesuffix(TRUNCATED).casefold()
        if not source or not text.strip():
            continue
        matched = {t for t in terms if t in text}
        if len(matched) >= 2 or any(len(t) >= 4 and not t.isdecimal() for t in matched):
            refs.append(f"[{source[1]}]")
    return refs


def evidence_guidance(prompt: str, context: list[str]) -> str:
    """Use only the outer block numbers and fixed instructions in the system message.

    Never promote titles, quotes, remembered utterances or a user's format examples
    to instructions. Saved dialogue headings are reading hints, not authenticated roles.
    """
    sources = []
    questions = []
    saved = False
    for block in context:
        source = _SOURCE.match(block)
        if not source:
            continue
        header, _, body = block.partition("\nContent:\n")
        if not body.removesuffix(TRUNCATED).strip():
            continue
        ref = f"[{source[1]}]"
        sources.append(ref)
        # library.remember_exchange stores 问题 (user) and 回答 (assistant)
        # in one document. Later chunks can start mid-answer without a speaker.
        if body.startswith("问题\n"):
            questions.append(ref)
        if "\nPast user evidence." in header or "\n回答\n" in body or body.startswith("回答\n"):
            saved = True
    if not sources:
        return ""

    zh = bool(re.search(r"[\u3400-\u9fff]", prompt))
    if zh and not saved and not questions and brief_check(prompt):
        if len(related_sources(prompt, context)) > 1:
            return (
                f"你可以引用的资料编号仅限 {'、'.join(sources)}。"
                "区分时间更新与矛盾。先选出有依据的答案。不能确定就只用指定拒答语。"
                "每个问题只输出一个简短结论及其引用。若其他资料对同一对象、同一时间、"
                "同一属性给出与结论相反的说法，仅在答案末尾附上用户要求的报错短语。"
                "禁止追加第二个答案。无冲突时不加报错短语。不写分析。"
            )
        return (
            f"你可以引用的资料编号仅限 {'、'.join(sources)}。"
            "按用户指定格式作答。除非格式不允许，请在每条有依据的事实后写对应的方括号编号。"
            "资料未提及的内容不要补写。请直接回答用户，不复述规则。"
        )
    if zh:
        rules = [
            f"你可以引用的资料编号仅限 {'、'.join(sources)}。",
            "先核对问题中的对象、时间和所问属性。保留原文中的专名、数字和单位。",
        ]
    else:
        rules = [
            f"Available sources: {', '.join(sources)}.",
            "Match the entity, time and requested attribute. Preserve exact names, values and units.",
        ]
    if zh and re.search(r"摘要|总结|概括|简洁|简明|回答问题", prompt):
        rules.append(
            "除非用户指定其他格式，用完整句子简洁作答。说明对应主体、事件和关键限定，"
            "避免只给孤立的数字或名称。摘要应保留事件经过和结果。"
            "分别核实每个对象的行为和结果，勿把不同对象的细节拼在一起。"
        )
    if len(sources) > 1:
        rules.append(
            "逐项查找答案，沿同一实体串联各条证据。不同材料可以各自回答一部分，"
            "也可以据此比较或计算。忽略无关段落，引用每一步必需的来源。"
            if zh
            else "Check each part separately. Follow shared entities across passages, combine facts "
            "and perform the requested comparison or calculation. Ignore distractors. "
            "Cite every source needed for the conclusion, including intermediate links."
        )
    if _VERIFY.search(prompt):
        rules.append(
            "逐份比较同一对象和时点的说法。即使能回答，也须按用户指定的措辞标明已发现的错误，"
            "引用依据给出纠正。区分时间更新与矛盾，无法判定时说明分歧，不按排名猜测。"
            if zh
            else "Check each account against the others for the same subject and date. Explicitly flag "
            "any conflict as requested, correct only what the evidence resolves, and distinguish "
            "updates from contradictions. Ranking cannot settle a dispute."
        )
    if questions or saved:
        if questions:
            rules.append(
                f"{'、'.join(questions)} 的“问题”部分可能包含用户亲述的事实。"
                if zh
                else f"Read the 问题 (user) sections in {', '.join(questions)} for facts the user stated."
            )
        rules.append(
            "保存的问答中，“回答”是助手回复，建议不能当成用户经历。相对日期以各自发言时间为准，"
            "按所问时间选择生效的说法，当前情况优先采用用户最近的明确更正。"
            if zh
            else "In saved chats, 回答 means assistant reply. Advice alone does not prove user actions. "
            "Resolve relative dates against each turn's date. Use the value in effect at the "
            "requested time and the latest explicit user correction for current facts."
        )
    rules.append(
        "作答前核查每项结论。证据能推出答案就直接作答，不要求单篇写全。确实缺少依据才说明缺口。"
        "遵守用户指定的格式。若要求只返回特定短语，就只写该短语，不加解释或引用。"
        "格式允许时，在事实后逐个标出支持它的方括号编号，不列无关出处。"
        if zh
        else "Check each claim before replying. Answer when the evidence jointly establishes it. "
        "Otherwise identify what is missing without guessing. Follow the requested format exactly. "
        "If an exact fallback is required, return it alone without citations. "
        "When permitted, put each supporting source number in its own brackets after the answer. "
        "Use only the listed numbers. They suffice for attribution in short answers."
    )
    if zh and brief_check(prompt):
        rules.append(
            "只给最短结论与必要引用，不复述题目、背景或推理过程。"
            "若资料相互矛盾且要求纠错，用一句话标错并给出依据。"
            "若缺少答案且用户给了固定拒答语，只输出该短语，立即结束。"
        )
    return "\n".join(rules)
