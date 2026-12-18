"""Assemble an allowlisted Windows release. Never package the working tree recursively."""

import argparse
import json
import os
import re
import shutil
import struct
import subprocess
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree
from zipfile import ZIP_DEFLATED, ZipFile

if __package__:
    from .prepare_runtime import ROOT, allowed, default_cache, digest, files, verify
else:
    from prepare_runtime import ROOT, allowed, default_cache, digest, files, verify

DESKTOP = ROOT / "desktop"
SHELL = DESKTOP / "AgentDemo/bin/Release/net48/win-x64"
INSTALLER = DESKTOP / "Setup/bin/Release/net48/win-x64/AgentDemo-Setup.exe"
NATIVE = (
    "AgentDemo.exe", "AgentDemo.exe.config", "WebView2Loader.dll",
    "Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.Wpf.dll",
    "Microsoft.Web.WebView2.WinForms.dll", "runtimes/win-x64/native/WebView2Loader.dll",
)
MAGIC = b"AgentDemoZIP-1.0"
SOURCE = re.compile(
    r"backend/(?:app|migrations)/(?:[\w-]+/)*[\w-]+\.py"
    r"|backend/app/evals/scenarios\.json"
    r"|plugins/[\w-]+/(?:manifest\.json|tool\.py)"
)
DIST = re.compile(r"(?:index|guest)\.html|mark\.svg|assets/[\w.-]+\.(?:js|css|woff2|svg|png)")


def webview_notices():
    project = ElementTree.parse(DESKTOP / "AgentDemo/AgentDemo.csproj")
    reference = project.find(".//PackageReference[@Include='Microsoft.Web.WebView2']")
    packages = Path(os.environ.get("NUGET_PACKAGES", Path.home() / ".nuget/packages"))
    library = packages / "microsoft.web.webview2" / reference.get("Version")
    for filename in ("LICENSE.txt", "NOTICE.txt"):
        yield "licenses/WebView2/" + filename, library / filename


def frontend_notices():
    frontend = ROOT / "frontend"
    lock = json.loads((frontend / "package-lock.json").read_bytes())
    for module, info in lock["packages"].items():
        if not module or info.get("dev"):
            continue
        source = frontend / module
        for item in source.iterdir():
            if item.is_file() and re.match(r"^(?:license|licence|notice|copying)\b", item.name, re.IGNORECASE):
                name = module.replace("node_modules/", "")
                yield f"licenses/frontend/{name}/{item.name}", item


def release_sources():
    """Keep the tracked allowlist, but reject incomplete backend builds."""
    backend = ["backend/app", "backend/migrations"]
    pending = subprocess.check_output(
        ["git", "ls-files", "-z", "--others", "--exclude-standard", "--", *backend], cwd=ROOT,
    ).decode("utf-8").split("\0")
    if any(SOURCE.fullmatch(path) for path in pending):
        raise ValueError(
            "Untracked backend release source. Review git status --short --untracked-files=all "
            "-- backend/app backend/migrations before packaging."
        )
    tracked = subprocess.check_output(
        ["git", "ls-files", "-z", "--", *backend, "plugins"], cwd=ROOT,
    ).decode("utf-8").split("\0")
    return [path for path in tracked if SOURCE.fullmatch(path)]


def release_files(runtime: Path):
    sources = release_sources()
    for path in NATIVE:
        yield path, SHELL / path
    yield from webview_notices()
    yield from frontend_notices()
    yield "licenses/README.md", DESKTOP / "NOTICE.md"
    yield "workspace/runtime/fetch_entry.py", DESKTOP / "fetch_entry.py"
    for item in files(runtime):
        yield "workspace/runtime/" + item.relative_to(runtime).as_posix(), item
    for path in sources:
        yield "workspace/" + path, ROOT / path
    dist = ROOT / "frontend/dist"
    for item in files(dist):
        name = item.relative_to(dist).as_posix()
        if not DIST.fullmatch(name):
            raise ValueError(f"Unexpected frontend file: {name}")
        yield "workspace/frontend/dist/" + name, item


def check_for_private_data(stub: Path, payload: Path, cache: Path):
    # Read back the entire archive, including CRC checks. Never print matching bytes.
    roots = {str(path).replace("\\", "/").lower().encode() for path in (ROOT, cache)}
    credentials = re.compile(
        rb"gh[pousr]_[a-zA-Z0-9]{34,}|github_pat_[A-Za-z0-9_]{72,}|sk-[A-Za-z0-9_-]{40,}"
        rb"|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----\s+[A-Za-z0-9+/=]{30,}"
    )

    def inspect(name, content):
        if credentials.search(content):
            raise ValueError(f"Possible private credential in {name}")
        flattened = content.replace(b"\x00", b"").replace(b"\\", b"/").replace(b"//", b"/").lower()
        if any(root in flattened for root in roots):
            raise ValueError(f"Build-machine path found in {name}")

    inspect(stub.name, stub.read_bytes())
    with ZipFile(payload) as archive:
        for entry in archive.infolist():
            inspect(entry.filename, archive.read(entry))
    print("Release CRC, path and credential checks passed")


def create_payload(runtime, output):
    entries = {}
    with ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        for name, item in release_files(runtime):
            key = name.casefold()
            path = PurePosixPath(name)
            if (key in entries or not allowed(path) or path.is_absolute() or ".." in path.parts
                    or "\\" in name or ":" in name or item.is_symlink() or not item.is_file()):
                raise ValueError(f"Forbidden release entry {name}")
            entries[key] = True
            archive.write(item, name)
        for required in ("backend/app/desktop_runtime.py", "backend/app/desktop_profile.py",
                         "backend/migrations/env.py", "frontend/dist/index.html", "frontend/dist/guest.html",
                         "runtime/python/python.exe",
                         "runtime/postgres/lib/vector.dll", "runtime/fetch/mcp_server_fetch/__main__.py"):
            if "workspace/" + required not in entries:
                raise ValueError("Missing release input: " + required)
    print(f"{len(entries)} checked entries, {output.stat().st_size:,} bytes")


def assemble(stub: Path, payload: Path, output: Path):
    # Standalone setup reads a checksum trailer, with no download step.
    length = payload.stat().st_size
    temp = output.with_suffix(".part")
    with temp.open("wb") as stream:
        for source in (stub, payload):
            with source.open("rb") as file:
                shutil.copyfileobj(file, stream)
        stream.write(bytes.fromhex(digest(payload)))
        stream.write(struct.pack("<Q", length))
        stream.write(MAGIC)
    temp.replace(output)
    checksum = digest(output)
    output.with_suffix(".exe.sha256").write_text(f"{checksum}  {output.name}\n", encoding="ascii")
    print(f"{output}\nSHA-256 {checksum}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / ".local/releases")
    parser.add_argument("--payload-only", action="store_true")
    args = parser.parse_args()
    cache = args.cache.resolve() if args.cache else default_cache()
    payload = cache / "payload.zip"
    out = args.out.resolve()
    create_payload(verify(cache), payload)
    if not args.payload_only:
        check_for_private_data(INSTALLER, payload, cache)
        out.mkdir(parents=True, exist_ok=True)
        assemble(INSTALLER, payload, out / "AgentDemo-Setup.exe")


if __name__ == "__main__":
    main()
