"""Bound model input by characters without network-dependent tokenization.

This is an explicit memory/payload budget, not a model-specific token estimate.
The current request is kept intact. Recent history and the most recent tool
observations take precedence when supplemental material must be shortened.
"""

from dataclasses import dataclass

from app.services.identifier_matching import identifier_bounds, identifiers


TRUNCATED = "\n[Context truncated to fit the runtime budget.]"


@dataclass
class _Reservation:
    grouped: set[int]
    kept: dict[int, str]
    count: int
    tail_start: int
    history_start: int


def _reserve_evidence(
    history: list[dict[str, str]], context: list[str], budget: int,
    groups: tuple[tuple[int, ...], ...], protected_tail: int | None,
) -> _Reservation:
    """Reserve whole evidence paths in caller priority order, keeping source positions."""
    grouped = set()
    for group in groups:
        if len(group) < 2:
            raise ValueError("An evidence group requires at least two context blocks")
        for index in group:
            if index in grouped or not 0 <= index < len(context):
                raise ValueError("Evidence indices must be unique and in range")
            grouped.add(index)

    # The runtime appends MCP inputs and tool results after all citations. Without
    # an explicit boundary, conservatively protect everything after the last path.
    last = max(grouped)
    tail_start = last + 1 if protected_tail is None else len(context) - protected_tail
    if not last < tail_start <= len(context):
        raise ValueError("Invalid protected context tail or overlap with evidence")
    available = budget - sum(map(len, context[tail_start:]))

    # Never trade the most recent retained user correction and reply for a path.
    latest = 0
    for index, message in enumerate(history):
        if message.get("role") == "user":
            latest = index
    recent = sum(len(item["content"]) for item in history[latest:])
    kept = {}
    count = 0
    for group in groups:
        cost = sum(len(context[i]) for i in group)
        if cost <= available - recent:
            kept.update((i, context[i]) for i in group)
            available -= cost
            count += 1

    # Reclaim earlier turns only as a contiguous suffix. If trimming is needed,
    # do not keep a reply whose user instruction has just been displaced.
    first = latest
    available -= recent
    for i in reversed(range(latest)):
        available -= len(history[i]["content"])
        if available < 0:
            break
        if not i or history[i].get("role") == "user":
            first = i
    return _Reservation(grouped, kept, count, tail_start, first)


def fit_context(
    prompt: str, history: list[dict[str, str]], context: list[str], max_chars: int,
    *, evidence_groups: tuple[tuple[int, ...], ...] = (), protected_tail: int | None = None,
) -> tuple[list[dict[str, str]], list[str], dict[str, int]]:
    """Fit ordered context blocks, optionally keeping linked citations all or none.

    Indices refer to the original context list. The tail length counts trailing
    MCP and tool blocks. No block is classified by its untrusted text.
    """
    if len(prompt) > max_chars:
        raise ValueError("Current message exceeds the runtime context budget")
    remaining = max_chars - len(prompt)
    history_budget = remaining // 2 if context else remaining
    kept_history: list[dict[str, str]] = []
    for item in reversed(history):
        content = item.get("content", "")
        if len(content) > history_budget:
            break  # Keep a contiguous recent window, not disconnected older facts.
        kept_history.append(item)
        history_budget -= len(content)
    kept_history.reverse()
    reserved = _Reservation(set(), {}, 0, len(context), 0)
    if evidence_groups:
        reserved = _reserve_evidence(
            kept_history, context, remaining, evidence_groups, protected_tail,
        )
        kept_history = kept_history[reserved.history_start:]

    history_chars = sum(len(item["content"]) for item in kept_history)
    selected = reserved.kept
    kept_source_chars = sum(map(len, selected.values()))
    remaining -= history_chars + kept_source_chars
    for index in reversed(range(len(context))):
        if index in reserved.grouped:
            continue
        text = context[index]
        if len(text) <= remaining:
            selected[index] = text
            kept_source_chars += len(text)
            remaining -= len(text)
        elif remaining > len(TRUNCATED):
            end = remaining - len(TRUNCATED)
            if identifiers(prompt):
                _, end = identifier_bounds(text, 0, end)
            selected[index] = text[:end] + TRUNCATED
            kept_source_chars += end
            remaining = 0
        elif index >= reserved.tail_start:
            # A tiny older tool response cannot stand in for a missing newer one.
            break
        if not remaining:
            break
    kept_context = [selected[index] for index in sorted(selected)]
    stats = {
        "max_chars": max_chars,
        "input_chars": len(prompt) + history_chars + sum(map(len, kept_context)),
        "dropped_history_messages": len(history) - len(kept_history),
        "omitted_context_chars": sum(map(len, context)) - kept_source_chars,
    }
    if evidence_groups:
        stats["evidence_groups_kept"] = reserved.count
        stats["evidence_groups_dropped"] = len(evidence_groups) - reserved.count
    return kept_history, kept_context, stats
