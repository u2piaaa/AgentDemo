from pathlib import Path

from app.services.workspace_files import search

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]


def run(query: str, path: str = ".", max_results: int = 20) -> dict:
    return search(WORKSPACE_ROOT, query, path, max_results=max_results)
