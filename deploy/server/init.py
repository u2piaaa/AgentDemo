"""Prepare a new Linux Compose deployment before its first start."""

import argparse
import json
import os
import secrets
import stat
from pathlib import Path


def initialize(root: Path, port: int = 8787) -> None:
    if not 1 <= port <= 65535:
        raise ValueError("Expected a host port between 1 and 65535.")
    config = json.loads((root / "server.example.json").read_text(encoding="utf-8"))
    postgres = secrets.token_hex(32)
    app = secrets.token_hex(32)
    config["origin"] = f"http://127.0.0.1:{port}"
    config["database_url"] = (
        f"postgresql+asyncpg://agentdemo_app:{app}@db:5432/agentdemo_server"
    )
    dest = root / ".local"
    # Creation is exclusive, including for a broken symlink or a partial prior run.
    dest.mkdir(mode=0o700)
    if os.name == "posix":
        dest.chmod(0o700)
        if stat.S_IMODE(dest.stat().st_mode) != 0o700:
            raise PermissionError("Expected a private server directory.")
    for name, value in (
        ("postgres-password", postgres),
        ("app-password", app),
        ("server.json", json.dumps(config, ensure_ascii=False, indent=2)),
    ):
        path = dest / name
        with path.open("x", encoding="utf-8", newline="\n") as out:
            out.write(value + "\n")
        if os.name == "posix":
            # File-backed Compose secrets are bind mounts. Only the host owner can
            # traverse .local. Each container can read only its own mounted files.
            path.chmod(0o644)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=8787, help="Match AGENTDEMO_PORT in Compose.")
    args = cli.parse_args()
    try:
        initialize(Path(__file__).resolve().parent, args.port)
    except FileExistsError:
        cli.exit(1, "Existing .local directory left untouched. Use the original configuration.\n")
    except (OSError, ValueError):
        cli.exit(1, "Cannot initialize. Check the port, template and private directory permissions.\n")
    print("Private server configuration created. Back up the entire .local directory securely.")
    if args.port != 8787:
        print(f"Set AGENTDEMO_PORT={args.port} for all Compose commands in this deployment.")
