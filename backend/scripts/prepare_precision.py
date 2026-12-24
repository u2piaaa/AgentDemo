"""Explicit, source-checkout install for optional English reranking.

Run python -B backend/scripts/prepare_precision.py from the project root.
Uses the checked desktop downloader and never contacts an inference service.
"""

from pathlib import Path
import sys


def main():
    backend = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(backend), str(backend.parent)]
    from app.services import local_precision
    from desktop.prepare_runtime import fetch

    folder = local_precision.directory()
    folder.mkdir(exist_ok=True, parents=True)
    base = f"https://huggingface.co/{local_precision.REPOSITORY}/resolve/{local_precision.REVISION}"
    for name, (remote, digest) in local_precision.ASSETS.items():
        fetch(folder / name, f"{base}/{remote}", digest)
    print("Verified", local_precision.MODEL_ID, "in", folder)


if __name__ == "__main__":
    main()
