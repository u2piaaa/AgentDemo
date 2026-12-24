"""No downloads or model dependencies are needed in CI."""

import asyncio
from hashlib import sha256
import sys
from time import monotonic
from types import SimpleNamespace

import numpy as np
import pytest

from app.services import local_precision as local


QUERY = "Where are train tickets sold?"
DOCS = ["A timetable of late trains.", "Buy train tickets at the station counter."]


async def test_absent_and_corrupt_assets_do_not_change_retrieval(tmp_path, monkeypatch, caplog):
    monkeypatch.delenv("AGENTDEMO_PRECISION_DIR", raising=False)
    monkeypatch.setattr(local, "ROOT", tmp_path)
    assert local.directory() == tmp_path / ".local" / "memory-models" / local.MODEL_ID
    assert await local.scores(QUERY, DOCS) is None
    assert not list(tmp_path.iterdir())
    bundled = tmp_path / "runtime" / "models" / local.MODEL_ID
    bundled.mkdir(parents=True)
    assert local.directory() == bundled
    monkeypatch.setenv("AGENTDEMO_PRECISION_DIR", str(tmp_path))
    for name in local.ASSETS:
        (tmp_path / name).write_bytes(b"corrupt")
    assert local.available()
    with pytest.raises(ValueError, match="digest"):
        local.Encoder(tmp_path)
    assert await local.scores(QUERY, DOCS) is None
    assert QUERY not in caplog.text and DOCS[0] not in caplog.text


async def test_limits_script_and_shortlist(monkeypatch):
    monkeypatch.setattr(local, "available", lambda: True)
    for query in ("", "train", "RF-802", "怎么买火车票？", "train ticket " * 50):
        assert not local.supported(query)
    for texts in ([], ["one"], [" ", "two"], DOCS * local.MAX_CANDIDATES):
        assert await local.scores(QUERY, texts) is None

    assert await local.scores(QUERY, ["请前往车站购票。", DOCS[1]]) is None
    assert not local._mostly_non_ascii("The café sells tickets.")

    def run(query, texts, deadline):
        assert query == QUERY and monotonic() < deadline
        assert texts == ["x" * 2000, DOCS[1]]
        return [-5.0, 7.0]

    monkeypatch.setattr(local, "_run", run)
    assert await local.scores(QUERY, ["x" * 10000, DOCS[1]]) == [-5.0, 7.0]


async def test_failure_and_cancellation_are_distinct(monkeypatch):
    monkeypatch.setattr(local, "available", lambda: True)
    for result in (None, [1.0], [float("nan"), 0.2], [1.2, float("inf")]):
        monkeypatch.setattr(local, "_run", lambda *args: result)
        assert await local.scores(QUERY, DOCS) is None

    def fail(*args):
        raise RuntimeError("provider error")

    monkeypatch.setattr(local, "_run", fail)
    assert await local.scores(QUERY, DOCS) is None

    def cancel(*args):
        raise asyncio.CancelledError

    monkeypatch.setattr(local, "_run", cancel)
    with pytest.raises(asyncio.CancelledError):
        await local.scores(QUERY, DOCS)


async def test_overall_deadline_and_inaccessible_assets(monkeypatch):
    def denied():
        raise PermissionError

    monkeypatch.setattr(local, "directory", denied)
    assert await local.scores(QUERY, DOCS) is None

    async def stalled(*args):
        await asyncio.Event().wait()

    monkeypatch.setattr(local, "available", lambda: True)
    monkeypatch.setattr(local, "TIMEOUT", 0.01)
    monkeypatch.setattr(asyncio, "to_thread", stalled)
    assert await local.scores(QUERY, DOCS) is None


async def test_deadlines_busy_worker_and_missing_dependency(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTDEMO_PRECISION_DIR", str(tmp_path))
    data = b"fake"
    for name in local.ASSETS:
        (tmp_path / name).write_bytes(data)
        monkeypatch.setitem(local.ASSETS, name, ("unused", sha256(data).hexdigest()))
    assert local._run(QUERY, DOCS, monotonic() - 1) is None
    with local._lock:
        assert await local.scores(QUERY, DOCS) is None
    monkeypatch.setitem(sys.modules, "onnxruntime", None)
    assert await local.scores(QUERY, DOCS) is None


def test_onnx_pair_masks_and_candidate_order(tmp_path, monkeypatch):
    monkeypatch.setattr(local, "_verified", lambda root, name: name.encode())
    pairs = []

    def encode_batch(batch):
        pairs.extend(batch)
        return [
            SimpleNamespace(
                ids=[101, 4, 102, 6, 102], attention_mask=[1] * 5, type_ids=[0, 0, 0, 1, 1]
            )
            for _ in batch
        ]

    tokenizer = SimpleNamespace(
        enable_truncation=lambda **kwargs: None,
        enable_padding=lambda **kwargs: None,
        encode_batch=encode_batch,
    )
    monkeypatch.setitem(
        sys.modules,
        "tokenizers",
        SimpleNamespace(Tokenizer=SimpleNamespace(from_buffer=lambda _: tokenizer)),
    )

    def run(outputs, inputs):
        assert outputs == ["logits"]
        assert inputs["token_type_ids"][0].tolist() == [0, 0, 0, 1, 1]
        assert inputs["attention_mask"][0].tolist() == [1] * 5
        assert inputs["input_ids"].dtype == np.int64
        return [np.arange(len(inputs["input_ids"]), dtype=float)[:, None]]

    def session(model, opts, providers):
        assert model == b"model.onnx" and providers == ["CPUExecutionProvider"]
        return SimpleNamespace(run=run)

    monkeypatch.setitem(
        sys.modules,
        "onnxruntime",
        SimpleNamespace(SessionOptions=SimpleNamespace, InferenceSession=session),
    )
    encoder = local.Encoder(tmp_path)
    assert encoder.rank(QUERY, DOCS * 3, monotonic() + 2) == [0, 1, 2, 3, 0, 1]
    assert pairs == [(QUERY, text) for text in DOCS * 3]
    with pytest.raises(TimeoutError):
        encoder.rank(QUERY, DOCS, monotonic() - 1)
    encoder.session.run = lambda *args: [np.array([[1]])]
    with pytest.raises(ValueError, match="ranking"):
        encoder.rank(QUERY, DOCS, monotonic() + 2)


@pytest.mark.skipif(not local.available(), reason="requires pinned local cross-encoder")
async def test_real_precision_model_ranks_relevant_sentence():
    pytest.importorskip("tokenizers")
    pytest.importorskip("onnxruntime")
    scores = await local.scores(QUERY, DOCS)
    assert scores and scores[1] > scores[0]
    reverse = await local.scores(QUERY, DOCS[::-1])
    assert reverse and reverse[0] > reverse[1]
