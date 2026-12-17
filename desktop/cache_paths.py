"""One disposable area for this clone, with separate directories per working tree."""

import os
import stat
import subprocess
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def primary_checkout(root: Path) -> Path:
    """Only share with the main checkout of a normal linked Git worktree."""
    root = root.resolve()
    if not (root / ".git").is_file():
        return root
    try:
        common, private = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "--path-format=absolute",
             "--git-common-dir", "--absolute-git-dir"],
            env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            encoding="utf-8", stderr=subprocess.DEVNULL, timeout=5,
        ).splitlines()
    except (OSError, ValueError, subprocess.SubprocessError):
        return root
    directory = Path(common)
    if (directory.is_absolute() and directory.name == ".git"
            and Path(private).parent == directory / "worktrees"):
        return directory.parent
    return root


def cache_dir(*parts: str, root: Path = ROOT) -> Path:
    """Return an ignored worktree directory without creating or deleting anything."""
    root = root.resolve()
    main = primary_checkout(root)
    identity = sha256(os.fsencode(os.path.normcase(root))).hexdigest()[:10]
    tag = "main" if main == root else "wt-" + identity
    path = main
    for name in (".local", "cleanup", tag, *parts):
        if name in {"", ".", ".."} or Path(name).name != name:
            raise ValueError("Expected one cache directory name")
        path /= name
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        if not stat.S_ISDIR(info.st_mode) or reparse:
            raise RuntimeError(f"Expected a local cache directory without links: {path}")
    return path


if __name__ == "__main__":
    print(cache_dir())
