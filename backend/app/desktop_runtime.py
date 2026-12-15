"""Entry point for the Windows host. Keep browser startup independent of the shell."""

import argparse
import asyncio
import os
from pathlib import Path
import socket
import subprocess
import sys

from sqlalchemy.engine import make_url

from app.desktop_protocol import ROOT


class StartupError(RuntimeError):
    """Stable, non-sensitive error identifier for the native startup panel."""


def report(code: str):
    print("AGENTDEMO:" + code, flush=True)


def pg_control(pg_bin: Path, data: Path, action: str, *options: str, timeout: int = 45):
    try:
        return subprocess.run(
            [str(pg_bin / "pg_ctl.exe"), action, "-D", str(data), "-s", *options],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=timeout,
            check=False,
        ).returncode
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise StartupError("DATABASE") from exc


def reachable(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.3):
            return True
    except OSError:
        return False


def ensure_database(home: Path, pg_bin: Path, url: str, *, required=False) -> bool:
    """Start only the cluster associated with this profile. Never initialize an existing one."""
    db = make_url(url)
    cluster = home / ".local" / "postgres"
    data = cluster / "data"
    if (
        db.host not in {"localhost", "127.0.0.1", "::1"}
        or not (pg_bin / "pg_ctl.exe").is_file()
        or not (data / "PG_VERSION").is_file()
    ):
        if required:
            raise StartupError("PROFILE")
        return False
    metadata = cluster / "desktop-port"
    expected = int(metadata.read_text(encoding="ascii")) if metadata.is_file() else 5432
    if (db.port or 5432) != expected:
        if required:
            raise StartupError("PROFILE")
        return False
    state = pg_control(pg_bin, data, "status")
    if state == 0:
        return False
    if state != 3:
        raise StartupError("DATABASE")
    if reachable("127.0.0.1", expected):
        raise StartupError("PGPORT")
    state = pg_control(pg_bin, data, "start", "-w", "-t", "35", "-l", str(cluster / "postgres.log"))
    if state != 0:
        raise StartupError("DATABASE")
    return True


def load_github_cli():
    """Opt-in for the linked checkout. Never keep CLI output in files or logs."""
    if os.environ.get("GITHUB_PERSONAL_ACCESS_TOKEN"):
        return
    executable = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "GitHub CLI" / "gh.exe"
    if not executable.is_file():
        return
    try:
        result = subprocess.run(
            [str(executable), "auth", "token", "--hostname", "github.com"],
            env={**os.environ, "GH_PROMPT_DISABLED": "1"},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=8,
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            os.environ["GITHUB_PERSONAL_ACCESS_TOKEN"] = result.stdout.decode().strip()
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        pass  # Existing MCP discovery reports the unavailable service.


def desktop(args):
    home = ROOT
    report("CHECKING")
    if not (ROOT / "frontend" / "dist" / "index.html").is_file():
        raise StartupError("ASSETS")
    if args.github_cli:
        load_github_cli()
    report("POSTGRES")
    from app.core.config import get_settings

    settings = get_settings()
    ensure_database(home, home / ".local" / "postgres" / "pgsql" / "bin", settings.database_url)
    report("WORKSPACE")
    from app.local_server import run

    try:
        asyncio.run(run(args.ui_port, args.api_port, desktop=True, home=home))
    except FileNotFoundError as exc:
        raise StartupError("ASSETS") from exc
    except OSError as exc:
        raise StartupError("PORTS") from exc
    except RuntimeError as exc:
        raise StartupError("SCHEMA") from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ui-port", type=int, default=5173)
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--github-cli", action="store_true")
    args = parser.parse_args()
    if any(not 0 < port <= 65535 for port in (args.api_port, args.ui_port)):
        parser.error("Invalid port")
    try:
        desktop(args)
    except StartupError as exc:
        report("FAIL:" + str(exc))
        return 1
    except Exception as exc:
        # Configuration exceptions can contain connection strings and provider tokens.
        print(type(exc).__name__, file=sys.stderr)
        report("FAIL:CONFIG")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
