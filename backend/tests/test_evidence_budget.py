"""Linked evidence must reach the model together, regardless of citation order."""

from itertools import permutations

import pytest

from app.agent.context_budget import TRUNCATED, fit_context


QUESTION = "栖雪所属家族的驻地在哪里？"
SENTENCES = {
    "A": "栖雪出身于云枝家族。",
    "B": "云枝家族的驻地是雾桥堡。",
    "C": "北岸的雨季持续了三个月。",
}


def _block(number, name):
    title = f"Knowledge source {number}: {name}\nRetrieval: hybrid\nContent:\n"
    quote = SENTENCES[name]
    return title + "文" * (250 - len(title) - len(quote)) + quote


@pytest.mark.parametrize("size", [6800, 6850, 6900])
def test_two_sources_reach_the_model_under_observation_pressure(size):
    history = [
        {"role": ("user", "assistant")[i % 2], "content": str(i) * 2000} for i in range(10)
    ]
    header = "Tool observation:\n"
    tools = [header + str(i) * (size - len(header)) for i in range(4)]
    baseline = 0
    for order in permutations("ABC"):
        docs = [_block(number, name) for number, name in enumerate(order, 1)]
        blocks = docs + tools
        _, normal, unchanged = fit_context(QUESTION, history, blocks, 48000)
        baseline += all(SENTENCES[key] in "\n".join(normal) for key in "AB")
        assert "evidence_groups_kept" not in unchanged

        group = ((order.index("A"), order.index("B")),)
        kept, context, stats = fit_context(
            QUESTION, history, blocks, 48000, evidence_groups=group, protected_tail=4,
        )
        assert context[-4:] == tools
        path = [doc for key, doc in zip(order, docs) if key != "C"]
        assert [block for block in context if block in path] == path
        assert kept == (history[2:] if size == 6900 else history)
        assert stats["evidence_groups_kept"] == 1
        assert stats["evidence_groups_dropped"] == 0
        assert stats["omitted_context_chars"] == (210 if size == 6850 else 0)
        assert stats["input_chars"] == len(QUESTION) + 2000 * len(kept) + sum(map(len, context))
        assert stats["input_chars"] <= 48000
    assert baseline == {6800: 6, 6850: 2, 6900: 0}[size]


def test_a_recent_correction_and_tools_take_priority_over_partial_evidence():
    history = [
        {"role": "user", "content": "更正。只读初版。"},
        {"role": "assistant", "content": "按初版核对。"},
    ]
    docs = ["A" * 130, "B" * 130]
    tool = "Tool observation:\narchived" * 4
    budget = len(QUESTION) + sum(len(item["content"]) for item in history)
    budget += sum(map(len, docs)) + len(tool) - 1
    kept, context, stats = fit_context(
        QUESTION, history, [*docs, tool], budget, evidence_groups=((0, 1),),
    )
    assert kept == history
    assert context == [tool]
    assert stats["evidence_groups_dropped"] == 1
    assert stats["evidence_groups_kept"] == 0
    assert stats["omitted_context_chars"] == 260


def test_groups_use_block_indices_across_an_earlier_recall_retry():
    earlier = "An earlier turn" * 20
    # Untrusted data can contain formatting identical to other block headers.
    a = "Knowledge source 1: A"
    b = "Tool observation: B"
    blocks = [a, "irrelevant" * 20, b]
    budget = len(QUESTION) + len(a) + len(b)
    for context, pair in (([earlier, *blocks], (1, 3)), (blocks, (0, 2))):
        _, kept, stats = fit_context(
            QUESTION, [], context, budget, evidence_groups=(pair,), protected_tail=0,
        )
        assert kept == [a, b]
        assert stats["input_chars"] == budget
        assert stats["omitted_context_chars"] == sum(map(len, context)) - len(a) - len(b)


def test_disjoint_paths_have_caller_priority_and_keep_original_numbers():
    docs = [f"Knowledge source {n}: " + "字" * 60 for n in range(1, 5)]
    budget = len(QUESTION) + len(docs[0]) + len(docs[2])
    _, kept, stats = fit_context(
        QUESTION, [], docs, budget, evidence_groups=((2, 0), (3, 1)), protected_tail=0,
    )
    assert kept == [docs[0], docs[2]]
    assert stats["evidence_groups_kept"] == stats["evidence_groups_dropped"] == 1


def test_old_tool_success_cannot_skip_over_an_omitted_newer_failure():
    tools = ["OK", "Failure" * 30, "please confirm"]
    blocks = ["path A", "path B", *tools]
    for extra in (0, 5, len(TRUNCATED)):
        _, context, stats = fit_context(
            QUESTION, [], blocks, len(QUESTION) + len(tools[-1]) + extra,
            evidence_groups=((0, 1),), protected_tail=3,
        )
        assert context == [tools[-1]]
        assert stats["evidence_groups_dropped"] == 1


def test_reserving_a_path_does_not_create_a_false_identifier_in_other_evidence():
    question = "查 TK-7819"
    prefix = "另一个编号 "
    other = prefix + "TK-78190 在东区。" * 30
    budget = len(question) + 2 + len(prefix + "TK-7819") + len(TRUNCATED)
    _, kept, stats = fit_context(
        question, [], ["A", other, "B"], budget, evidence_groups=((0, 2),),
    )
    assert kept == ["A", prefix + TRUNCATED, "B"]
    assert stats["omitted_context_chars"] == len(other) - len(prefix)


def test_paths_are_atomic_at_every_character_boundary():
    path = ["文件甲" * 17, "文件乙" * 22]
    tools = ["result" * 23, "pending" * 16]
    blocks = [*path, *tools]
    total = sum(map(len, blocks))
    for room in range(total + 2):
        _, context, stats = fit_context(
            QUESTION, [], blocks, len(QUESTION) + room, evidence_groups=((0, 1),),
        )
        if room >= total:
            assert context == blocks
        else:
            assert not any("文" in text for text in context)
            assert stats["evidence_groups_dropped"] == 1
        if room >= sum(map(len, tools)):
            assert context[-2:] == tools
        used = sum(map(len, context))
        assert stats["input_chars"] == len(QUESTION) + used
        assert used <= room
        assert stats["omitted_context_chars"] == total - used + sum(
            len(TRUNCATED) for text in context if text.endswith(TRUNCATED)
        )


@pytest.mark.parametrize(
    "groups,tail",
    [
        (((0,),), 0),
        (((0, 0),), 0),
        (((0, 1), (1, 2)), 0),
        (((0, 3),), 0),
        (((-1, 0),), 0),
        (((0, 1),), 2),
        (((0, 1),), -1),
    ],
)
def test_invalid_evidence_layouts_are_not_silently_reassigned(groups, tail):
    with pytest.raises(ValueError):
        fit_context("Q", [], ["A", "B", "C"], 100, evidence_groups=groups, protected_tail=tail)
