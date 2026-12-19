"""Build the offline runtime from checked inputs in an ignored build cache.

python -B desktop/prepare_runtime.py
Requires uv, Visual Studio C++ x64 tools with redistributable files, and Python 3.12.
No copy of a development venv, PostgreSQL installation or data directory is used.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from hashlib import file_digest, sha256
from http.client import IncompleteRead
from pathlib import Path
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import urlopen
from zipfile import ZipFile

if __package__:
    from .cache_paths import ROOT, cache_dir
else:
    from cache_paths import ROOT, cache_dir

PG_FILE = "postgresql-16.16-4-windows-x64-binaries.zip"
PG_SHA = "0e826c1a89861d42ebd2cbbb39a98a6ee500e5a4777851b28649351813a9dd96"
VECTOR = "f37c13f68b57d2c3472b2214fbcff699d6d34876"  # v0.8.7
VECTOR_SHA = "14fb69184eb46cb3d2de3b09b8e45f9e270076bc1eca4674dadd6b5b219bde95"
# 3.12 could leave a Proactor TCP transport open after a browser reset on Windows.
PYTHON = "3.14.11"
PG_COMMANDS = {
    "initdb.exe", "postgres.exe", "pg_ctl.exe", "pg_isready.exe", "pg_dump.exe",
    "psql.exe", "pg_restore.exe", "pg_controldata.exe", "pg_dumpall.exe",
}
PG_LICENSES = {"server_license.txt", "commandlinetools_3rd_party_licenses.txt"}
DROP_NAMES = {
    "__pycache__", ".git", ".venv", "node_modules", "pgdata", "postgresql.auto.conf", ".env",
    ".pgpass", "pgpass.conf", "mcp.servers.json", "direct_url.json", "pyvenv.cfg", "desktop.json",
}
DROP_EXTENSIONS = {".pyc", ".pyo", ".log", ".env", ".pdb", ".key", ".db", ".sqlite", ".lnk"}


def digest(path):
    with path.open("rb") as src:
        return file_digest(src, "sha256").hexdigest()


def run(*args, **kwargs):
    subprocess.run([str(x) for x in args], check=True, **kwargs)


def fetch(path, url, expected):
    if path.exists():
        if digest(path) != expected:
            raise ValueError(f"SHA-256 mismatch for {path.name}")
        return path
    # Publish only complete, verified bytes. A broken connection cannot poison a later build.
    with tempfile.TemporaryDirectory(dir=path.parent, prefix="download-") as tmp:
        staged = Path(tmp) / path.name
        for attempt in range(1, 4):
            print(f"Downloading {path.name} ({attempt}/3)", flush=True)
            try:
                with urlopen(url, timeout=600) as source, staged.open("wb") as out:
                    shutil.copyfileobj(source, out)
                    # HTTPResponse.read(size) can report ordinary EOF on a truncated body.
                    headers = getattr(source, "headers", {})
                    length = headers.get("Content-Length", "").strip()
                    if length.isdecimal() and not headers.get("Transfer-Encoding"):
                        missing = int(length) - out.tell()
                        if missing > 0:
                            raise IncompleteRead(b"", missing)
                break
            except (IncompleteRead, URLError, ConnectionError, TimeoutError) as error:
                if isinstance(error, HTTPError) and error.code not in {408, 429, 500, 502, 503, 504}:
                    raise
                if attempt == 3:
                    raise
                sleep(attempt)
        if digest(staged) != expected:
            raise ValueError(f"SHA-256 mismatch for {path.name}")
        staged.rename(path)
    return path


def visual_cpp():
    vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    output = subprocess.check_output([
        vswhere, "-latest", "-products", "*", "-requires",
        "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath", "-utf8",
    ])
    directory = Path(output.decode("utf-8-sig").strip()) / "VC"
    vcvars = directory / "Auxiliary/Build/vcvars64.bat"
    if not vcvars.is_file():
        raise FileNotFoundError("Install Visual Studio with MSVC x64 build tools")
    candidates = (directory / "Redist/MSVC").glob("14.*/x64/Microsoft.VC*.CRT")
    crt = max(
        (item for item in candidates if all(n.isdigit() for n in item.parents[1].name.split("."))),
        key=lambda item: tuple(map(int, item.parents[1].name.split("."))),
        default=None,
    )
    if crt is None:
        raise FileNotFoundError("Install the MSVC x64 redistributable files in Visual Studio")
    return vcvars, crt


def build_postgres(cache: Path, target: Path):
    print("Checking PostgreSQL and building pgvector", flush=True)
    binary = fetch(cache / PG_FILE, f"https://get.enterprisedb.com/postgresql/{PG_FILE}", PG_SHA)
    vector = fetch(cache / "pgvector-0.8.7.zip",
                   f"https://codeload.github.com/pgvector/pgvector/zip/{VECTOR}", VECTOR_SHA)
    vcvars, crt = visual_cpp()
    with tempfile.TemporaryDirectory(dir=cache, prefix="build-") as tmp:
        root = Path(tmp) / "pgsql"
        with ZipFile(binary) as package:
            for path in package.namelist():
                if path.startswith(("pgsql/include/", "pgsql/bin/", "pgsql/lib/", "pgsql/share/")) \
                        or path.removeprefix("pgsql/") in PG_LICENSES:
                    package.extract(path, tmp)
        with ZipFile(vector) as source:
            source.extractall(tmp)
        src = Path(tmp) / f"pgvector-{VECTOR}"
        # MSVC expands __FILE__ in inline diagnostics to absolute header paths.
        # Give the temporary source copies stable relative names without shifting line numbers.
        for folder in (src / "src", root / "include/server"):
            for header in folder.rglob("*"):
                if header.suffix not in {".c", ".h"} or not header.is_file():
                    continue
                label = header.relative_to(folder.parent).as_posix()
                content = header.read_bytes()
                prefix = f'#line 1 "{label}"\n'.encode("ascii")
                if content.startswith(b"\xef\xbb\xbf"):
                    header.write_bytes(content[:3] + prefix + content[3:])
                else:
                    header.write_bytes(prefix + content)
        # Fixed build commands. Directories are passed as environment values.
        commands = (r'call "%AGENT_VC%" && nmake /NOLOGO /F Makefile.win '
                    r'&& nmake /NOLOGO /F Makefile.win install')
        (src / "compile.cmd").write_text(commands, encoding="ascii")
        run("cmd.exe", "/d", "/c", "compile.cmd", cwd=src,
            env={**os.environ, "PGROOT": str(root), "AGENT_VC": str(vcvars)},
            stdout=subprocess.DEVNULL)
        if not (root / "lib/vector.dll").is_file():
            raise RuntimeError("Missing vector extension")
        (target / "bin").mkdir(parents=True)
        for f in (root / "bin").iterdir():
            if f.name in PG_COMMANDS or (
                f.suffix == ".dll" and not f.name.startswith(("wx", "testplug"))
            ):
                shutil.copy2(f, target / "bin")
        for name in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
            shutil.copy2(crt / name, target / "bin")
        shutil.copytree(root / "lib", target / "lib", ignore=shutil.ignore_patterns("*.lib", "*.a"))
        shutil.copytree(root / "share", target / "share")
        for name in PG_LICENSES:
            shutil.copy2(root / name, target)
        shutil.copy2(src / "LICENSE", target / "pgvector-LICENSE.txt")
        run(target / "bin/postgres.exe", "--version")


def prepare_encoder(cache: Path, target: Path, *, multilingual=False):
    # The source module contains only constants and lazy imports. The installer
    # does not need a network connection and never imports code from the Hub.
    from runpy import run_path

    module = "multilingual.py" if multilingual else "local_encoder.py"
    model = "multilingual-e5-small" if multilingual else "bge-small-zh-v1.5"
    spec = run_path(str(ROOT / "backend/app/services" / module))
    target.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    base = f"https://huggingface.co/Xenova/{model}/resolve/{spec['REVISION']}"
    for name, (remote, expected) in spec["ASSETS"].items():
        source = fetch(cache / name, f"{base}/{remote}", expected)
        if source.resolve() != (target / name).resolve():
            shutil.copyfile(source, target / name)
    shutil.copyfile(ROOT / "desktop/model-NOTICE.txt", target / "NOTICE.txt")


def install_wheels(py, project, target):
    # A disposable export keeps local paths out of the release. No source builds.
    with tempfile.TemporaryDirectory(dir=target.parent, prefix="wheels-") as tmp:
        requirements = Path(tmp) / "requirements.txt"
        extras = ["--extra", "local-memory"] if project == ROOT / "backend" else []
        run("uv", "export", "--project", project, "--locked", "--no-dev", "--no-emit-project", *extras,
            "--output-file", requirements, stdout=subprocess.DEVNULL)
        run("uv", "pip", "install", "--python", py, "--target", target,
            "--no-config", "--only-binary", ":all:", "--no-deps", "--require-hashes",
            "--link-mode", "copy", "--quiet", "-r", requirements)
    # Windows launchers contain an absolute path to the build machine.
    for scripts in ("bin", "Scripts"):
        path = target / scripts
        if path.is_dir():
            shutil.rmtree(path)


def build_python(cache, target):
    print("Preparing CPython and hash-locked wheels", flush=True)
    pyroot = cache / "python"
    run("uv", "python", "install", PYTHON, "--install-dir", pyroot, "--no-bin",
        "--no-registry", "--no-config")
    source = pyroot / f"cpython-{PYTHON}-windows-x86_64-none"
    dest = target / "python"
    dest.mkdir()
    for item in source.iterdir():
        if item.is_file() and (item.name in ("python.exe", "LICENSE.txt") or item.suffix == ".dll"):
            shutil.copy2(item, dest)
    shutil.copytree(source / "DLLs", dest / "DLLs")
    shutil.copytree(source / "Lib", dest / "Lib", ignore=shutil.ignore_patterns(
        "test", "tests", "turtledemo", "idlelib", "__pycache__", "*.pyc", "ensurepip", "site-packages"
    ))
    packages = dest / "Lib/site-packages"
    py = dest / "python.exe"
    run(py, "-I", "-B", "--version")
    install_wheels(py, ROOT / "backend", packages)
    (packages / "workspace.pth").write_text("../../../../backend\n", encoding="ascii")
    install_wheels(py, ROOT / "mcp/fetch", target / "fetch")
    model = target / "models/bge-small-zh-v1.5-q8"
    prepare_encoder(cache / "bge", model)
    multilingual = target / "models/multilingual-e5-small-q8"
    prepare_encoder(cache / "e5", multilingual, multilingual=True)
    run(py, "-I", "-B", "-c", "from pathlib import Path; import runpy, sys, time; "
        "encoder = runpy.run_path(sys.argv[1])['Encoder'](Path(sys.argv[2])); "
        "scores = encoder.rank('在哪里买火车票？', ['Train tickets are sold here.', "
        "'We had coffee.'], time.monotonic()+30); assert scores[0] > scores[1]",
        ROOT / "backend/app/services/multilingual.py", multilingual)
    run(py, "-I", "-B", "-c", "import asyncpg, langgraph, mcp, fastapi, pgvector, sqlalchemy; "
        "from pathlib import Path; import runpy, sys; "
        "encoder = runpy.run_path(sys.argv[1])['Encoder'](Path(sys.argv[2])); "
        "assert len(encoder.run(['检查本机检索'])[0]) == 512",
        ROOT / "backend/app/services/local_encoder.py", model)


def allowed(path: Path):
    return (not any(part.lower() in DROP_NAMES for part in path.parts)
            and path.suffix.lower() not in DROP_EXTENSIONS
            and not path.name.lower().startswith(".env."))


def files(directory):
    return sorted(p for p in directory.rglob("*") if p.is_file())


def input_key():
    key = sha256()
    for path in (Path(__file__), ROOT / "backend/uv.lock", ROOT / "mcp/fetch/uv.lock",
                 ROOT / "backend/app/services/local_encoder.py",
                 ROOT / "backend/app/services/multilingual.py", ROOT / "desktop/model-NOTICE.txt"):
        key.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return key.hexdigest()


def default_cache() -> Path:
    return cache_dir("win-" + input_key()[:12])


def inventory(runtime):
    entries = {}
    for item in files(runtime):
        path = item.relative_to(runtime)
        if not allowed(path) or item.is_symlink() or not item.resolve().is_relative_to(runtime.resolve()):
            raise ValueError(f"Unexpected runtime file {path}")
        entries[path.as_posix()] = digest(item)
    return {"inputs": input_key(), "files": entries}


def verify(cache):
    location = cache / "prepared"
    expected = json.loads((location / "manifest.json").read_bytes())
    actual = inventory(location / "runtime")
    if expected != actual or not actual["files"]:
        raise ValueError("Runtime inputs changed. Prepare a new cache before packaging.")
    return location / "runtime"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path)
    models = parser.add_mutually_exclusive_group()
    models.add_argument("--model-only", action="store_true", help="Prepare only the local Chinese encoder")
    models.add_argument("--multilingual-only", action="store_true", help="Prepare only multilingual ranking")
    args = parser.parse_args()
    cache = args.cache.resolve() if args.cache else default_cache()
    if args.model_only:
        prepare_encoder(cache / "bge", ROOT / ".local/memory-models/bge")
        return
    if args.multilingual_only:
        prepare_encoder(cache / "e5", ROOT / ".local/memory-models/multilingual-e5-small-q8", multilingual=True)
        return
    cache.mkdir(exist_ok=True, parents=True)
    location = cache / "prepared"
    if not location.exists():
        with tempfile.TemporaryDirectory(dir=cache, prefix="runtime-") as tmp:
            stage = Path(tmp) / "prepared"
            runtime = stage / "runtime"
            runtime.mkdir(parents=True)
            build_postgres(cache, runtime / "postgres")
            build_python(cache, runtime)
            (stage / "manifest.json").write_text(json.dumps(inventory(runtime)), encoding="utf-8")
            stage.rename(location)
    runtime = verify(cache)
    print("Verified", runtime, flush=True)
    run(runtime / "python/python.exe", "-I", "-B", ROOT / "desktop/check_shutdown.py")


if __name__ == "__main__":
    sys.exit(main())
