"""Shared, bounded file access for the bundled read-only workspace plugins."""

from itertools import islice
from pathlib import Path
from stat import FILE_ATTRIBUTE_REPARSE_POINT
from time import monotonic

_PRIVATE = frozenset({
    ".git", ".hg", ".svn", ".local", ".venv", "env", "venv", "downloads", "build",
    "node_modules", "dist", "__pycache__", "runtime", "pgdata", "appdata", "secrets",
    "mcp.servers.json", "mcp.json", "models.dat", "credentials.json", "secrets.json",
    "id_rsa", "id_ed25519", ".aws", ".ssh", ".npmrc", ".pypirc", ".netrc", ".gnupg",
})
_PRIVATE_SUFFIXES = {".pem", ".key", ".pfx", ".p12", ".kdbx", ".db", ".sqlite", ".sqlite3", ".log"}
_TEXT = {
    ".md", ".py", ".json", ".toml", ".txt", ".tsx", ".ts", ".css", ".html", ".js", ".yml",
    ".yaml", ".csv", ".rst", ".cs", ".xaml", ".mjs", ".jsx", ".rs", ".go", ".java",
}
MAX_FILE = 2 * 1024 * 1024
MAX_BYTES = 16 * 1024 * 1024
MAX_ITEMS = 2048
MAX_SCAN_SECONDS = 3


def _private(part: str) -> bool:
    name = part.rstrip(". ").casefold()
    return (
        not name or ":" in name or name.startswith((".env", ".git", ".secret"))
        or name in _PRIVATE or Path(name).suffix in _PRIVATE_SUFFIXES
    )


def _link(item: Path) -> bool:
    if item.is_symlink():
        return True
    # Includes Windows junctions on Python 3.11, before Path.is_junction().
    try:
        return bool(getattr(item.lstat(), "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT)
    except FileNotFoundError:
        return False


def checked(root: Path, value: str) -> Path:
    if not value.strip() or "\x00" in value:
        raise ValueError("Invalid workspace path")
    # Validate components before resolving symlinks or opening a network path.
    requested = Path(value)
    if requested.anchor and not requested.is_absolute():
        raise ValueError("Refusing to read outside workspace")
    path = requested if requested.is_absolute() else root / requested
    if not path.is_relative_to(root) or ".." in path.relative_to(root).parts:
        raise ValueError("Refusing to read outside workspace")
    current = root
    for part in path.relative_to(root).parts:
        current = current / part
        if _private(part) or _link(current):
            raise ValueError("Refusing to read protected path segment")
    result = current.resolve()
    if not result.is_relative_to(root):
        raise ValueError("Refusing to read outside workspace")
    if any(_private(p) for p in result.relative_to(root).parts):
        raise ValueError("Refusing to read protected path segment")
    return result


def _read(path: Path, *, limit=MAX_FILE) -> str:
    if not path.is_file():
        raise ValueError("File not found in workspace")
    try:
        with path.open("rb") as source:
            body = source.read(limit + 1)
        if len(body) > limit:
            raise ValueError("File exceeds the text reading limit")
        if b"\x00" in body:
            raise ValueError("Binary content cannot be read as text")
        return body.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("File is not UTF-8 text") from None
    except OSError:
        raise ValueError("Could not open workspace file") from None


def read(root: Path, path: str, *, start: int = 0, max_chars: int = 6000) -> dict:
    target = checked(root, path)
    content = _read(target)
    start = max(0, start)
    end = start + min(max_chars, 6400)
    return {
        "path": target.relative_to(root).as_posix(), "chars": len(content),
        "start": start, "next_start": end if end < len(content) else None,
        "content": content[start:end],
    }


def _children(folder: Path, remaining: int):
    items = list(islice(folder.iterdir(), remaining + 1))
    children = []
    for item in items[:remaining]:
        try:
            if not _private(item.name) and not _link(item):
                children.append(item)
        except OSError:
            continue
    return sorted(children, key=lambda p: p.name.casefold()), len(items)


def listing(root: Path, path: str, *, max_entries=100) -> dict:
    folder = checked(root, path)
    if not folder.is_dir():
        raise ValueError("Directory not found in workspace")
    try:
        children, visited = _children(folder, MAX_ITEMS)
    except OSError:
        raise ValueError("Could not list workspace folder") from None
    limit = min(100, max(1, max_entries))
    return {
        "path": folder.relative_to(root).as_posix(),
        "truncated": visited > MAX_ITEMS or len(children) > limit,
        "entries": [
            {"name": child.name, "path": child.relative_to(root).as_posix(),
             "type": "directory" if child.is_dir() else "file"}
            for child in children[:limit]
        ],
    }


def search(root: Path, query: str, path: str, *, max_results=20) -> dict:
    if not query.strip() or len(query) > 512:
        raise ValueError("Enter a search term with 1 to 512 characters")
    base = checked(root, path)
    if not base.exists():
        raise ValueError("Search path not found in workspace")
    stack, results = [base], []
    deadline = monotonic() + MAX_SCAN_SECONDS
    needle = query.casefold()
    remaining, budget = MAX_ITEMS, MAX_BYTES
    skipped, truncated = 0, False
    while stack and budget > 0 and monotonic() < deadline:
        if len(results) >= min(20, max(1, max_results)):
            break
        item = stack.pop()
        try:
            item = checked(root, str(item))
            if item.is_dir():
                if remaining <= 0:
                    truncated = True
                    continue
                children, visited = _children(item, remaining)
                stack.extend(reversed(children))
                remaining -= visited
                truncated |= remaining < 0
                continue
            if item.suffix.casefold() not in _TEXT or not item.is_file():
                continue
            size = item.stat().st_size
            if size > min(MAX_FILE, budget):
                skipped += 1
                continue
            budget -= size
            content = _read(item, limit=size)
        except (OSError, ValueError):
            skipped += 1
            continue
        for n, line in enumerate(content.splitlines(), 1):
            index = line.casefold().find(needle)
            if index >= 0:
                left = max(index - 120, 0)
                results.append({
                    "path": item.relative_to(root).as_posix(),
                    "line": n, "text": line[left:left + 500],
                })
                break
    return {"query": query, "truncated": truncated or bool(stack), "skipped": skipped, "results": results}
