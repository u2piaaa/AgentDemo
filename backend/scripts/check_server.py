"""Exercise app.server with Chrome, a disposable database and a disposable non-admin role."""

import argparse
import asyncio
from contextlib import asynccontextmanager, contextmanager
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time

import asyncpg
from sqlalchemy.engine import make_url

from check_workspace import BACKEND, WEB, scratch_database
from server_scenario import exercise
from urllib.parse import urlsplit


@asynccontextmanager
async def restricted_database():
    """scratch_database checks the local test DSN before any cluster operation."""
    role = "agentdemo_qa_" + secrets.token_hex(12)
    password = secrets.token_hex(32)
    created = False
    try:
        async with scratch_database() as raw:
            url = make_url(raw)
            admin = await asyncpg.connect(
                url.set(drivername="postgresql").render_as_string(hide_password=False)
            )
            try:
                await admin.execute("CREATE EXTENSION IF NOT EXISTS vector")
                await admin.execute(
                    f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    f"NOINHERIT PASSWORD '{password}'"
                )
                created = True
                await admin.execute(f'REVOKE ALL ON DATABASE "{url.database}" FROM PUBLIC')
                await admin.execute(f'GRANT CONNECT ON DATABASE "{url.database}" TO {role}')
                await admin.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
                await admin.execute(f"GRANT USAGE, CREATE ON SCHEMA public TO {role}")
            finally:
                await admin.close()
            yield url.set(username=role, password=password).render_as_string(hide_password=False)
    finally:
        # The disposable database, including all its grants, has already been dropped.
        if created:
            control = make_url(os.environ["TEST_DATABASE_URL"]).set(drivername="postgresql")
            admin = await asyncpg.connect(control.render_as_string(hide_password=False))
            try:
                await admin.execute(f"DROP ROLE {role}")
            finally:
                await admin.close()


def wait_until_ready(proc, port, authority):
    end = time.monotonic() + 60
    while time.monotonic() < end:
        if proc.poll() is not None:
            raise RuntimeError("Server exited during startup")
        conn = HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            conn.request("GET", "/api/health/ready", headers={"Host": authority})
            if conn.getresponse().status == 200:
                return
        except (OSError, HTTPException):
            pass
        finally:
            conn.close()
        time.sleep(0.2)
    raise TimeoutError("Server did not become ready")


@contextmanager
def command_server(root, url, *, external=""):
    from app.core.loopback import browser_listener

    with browser_listener() as sockets:
        port = sockets[0].getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    private = root / "server.json"
    private.write_text(
        json.dumps({"origin": external or origin, "database_url": url}), encoding="utf-8"
    )
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "PATH",
            "SYSTEMROOT",
            "WINDIR",
            "COMSPEC",
            "HOME",
            "USERPROFILE",
            "LANG",
            "TEMP",
            "TMP",
            "TMPDIR",
            "APPDATA",
            "LOCALAPPDATA",
            "PROGRAMFILES",
            "PROGRAMFILES(X86)",
        }
    }
    env.update(
        AGENTDEMO_SERVER_CONFIG=str(private),
        PYTHONUTF8="1",
        AGENTDEMO_LOCAL_MODEL_DIR=str(root / "absent"),
        AGENTDEMO_MULTILINGUAL_DIR=str(root / "absent"),
        # Deliberate conflicting legacy values. None may reach the isolated app.
        DATABASE_URL="postgresql+asyncpg://127.0.0.1:1/unused",
        AGENT_ACCESS_TOKEN="unrelated-legacy-gate",
        WEB_SEARCH_PROVIDER="mock",
    )
    cli = [sys.executable, "-B", "-m", "app.server"]
    kwargs = {
        "cwd": BACKEND,
        "env": env,
        "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0),
    }
    proc = None

    def stop():
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=40)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise

    def restart():
        nonlocal proc
        stop()
        proc = subprocess.Popen(
            [*cli, "serve", "--port", str(port)], stdin=subprocess.DEVNULL, **kwargs
        )
        wait_until_ready(proc, port, urlsplit(external or origin).netloc)
        subprocess.run([*cli, "probe", "--port", str(port)], check=True, timeout=15, **kwargs)

    def admin(action, username, password):
        result = subprocess.run(
            [*cli, action, username, "--password-stdin"],
            input=(password + "\n").encode(),
            capture_output=True,
            timeout=40,
            **kwargs,
        )
        if password.encode() in result.stdout + result.stderr:
            raise RuntimeError("Administrative command exposed a passphrase")
        return result.returncode == 0

    try:
        # check must never initialize an empty schema on its own.
        first = subprocess.run([*cli, "check"], capture_output=True, timeout=30, **kwargs)
        assert first.returncode == 1 and b"not current" in first.stderr
        restart()
        stop()
        # This role and its empty database were created above. Simulate an upgrade
        # from one revision behind, with no production profile in the child env.
        subprocess.run(
            [sys.executable, "-B", "-m", "alembic", "downgrade", "-1"],
            check=True,
            timeout=45,
            **kwargs,
        )
        stale = subprocess.run(
            [*cli, "serve", "--port", str(port)], capture_output=True, timeout=30, **kwargs
        )
        assert stale.returncode == 1 and b"not current" in stale.stderr
        subprocess.run([*cli, "migrate"], check=True, timeout=45, **kwargs)
        subprocess.run([*cli, "check"], check=True, timeout=30, **kwargs)
        restart()
        print("A previous schema required explicit migration and then passed readiness.")
        yield origin, admin, restart
    finally:
        stop()


