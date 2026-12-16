from pathlib import Path

from app.services.workspace_files import listing

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]


def run(path: str = ".", max_entries: int = 100) -> dict:
    return listing(WORKSPACE_ROOT, path, max_entries=max_entries)
