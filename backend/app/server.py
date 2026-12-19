"""Run the independent, sign-in-only AgentDemo server or manage its accounts."""

import argparse
import asyncio
from getpass import getpass, GetPassWarning
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit
import warnings

from app.core.config import get_settings
from app.core.server_config import ConfigurationError, ServerSettings

DEFAULT_PORT = 8787
CONTAINER_CONFIG = "/run/secrets/server.json"


def server_settings() -> ServerSettings:
    if "AGENTDEMO_SERVER_CONFIG" not in os.environ:
        raise ConfigurationError("Set AGENTDEMO_SERVER_CONFIG to the private server JSON file.")
    settings = get_settings()
    if not isinstance(settings, ServerSettings):
        raise ConfigurationError("Cannot replace an existing workspace in this process.")
    return settings


def _password(from_stdin: bool) -> str:
    if from_stdin:
        if sys.stdin.isatty():
            raise ConfigurationError("Use the interactive prompt on a terminal.")
        line = sys.stdin.readline(132)
        return line.rstrip("\r\n")
    if not sys.stdin.isatty():
        raise ConfigurationError(
            "Use a terminal or explicitly pipe one passphrase with --password-stdin."
        )
    with warnings.catch_warnings():
        # getpass otherwise falls back to echoing the password on an unsuitable terminal.
        warnings.simplefilter("error", GetPassWarning)
        value = getpass("New passphrase: ")
        if value != getpass("Confirm passphrase: "):
            raise ConfigurationError("The passphrases did not match.")
    return value


def probe(settings: ServerSettings, port: int) -> None:
    """Check the local listener, without DNS, proxy settings or a request to the public URL."""
    expected = {
        "/api/health/ready": {"status": "ready", "database": "ok", "schema": "ok"},
        "/api/auth/status": {"required": False, "server": True, "registration": False},
    }
    client = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        for route, data in expected.items():
            client.request("GET", route, headers={"Host": urlsplit(settings.origin).netloc})
            response = client.getresponse()
            if response.status != 200 or json.loads(response.read(4096)) != data:
                raise ConfigurationError("Server is not ready.")
    finally:
        client.close()


def create_server_app(dist: Path | None = None):
    server_settings()
    from app.main import create_app
    from app.server_http import ServerFiles
    from app.web_assets import built_workspace

    app = create_app()
    app.mount("/", ServerFiles(directory=built_workspace(dist), html=True), name="workspace")
    return app


async def run(args: argparse.Namespace, settings: ServerSettings) -> None:
    from app.db.database import engine, SessionLocal
    from app.server_db import prepare_database, set_password

    try:
        if args.action == "serve":
            if args.container and (
                os.environ["AGENTDEMO_SERVER_CONFIG"] != CONTAINER_CONFIG
                or args.port != DEFAULT_PORT
            ):
                raise ConfigurationError("Container mode needs the packaged Compose configuration.")
            app = create_server_app()
        await prepare_database(args.action)
        if args.action in {"create-user", "reset-password"}:
            create = args.action == "create-user"
            password = _password(args.password_stdin)
            async with SessionLocal() as session:
                await set_password(session, args.username, password, create=create)
            print(
                "Server account created."
                if create
                else "Password reset. Existing sessions revoked."
            )
        elif args.action == "serve":
            import uvicorn

            config = uvicorn.Config(
                app,
                host="0.0.0.0" if args.container else "127.0.0.1",
                port=args.port,
                access_log=False,
                proxy_headers=False,
                server_header=False,
                workers=1,
                timeout_graceful_shutdown=30,
            )
            print(f"AgentDemo server · browser origin {settings.origin}", flush=True)
            await uvicorn.Server(config).serve()
        else:
            print("Server database is ready.")
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    serve = commands.add_parser(
        "serve", help="Start one account server. Initialize only an empty database."
    )
    serve.add_argument(
        "--container", action="store_true", help="Internal listener for the Compose service."
    )
    check = commands.add_parser("probe", help="Check a running instance on loopback.")
    for sub in (serve, check):
        sub.add_argument("--port", type=int, default=DEFAULT_PORT)
    commands.add_parser("check", help="Verify database ownership and schema without migrating.")
    commands.add_parser("migrate", help="Apply pending migrations after taking a backup.")
    for name in ("create-user", "reset-password"):
        admin = commands.add_parser(name)
        admin.add_argument("username")
        admin.add_argument(
            "--password-stdin", action="store_true", help="Read one line from a pipe."
        )
    args = parser.parse_args()
    if not 1 <= getattr(args, "port", DEFAULT_PORT) <= 65535:
        parser.error("Invalid listener port")
    try:
        settings = server_settings()
        if args.action == "probe":
            probe(settings, args.port)
            return
        from app.server_db import OperatorError

        try:
            asyncio.run(run(args, settings))
        except OperatorError as exc:
            parser.exit(1, f"{exc}\n")
    except ConfigurationError as exc:
        parser.exit(1, f"{exc}\n")
    except KeyboardInterrupt:
        parser.exit(130, "Interrupted.\n")
    except Exception as exc:
        # Driver errors and validation objects may include secrets or connection strings.
        parser.exit(
            1,
            f"Server command failed ({type(exc).__name__}). Check configuration and service availability.\n",
        )


if __name__ == "__main__":
    main()