async def check_proxy(root: Path, url: str, program: Path):
    from app.core.loopback import browser_listener
    from check_remote import certificate, run_test_caddy
    from server_scenario import browser

    example = (BACKEND.parent / "deploy/server/Caddyfile.example").read_text("utf-8")
    lines = [s.strip() for s in example.splitlines() if s.strip() and not s.strip().startswith("#")]
    if lines != [
        "{",
        "auto_https off",
        "}",
        "https://workspace.example.org {",
        "bind 127.0.0.1",
        "tls /etc/caddy/workspace.pem /etc/caddy/workspace.key",
        "reverse_proxy 127.0.0.1:8787",
        "}",
    ]:
        raise RuntimeError("Review the new proxy settings before testing them.")
    domain = "workspace.example.test"
    cert, _, pin = certificate(root, host=domain)
    with browser_listener() as front:
        origin = f"https://{domain}:{front[0].getsockname()[1]}"
        with command_server(root, url, external=origin) as (upstream, admin, _):
            account = {
                "username": "tls_" + secrets.token_hex(4),
                "password": secrets.token_urlsafe(30),
            }
            if not admin("create-user", account["username"], account["password"]):
                raise RuntimeError("Could not create a temporary account")
            config = (
                "\n".join(lines)
                .replace(
                    "auto_https off",
                    "auto_https off\nadmin off\npersist_config off\nservers {\nprotocols h1 h2\n}",
                )
                .replace("https://workspace.example.org", origin)
                .replace("/etc/caddy/workspace.pem /etc/caddy/workspace.key", "relay.pem relay.key")
                .replace("127.0.0.1:8787", upstream.removeprefix("http://"))
            )
            async with run_test_caddy(program, root, front, cert, config + "\n", domain):
                await asyncio.to_thread(browser, origin, account, pin=pin)


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--caddy", type=Path, help="Use the private HTTPS example on loopback.")
    args = parser.parse_args()
    if not (WEB / "dist" / "index.html").is_file():
        raise SystemExit("Build the frontend first.")
    sys.path.insert(0, str(BACKEND.parent))
    sys.path.insert(0, str(BACKEND))
    from desktop.cache_paths import cache_dir

    temporary = cache_dir("server-check")
    temporary.mkdir(parents=True, exist_ok=True)
    async with restricted_database() as url:
        with tempfile.TemporaryDirectory(dir=temporary) as directory:
            root = Path(directory).resolve()
            if args.caddy:
                await check_proxy(root, url, args.caddy.resolve(strict=True))
            else:
                with command_server(root, url) as scenario:
                    await asyncio.to_thread(exercise, *scenario)
    print("Server checks passed. Temporary role and database removed.")


if __name__ == "__main__":
    asyncio.run(main())
