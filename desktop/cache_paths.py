"""One disposable area for this clone, with separate directories per working tree."""

import argparse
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
            [
                "git",
                "-C",
                str(root),
                "rev-parse",
                "--path-format=absolute",
                "--git-common-dir",
                "--absolute-git-dir",
            ],
            env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            encoding="utf-8",
            stderr=subprocess.DEVNULL,
            timeout=5,
        ).splitlines()
    except (OSError, ValueError, subprocess.SubprocessError):
        return root
    directory = Path(common)
    if (
        directory.is_absolute()
        and directory.name == ".git"
        and Path(private).parent == directory / "worktrees"
    ):
        return directory.parent
    return root


def _is_link(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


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
        if not stat.S_ISDIR(info.st_mode) or _is_link(info):
            raise RuntimeError(f"Expected a local cache directory without links: {path}")
    return path


def _summary(area: Path) -> str:
    """Count ordinary files only. Do not expose names or traverse linked targets."""
    files = size = links = skipped = 0
    pending = [area]
    while pending:
        directory = pending.pop()
        try:
            if _is_link(directory.lstat()):
                links += 1
                continue
            with os.scandir(directory) as entries:
                for entry in entries:
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError:
                        skipped += 1
                        continue
                    if _is_link(info):
                        links += 1
                    elif stat.S_ISDIR(info.st_mode):
                        pending.append(Path(entry.path))
                    elif stat.S_ISREG(info.st_mode):
                        files += 1
                        size += info.st_size
                    else:
                        skipped += 1
        except FileNotFoundError:
            if directory != area:
                skipped += 1
        except OSError:
            skipped += 1
    return f"files={files} bytes={size} links={links} skipped={skipped}"


def main(argv=None, *, root: Path = ROOT):
    parser = argparse.ArgumentParser(
        description="Print the disposable directory for this checkout. No files are changed.",
        allow_abbrev=False,
    )
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--root", action="store_true", help="Show the shared cleanup directory.")
    flags.add_argument(
        "--summary",
        action="store_true",
        help="Show the shared directory and logical size without following links.",
    )
    args = parser.parse_args(argv)
    worktree = cache_dir(root=root)
    print(worktree.parent if args.root or args.summary else worktree)
    if args.summary:
        print(_summary(worktree.parent))


if __name__ == "__main__":
    main()
