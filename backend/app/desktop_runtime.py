"""Entry point for the Windows host. Keep browser startup independent of the shell."""

import argparse
import asyncio
import os
from pathlib import Path
import subprocess
import sys

from app.desktop_database import StartupError, ensure_database, report
from app.desktop_protocol import ROOT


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
    report("CHECKING")
    if not (ROOT / "frontend" / "dist" / "index.html").is_file():
        raise StartupError("ASSETS")
    if args.packaged:
        from app.desktop_profile import personal_database

        home = Path.cwd().parent
        with personal_database(home, ROOT, (args.ui_port, args.api_port)):
            serve(args, home)
        return
    home = Path.cwd().parent if args.linked else ROOT
    if args.linked and not (home / "backend/.env").is_file():
        raise StartupError("PROFILE")
    report("POSTGRES")
    from app.core.config import get_settings

    settings = get_settings()
    if args.github_cli and settings.permits_mcp_server("github"):
        load_github_cli()
    ensure_database(home, home / ".local" / "postgres" / "pgsql" / "bin", settings.database_url)
    serve(args, home)


def serve(args, home):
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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--packaged", action="store_true")
    mode.add_argument("--linked", action="store_true")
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
