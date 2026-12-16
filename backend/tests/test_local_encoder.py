import math

import pytest

from app.services import local_encoder as encoder


async def test_missing_encoder_is_offline_and_optional(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTDEMO_LOCAL_MODEL_DIR", str(tmp_path))
    assert not encoder.available()
    assert await encoder.one("本地资料") is None
    assert not list(tmp_path.iterdir())


async def test_corrupt_encoder_does_not_attempt_inference(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTDEMO_LOCAL_MODEL_DIR", str(tmp_path))
    for file in encoder.ASSETS:
        (tmp_path / file).write_bytes(b"corrupt")
    assert await encoder.encode(["personal text"]) == []
    assert not encoder.available()


@pytest.mark.skipif(not encoder.available(), reason="requires pinned local encoder")
async def test_real_encoder_retains_tail_and_sentence_order():
    pytest.importorskip("onnxruntime")
    pytest.importorskip("tokenizers")
    unrelated = "清理本地文件的步骤" * 70
    sentences = ["新员工的工作电脑要向行政部申领", "入职后找谁领笔记本", unrelated]
    first, query, other, tail = await encoder.encode(sentences + [unrelated + sentences[0] * 24])
    for vector in (first, query, other, tail):
        assert len(vector) == 512 and math.isclose(math.hypot(*vector), 1, abs_tol=1e-5)
    assert math.dist(query, first) < math.dist(query, other)
    assert math.dist(first, tail) < math.dist(first, other)
