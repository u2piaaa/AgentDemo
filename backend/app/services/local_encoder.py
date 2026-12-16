"""Pinned, offline Chinese sentence embeddings. Never downloads or sends user text."""

import asyncio
from functools import lru_cache
from hashlib import file_digest
import logging
import os
from pathlib import Path
from threading import Lock

MODEL_ID = "bge-small-zh-v1.5-q8"
DIMENSIONS = 512
REVISION = "75c43b069aac4d136ba6bc1122f995fedcfd2781"
ASSETS = {
    "tokenizer.json": ("tokenizer.json", "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26"),
    "model.onnx": ("onnx/model_quantized.onnx", "15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc"),
}
ROOT = Path(__file__).resolve().parents[3]
logger = logging.getLogger(__name__)
_inference = Lock()


def directory() -> Path:
    configured = os.getenv("AGENTDEMO_LOCAL_MODEL_DIR")
    if configured:
        return Path(configured)
    bundled = ROOT / "runtime" / "models" / MODEL_ID
    return bundled if bundled.is_dir() else ROOT / ".local" / "memory-models" / "bge"


def available() -> bool:
    path = directory()
    return all((path / name).is_file() for name in ASSETS) and path not in _failed


_failed: set[Path] = set()


class Encoder:
    def __init__(self, path: Path):
        for name, (_, digest) in ASSETS.items():
            with (path / name).open("rb") as f:
                if file_digest(f, "sha256").hexdigest() != digest:
                    raise ValueError("Unexpected local model digest")
        import onnxruntime as ort
        from tokenizers import Tokenizer

        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.log_severity_level = 3
        self.session = ort.InferenceSession(
            str(path / "model.onnx"), options, providers=["CPUExecutionProvider"]
        )
        self.tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512, stride=48)
        self.tokenizer.enable_padding(pad_id=0)

    def run(self, texts: list[str]) -> list[list[float]]:
        import numpy as np

        # Keep the tail of long Chinese passages, instead of truncating a 900-character chunk.
        encodings = []
        indices = []
        for index, text in enumerate(texts):
            encoded = self.tokenizer.encode(text[:3600])
            for part in (encoded, *encoded.overflowing):
                encodings.append(part.ids)
                indices.append(index)
        vectors = np.zeros((len(texts), DIMENSIONS), dtype=np.float32)
        order = sorted(range(len(encodings)), key=lambda i: len(encodings[i]))
        for start in range(0, len(order), 8):
            group = order[start:start + 8]
            ids = np.zeros((len(group), max(len(encodings[i]) for i in group)), dtype=np.int64)
            mask = np.zeros_like(ids)
            for j, i in enumerate(group):
                ids[j, :len(encodings[i])] = encodings[i]
                mask[j, :len(encodings[i])] = 1
            hidden, = self.session.run(["last_hidden_state"], {
                "input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids),
            })
            for j, i in enumerate(group):
                vectors[indices[i]] += hidden[j, 0]
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        if not np.isfinite(norms).all() or (norms < 1e-8).any():
            raise ValueError("Invalid embedding")
        return (vectors / norms).tolist()


@lru_cache(maxsize=1)
def _load(path: Path):
    return Encoder(path)


def _encode(path: Path, texts: list[str]) -> list[list[float]]:
    with _inference:
        if path in _failed:
            return []
        try:
            return _load(path).run(texts)
        except Exception as exc:
            _failed.add(path)
            logger.warning("Local encoder unavailable (%s), using lexical search", type(exc).__name__)
            return []


async def encode(texts: list[str]) -> list[list[float]]:
    if not texts or not available():
        return []
    result = []
    for start in range(0, len(texts), 24):
        batch = await asyncio.to_thread(_encode, directory(), texts[start:start + 24])
        if not batch:
            return []
        result.extend(batch)
    return result


async def one(text: str) -> list[float] | None:
    vectors = await encode([text])
    return vectors[0] if vectors else None
