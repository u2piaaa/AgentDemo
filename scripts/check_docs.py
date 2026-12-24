"""Offline checks for local links in AgentDemo's Markdown, HTML and GitHub entry points."""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from functools import cache
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
RUN_BLOB = "https://github.com/u2piaaa/AgentDemo/blob/run/"
ENTRY_POINTS = (
    "README.md",
    "README.en.md",
    "README.zh-TW.md",
    "README.ja.md",
    "AGENTS.md",
    "CHANGELOG.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "Start-AgentDemo.ps1",
    "scripts/Start-AgentDemo.ps1",
    "backend/app/local_server.py",
    "backend/app/server.py",
    "backend/scripts/check_server.py",
    "frontend/qa/server.mjs",
    "frontend/qa/houses.mjs",
    "frontend/qa/heraldry.mjs",
    "frontend/qa/field-notes.mjs",
    "frontend/qa/graph-recall.mjs",
    "examples/graph-context/架构说明.txt",
    "examples/graph-context/值班名册.txt",
    "docs/memory-workspace/family-links.md",
    "docs/memory-workspace/house-clues.md",
    "docs/memory-workspace/field-notes.md",
    "docs/memory-workspace/graph-context.md",
    "docs/memory-workspace/graph-context-verification.md",
    ".dockerignore",
    "deploy/server/Dockerfile",
    "deploy/server/Caddyfile.example",
    "deploy/server/compose.yaml",
    "deploy/server/init.py",
    "deploy/server/init-db.sh",
    "deploy/server/check_compose.py",
    "deploy/server/server.example.json",
    "deploy/server/README.md",
    "docs/development/server-verification.md",
    "backend/scripts/share_visitors.py",
    "backend/scripts/check_connector.py",
    "backend/scripts/check_remote.py",
    "config/README.md",
    "desktop/Build-Windows.ps1",
    "desktop/NOTICE.md",
    "docs/README.md",
    "examples/README.md",
    "examples/remote/Caddyfile.example",
    "examples/remote/cloudflared.yml.example",
    ".github/pull_request_template.md",
    ".github/ISSUE_TEMPLATE/config.yml",
    ".github/ISSUE_TEMPLATE/bug_report.yml",
    ".github/ISSUE_TEMPLATE/feature_request.yml",
)
# Start at the destination so link labels can wrap across lines.
DESTINATION = re.compile(r'\]\(\s*(<[^>]+>|(?:[^()\s]|\([^)]*\))+)(?:\s+"[^"]*")?\s*\)')


class Page(HTMLParser):
    def __init__(self, source: Path):
        super().__init__()
        self.links: list[tuple[int, str]] = []
        self.anchors: set[str] = set()
        text = source.read_text(encoding="utf-8-sig")
        if source.suffix == ".html":
            self.feed(text)
        else:
            self.read_markdown(text, issue_form=source.suffix == ".yml")
        self.close()

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if not value:
                continue
            if key in ("href", "src", "poster"):
                self.links.append((self.getpos()[0], value))
            elif key == "id" or (tag == "a" and key == "name"):
                self.anchors.add(value)

    def read_markdown(self, text: str, *, issue_form: bool):
        """Handle the inline links, ATX headings and HTML anchors used by these docs."""
        fence = ""
        for number, line in enumerate(text.splitlines(), 1):
            marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
            if fence or marker:
                if not fence:
                    fence = marker[1]
                elif marker and marker[1].startswith(fence) and not line[marker.end() :].strip():
                    fence = ""
                self.feed("\n")
                continue
            if heading := re.match(r"^ {0,3}#{1,6}\s+(.+)", line):
                title = DESTINATION.sub("", heading[1])
                title = unescape(re.sub(r"<[^>]+>|\s+#+\s*$", "", title)).strip().lower()
                base = re.sub(r"[^\w -]", "", title).replace(" ", "-")
                slug = base
                suffix = 0
                while slug in self.anchors:
                    suffix += 1
                    slug = f"{base}-{suffix}"
                self.anchors.add(slug)
            visible = re.sub(r"(`+).*?\1", "", line)
            for match in DESTINATION.finditer(visible):
                self.links.append((number, unescape(match[1].strip("<>"))))
            if issue_form and (contact := re.match(r"""^\s*url:\s*['"]?([^\s'"]+)""", visible)):
                self.links.append((number, contact[1]))
            self.feed(visible + "\n")


def check_links(root: Path, sources: Iterable[Path]) -> list[str]:
    read = cache(Page)

    @cache
    def names(folder: Path) -> set[str]:
        # Check exact spelling even on case-insensitive Windows filesystems.
        return {child.name for child in folder.iterdir()} if folder.is_dir() else set()

    def exists(path: Path) -> bool:
        if not path.is_relative_to(root) or not path.resolve().is_relative_to(root):
            return False
        here = root
        for part in path.relative_to(root).parts:
            if part not in names(here):
                return False
            here /= part
        return True

    errors = []
    for source in sorted(sources):
        name = source.relative_to(root).as_posix()
        if not exists(source) or not source.is_file():
            errors.append(f"{name}: missing entry point")
            continue
        # Launch commands are usually in fenced examples. Check the real entry
        # points above without parsing their PowerShell or Python as Markdown.
        if source.suffix not in {".md", ".html", ".yml"}:
            continue
        for line, href in read(source).links:
            # GitHub forms require absolute URLs. Frozen commit links stay historical.
            url = urlsplit("/" + href[len(RUN_BLOB) :] if href.startswith(RUN_BLOB) else href)
            if url.scheme or url.netloc:
                continue
            path = unquote(url.path)
            base = root if path.startswith("/") else source.parent
            target = Path(os.path.abspath(base / path.lstrip("/"))) if path else source
            where = f"{name}:{line}: {href}"
            if not exists(target):
                errors.append(f"{where} (missing file or wrong case)")
            elif (
                url.fragment
                and target.suffix in (".md", ".html")
                and target.is_file()
                and unquote(url.fragment) not in read(target).anchors
            ):
                errors.append(f"{where} (missing anchor)")
    return errors


def check_repository(root: Path = ROOT) -> list[str]:
    sources = {root / name for name in ENTRY_POINTS}
    sources.update(p for p in (root / "docs").rglob("*") if p.suffix in (".md", ".html"))
    sources.update((root / ".github/ISSUE_TEMPLATE").glob("*.yml"))
    return check_links(root, sources)


if __name__ == "__main__":
    problems = check_repository()
    if problems:
        raise SystemExit("\n".join(problems))
    print("Repository documentation links and anchors passed.")
