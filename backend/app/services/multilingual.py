"""Bounded multilingual ranking for a user's explicitly selected documents.

Use a separate embedding space. Never compare its scores with the library vector
column, never use it for authorization or matching a literal ticket number.
"""

import asyncio
from functools import lru_cache
from hashlib import file_digest
import logging
import os
from pathlib import Path
import re
from threading import Lock
import time

REVISION = "761b726dd34fb83930e26aab4e9ac3899aa1fa78"
ASSETS = {
    "tokenizer.json": (
        "tokenizer.json",
        "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    ),
    "model.onnx": (
        "onnx/model_quantized.onnx",
        "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
    ),
}
MODEL_ID = "multilingual-e5-small-q8"
MAX_CHUNKS = 64
MAX_FILES = 4
MAX_WINDOWS = 224
CHUNK_OVERLAP = 120  # paragraph-v1, checked against the actual text before use
TIMEOUT = 5.0
ROOT = Path(__file__).resolve().parents[3]
log = logging.getLogger(__name__)
_lock = Lock()


def directory():
    configured = os.getenv("AGENTDEMO_MULTILINGUAL_DIR")
    if configured:
        return Path(configured)
    bundled = ROOT / "runtime" / "models" / MODEL_ID
    return bundled if bundled.is_dir() else ROOT / ".local" / "memory-models" / MODEL_ID


def available():
    path = directory()
    return all((path / name).is_file() for name in ASSETS)


def script(text):
    han = len(re.findall(r"[\u3400-\u9fff]", text))
    latin = len(re.findall(r"[a-zA-Z]", text))
    if han >= 2 and 3 * han >= latin:
        return "han"
    if latin >= 4 and latin > 6 * han:
        return "latin"
    return ""


class Encoder:
    def __init__(self, root):
        for name, (_, expected) in ASSETS.items():
            with (root / name).open("rb") as stream:
                if file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError("Unexpected multilingual model digest")
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
        self.tokenizer.no_padding()
        self.tokenizer.enable_truncation(max_length=512, stride=48)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.log_severity_level = 3
        self.session = ort.InferenceSession(
            str(root / "model.onnx"), options, providers=["CPUExecutionProvider"]
        )

    def rank(self, query, passages, deadline):
        import numpy as np

        # Keep the model's query and passage prefixes even for non-English text.
        # Average unpadded tokens, not padding or just the first token.
        text = ["query: " + query[:800], *["passage: " + p[:1200] for p in passages]]
        inputs = []
        for index, value in enumerate(text):
            enc = self.tokenizer.encode(value)
            for part in [enc, *enc.overflowing[:2]]:
                inputs.append((index, part.ids))
        result = np.zeros((len(text), 384), dtype=np.float32)
        inputs.sort(key=lambda row: len(row[1]))
        for i in range(0, len(inputs), 6):
            if time.monotonic() > deadline:
                raise TimeoutError
            rows = inputs[i : i + 6]
            ids = np.ones((len(rows), len(rows[-1][1])), dtype=np.int64)
            mask = np.zeros_like(ids)
            for r, (_, tokens) in enumerate(rows):
                ids[r, : len(tokens)] = tokens
                mask[r, : len(tokens)] = 1
            (hidden,) = self.session.run(
                ["last_hidden_state"],
                {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)},
            )
            for r, (index, tokens) in enumerate(rows):
                result[index] += hidden[r, : len(tokens)].mean(axis=0)
        norms = np.linalg.norm(result, axis=1, keepdims=True)
        if not np.isfinite(norms).all() or (norms < 1e-8).any():
            raise ValueError("Invalid multilingual embedding")
        result /= norms
        return (result[1:] @ result[0]).tolist()


@lru_cache(maxsize=1)
def _load(path):
    try:
        return Encoder(path)
    except Exception:
        log.warning("Local multilingual encoder unavailable. Continuing with ordinary retrieval.")
        return None


def run(query, passages, deadline):
    if not _lock.acquire(timeout=max(0.0, deadline - time.monotonic())):
        return []
    try:
        if time.monotonic() > deadline:
            return []
        encoder = _load(directory())
        return encoder.rank(query, passages, deadline) if encoder else []
    finally:
        _lock.release()


def windows(raw):
    # Ignore attribution lines and first-level headings only for ranking.
    # Full source text and offsets are used when returning a citation.
    lines = [
        line for line in raw.splitlines() if not re.search(r"CC BY|^# |©|^\s*https?://", line, re.I)
    ]
    content = "\n".join(lines).strip()
    parts, size = [], 0
    for sentence in re.split(r"(?<=[。！？.!?])\s+|\n+|(?<=[。！？])(?=\S)", content):
        if not sentence.strip():
            continue
        if size >= 150 and size + len(sentence) > 410:
            yield " ".join(parts)
            parts, size = [], 0
        parts.append(sentence)
        size += len(sentence)
    if parts:
        yield " ".join(parts)


