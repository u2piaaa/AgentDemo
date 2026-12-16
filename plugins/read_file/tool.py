from pathlib import Path

from app.services.workspace_files import read

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]


def run(path: str, start: int = 0, max_chars: int = 6000) -> dict:
    return read(WORKSPACE_ROOT, path, start=start, max_chars=max_chars)
