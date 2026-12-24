"""Optional, offline MS MARCO cross-encoder for small English shortlists."""

import asyncio
from functools import lru_cache
from hashlib import sha256
import logging
import math
import os
from pathlib import Path
import re
from threading import Lock
from time import monotonic

MODEL_ID = "ms-marco-MiniLM-L6-v2-q8"
REPOSITORY = "cross-encoder/ms-marco-MiniLM-L6-v2"
REVISION = "233902d25c440f23af6f7d6e94d2946bac0bee0a"
ASSETS = {
    "tokenizer.json": (
        "tokenizer.json",
        "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    ),
    "model.onnx": (
        "onnx/model_quint8_avx2.onnx",
        "c80a8b34256ea453093d612e3ac48d3d965a0c0a48c7906709af8b8e28461bf9",
    ),
}
ROOT = Path(__file__).resolve().parents[3]
MAX_CANDIDATES = 16
TIMEOUT = 2.0
_lock = Lock()
log = logging.getLogger(__name__)


def directory() -> Path:
    configured = os.getenv("AGENTDEMO_PRECISION_DIR")
    if configured:
        return Path(configured)
    bundled = ROOT / "runtime" / "models" / MODEL_ID
    return bundled if bundled.is_dir() else ROOT / ".local" / "memory-models" / MODEL_ID


def available() -> bool:
    try:
        path = directory()
        return all((path / name).is_file() for name in ASSETS)
    except OSError:
        return False


def supported(query: str) -> bool:
    # Script heuristic only. Leave short identifiers and non-Latin queries
    # on the ordinary retrieval path.
    return (
        5 <= len(query) <= 512
        and len(re.findall(r"[A-Za-z]{2,}", query)) >= 2
        and not any(ch.isalpha() and not ch.isascii() for ch in query)
        and available()
    )


def _mostly_non_ascii(text: str) -> bool:
    if text.isascii():
        return False
    letters = [ch for ch in text if ch.isalpha()]
    return len(letters) >= 2 and 2 * sum(ch.isascii() for ch in letters) < len(letters)


def _verified(path: Path, name: str) -> bytes:
    # Pass the verified bytes directly to the parsers. A replaced file cannot
    # change the bytes consumed between digest verification and session creation.
    with (path / name).open("rb") as stream:
        data = stream.read(24_000_000)
    if sha256(data).hexdigest() != ASSETS[name][1]:
        raise ValueError("Unexpected cross-encoder asset digest")
    return data


class Encoder:
    def __init__(self, path: Path):
        tokenizer = _verified(path, "tokenizer.json")
        model = _verified(path, "model.onnx")
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_buffer(tokenizer)
        self.tokenizer.enable_truncation(max_length=512)
        self.tokenizer.enable_padding(pad_id=0)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        opts.inter_op_num_threads = 1
        opts.log_severity_level = 3
        self.session = ort.InferenceSession(model, opts, providers=["CPUExecutionProvider"])

    def rank(self, query: str, texts: list[str], deadline: float) -> list[float]:
        import numpy as np

        scores = []
        for start in range(0, len(texts), 4):
            if monotonic() >= deadline:
                raise TimeoutError
            pairs = [(query, text) for text in texts[start : start + 4]]
            encoded = self.tokenizer.encode_batch(pairs)
            (logits,) = self.session.run(
                ["logits"],
                {
                    "input_ids": np.asarray([e.ids for e in encoded], dtype=np.int64),
                    "attention_mask": np.asarray(
                        [e.attention_mask for e in encoded], dtype=np.int64
                    ),
                    "token_type_ids": np.asarray([e.type_ids for e in encoded], dtype=np.int64),
                },
            )
            if logits.shape != (len(pairs), 1):
                raise ValueError("Invalid local ranking output")
            scores.extend(logits[:, 0].tolist())
        return scores


@lru_cache(maxsize=1)
def _load(path: Path) -> Encoder | None:
    try:
        return Encoder(path)
    except Exception:
        log.warning("Local cross-encoder unavailable. Keeping the original ranking.")
        return None


def _run(query: str, texts: list[str], deadline: float) -> list[float] | None:
    # A timed-out ONNX call may still be finishing on its worker thread.
    # Never queue additional model jobs behind it.
    if monotonic() >= deadline or not _lock.acquire(blocking=False):
        return None
    try:
        encoder = _load(directory())
        return encoder.rank(query, texts, deadline) if encoder else None
    finally:
        _lock.release()


async def scores(query: str, texts: list[str]) -> list[float] | None:
    """Raw relevance logits in input order. None preserves the original ranking."""
    if not 2 <= len(texts) <= MAX_CANDIDATES or not supported(query):
        return None
    passages = [text[:2000] for text in texts]
    # Leave mixed-script shortlists intact for the multilingual fallback.
    if any(not text.strip() or _mostly_non_ascii(text) for text in passages):
        return None
    try:
        async with asyncio.timeout(TIMEOUT):
            values = await asyncio.to_thread(_run, query, passages, monotonic() + TIMEOUT)
        if values and len(values) == len(passages) and all(math.isfinite(v) for v in values):
            return values
    except Exception:
        log.warning("Local cross-encoder skipped. Keeping the original ranking.")
    return None