def _ranking_tail(previous: str, tail: str) -> str | None:
    """Rank new evidence in a short final chunk. None means a complete repeat."""
    overlap = CHUNK_OVERLAP
    if len(previous) <= overlap or len(tail) <= overlap or previous[-overlap:] != tail[:overlap]:
        return tail
    parts = list(windows(tail))
    if len(parts) != 1:
        return tail
    shared = tail[:overlap]
    if " ".join(parts[0].split()) in " ".join(shared.split()):
        return None
    # A cut through a word can leave the action without its subject. The full
    # sentence already competes in the preceding chunk. Keep all new text.
    if previous[-overlap - 1].isalpha() and tail[0].islower():
        boundary = re.search(r"(?<=[.!?])\s+", shared)
        if boundary:
            remaining = tail[boundary.end() :]
            if next(windows(remaining), None):
                return remaining
    return tail


def adds_context(text: str, *, previous: str = "") -> bool:
    """Opening a neighbor must not reintroduce an overlap-only or attribution-only tail."""
    return _ranking_tail(previous, text) is not None and bool(next(windows(text), None))


def supported(query: str):
    return 5 <= len(query.strip()) <= 512 and bool(script(query)) and available()


async def rank(query, passages):
    if not 1 < len(passages) <= MAX_CHUNKS or not available():
        return []
    try:
        samples = [(i, text) for i, p in enumerate(passages) for text in windows(p)]
        if not 1 < len(samples) <= MAX_WINDOWS:
            return []
        async with asyncio.timeout(TIMEOUT):
            scores = await asyncio.to_thread(
                run, query, [t for _, t in samples], time.monotonic() + TIMEOUT
            )
        if len(scores) != len(samples):
            return []
        rows = [[] for _ in passages]
        for (i, _), score in zip(samples, scores, strict=True):
            rows[i].append(score)
        # Keep a strong local match, but prefer sustained evidence over a
        # near-tie where only a single window mentions the scene.
        return [0.8 * max(r) + 0.2 * sum(r) / len(r) if r else 0.0 for r in rows]
    except Exception:
        log.warning("Local multilingual ranking skipped. Continuing with ordinary retrieval.")
        return []


async def best(query: str, groups: dict):
    """Return (chunk index, score) only inside each small, pre-authorized selection."""
    return {key: hits[0] for key, hits in (await shortlist(query, groups, limit=1)).items()}


async def shortlist(query: str, groups: dict, *, limit: int = 3):
    """Score once. A repeated tail and its complete source share a citation slot."""
    limit = min(3, limit)
    if limit < 1 or not supported(query) or len(groups) > MAX_FILES:
        return {}
    candidates = {}
    repeated = set()
    for key, texts in groups.items():
        if len(texts) < 2:
            continue
        source = script(" ".join(texts)[:36000])
        # The main local encoder already handles Han-to-Han text.
        if not source or (source == "han" and script(query) == "han"):
            continue
        if source == "latin" and script(query) == "latin" and len(query.split()) < 4:
            continue
        tail = _ranking_tail(texts[-2], texts[-1])
        if tail is None:
            repeated.add(key)
        candidates[key] = [*texts[:-1], tail or texts[-1]]
    passages = [text for texts in candidates.values() for text in texts]
    scores = await rank(query, passages)
    if not scores or len(scores) != len(passages):
        return {}
    output = {}
    offset = 0
    for key, texts in candidates.items():
        values = scores[offset : offset + len(texts)]
        offset += len(texts)
        index = max(range(len(values)), key=values.__getitem__)
        # Absolute scores tend to be high for this model. Do not present flat results
        # or low scores as successful recall. Existing labelled fallback still applies.
        if not (values[index] >= 0.76 and values[index] - sum(values) / len(values) >= 0.006):
            continue
        hits, seen = [], set()
        for i in sorted(range(len(values)), key=values.__getitem__, reverse=True):
            if len(hits) == limit or values[i] < 0.76:
                break
            # Cite full original passages, even when we scored a trimmed window.
            chosen = i - 1 if key in repeated and i == len(texts) - 1 else i
            content = groups[key][chosen].strip()
            if content not in seen:
                seen.add(content)
                hits.append((chosen, values[i]))
        output[key] = hits
    return output
