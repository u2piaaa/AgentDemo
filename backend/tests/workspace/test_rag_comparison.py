"""Paired evaluation must fail closed on changed labels and interrupted runs."""

import pytest

from rag2026.compare import context_scores, counts, pair


def test_rows_are_paired_by_identity_and_regressions_are_not_hidden():
    a = {"id": "a", "group": "example", "gold": ["x"], "ok": True}
    b = dict(a, id="b", ok=False)
    pairs = pair([a, b], [dict(b, ok=True), dict(a, ok=False)])
    assert counts(pairs, lambda row: row["ok"]) == {
        "before": 1, "after": 1, "gained": 1, "lost": 1
    }
    for changed in ([], [a], [a, a], [a, dict(b, group="changed")], [a, dict(b, gold=["y"])]):
        with pytest.raises(ValueError):
            pair([a, b], changed, ("group", "gold"))


def test_repeated_chunks_do_not_inflate_id_precision():
    result = context_scores([
        {"evidence": ["a", "a", "b"], "gold": ["a"]},
        {"evidence": ["x"], "gold": ["x", "y"]},
    ])
    assert result == {"precision": 0.75, "recall": 0.75}


async def test_diagnostic_token_limit_is_not_an_answer_or_refusal(tmp_path, monkeypatch):
    import json
    from rag2026 import answers

    monkeypatch.setenv("AGENTDEMO_RAG_RESULTS", str(tmp_path))
    question = {"query": "Where?", "id": "a", "gold": ["s"], "group": "qa", "answer": "Paris"}
    row = dict(question, citations=[], evidence=[])
    (tmp_path / "hotpotqa.json").write_text(json.dumps({"rows": [row]}), encoding="utf8")
    monkeypatch.setattr(answers, "dataset", lambda name, root: ({}, [question]))

    async def fail(*args):
        raise answers.ModelResponseError("Model output reached its token limit before completion")

    monkeypatch.setattr(answers, "generate", fail)
    monkeypatch.setenv("AGENTDEMO_RAG_RECORD_LIMIT", "1")
    await answers.answer(tmp_path, None, "hotpotqa", "rag")
    result = json.loads((tmp_path / "hotpotqa-rag.jsonl").read_bytes())
    assert result["error"] == "output_limit"
    assert not result["em"] and not result["cited_all"] and not result["unknown"]
    monkeypatch.delenv("AGENTDEMO_RAG_RECORD_LIMIT")
    with pytest.raises(answers.ModelResponseError):
        await answers.answer(tmp_path, None, "hotpotqa", "none")
