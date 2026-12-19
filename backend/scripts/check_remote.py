"""Check the real owner and visitor UIs with a disposable database and a local HTTPS relay.

Never opens a public tunnel. Defaults to a synthetic identity, model and TLS relay.
"""

import argparse
import asyncio
import base64
from contextlib import asynccontextmanager, chdir
import gzip
from hashlib import sha256
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tempfile
from unittest.mock import patch

from alembic import command
from alembic.config import Config
import httpx
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse

from check_workspace import (
    BACKEND,
    WEB,
    browser_config,
    check_background_errors,
    fixture_model,
    prepare,
    scratch_database,
)


class TestIdentity:
    payload = None

    def __init__(self, port):
        self.port = port

    def owns_connection(self, client, server):
        return client > 0 and server == self.port

    def read(self):
        return self.payload

    def write(self, data):
        self.payload = data


def certificate(root, *, host="visit.example.test"):
    if host not in {"visit.example.test", "workspace.example.test"}:
        raise ValueError("Only the isolated test hosts can request a certificate.")
    program = shutil.which("openssl")
    if not program and os.name == "nt":
        program = Path(shutil.which("git")).resolve().parents[1] / "usr/bin/openssl.exe"
    if not program or not Path(program).is_file():
        raise RuntimeError("Install OpenSSL for this isolated HTTPS test")
    key, cert = root / "relay.key", root / "relay.pem"
    subprocess.run(
        [
            program,
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-keyout",
            key,
            "-out",
            cert,
            "-subj",
            f"/CN={host}",
            "-addext",
            f"subjectAltName=DNS:{host}",
        ],
        check=True,
        capture_output=True,
    )
    pem = subprocess.check_output([program, "x509", "-in", cert, "-noout", "-pubkey"])
    der = subprocess.check_output([program, "pkey", "-pubin", "-outform", "DER"], input=pem)
    pin = base64.b64encode(sha256(der).digest()).decode()
    return str(cert), str(key), pin


def check_visitor_scripts(dist):
    from app.remote.gateway import visitor_files

    # Include every preloaded chunk once, using the same compression as the visitor listener.
    size = sum(
        len(gzip.compress(data, compresslevel=6, mtime=0))
        for path, (data, _) in visitor_files(dist).items()
        if path.endswith(".js")
    )
    print(f"Visitor JavaScript (gzip level 6): {size:,} bytes", flush=True)
    if size > 40 * 1024:
        raise RuntimeError("Visitor JavaScript exceeds the 40 KiB gzip budget")


async def paced_chunks(payload, bandwidth=None):
    # Real HTTPS reads, including a possible split inside a multi-byte character.
    bandwidth = bandwidth or asyncio.Lock()
    for start in range(0, len(payload), 450):
        part = payload[start : start + 450]
        # Parallel cold-start requests share one link, never holding it across a send.
        async with bandwidth:
            await asyncio.sleep(len(part) / 1800)
        yield part


def test_relay(host, upstream, slow_reload=False, slow_start=False):
    revoked, release = asyncio.Event(), asyncio.Event()
    startup_link = asyncio.Lock()

    # The destination can only be this invocation's current visitor socket.
    async def relay(scope, receive, send):
        incoming = Request(scope, receive)
        room = host.visit
        if not room or not room.active or not room.port or not room.origin:
            response = Response(status_code=503)
        else:
            headers = {
                k: v
                for k, v in incoming.headers.items()
                if k
                not in {
                    "connection",
                    "transfer-encoding",
                    "content-length",
                }
            }
            headers["x-forwarded-proto"] = "https"
            timing = headers.pop("x-qa-exit", None)
            cold = headers.pop("x-qa-cold", None) == "1"
            delay_join = headers.pop("x-qa-join", None) == "hold"
            if timing == "wait" and incoming.url.path == "/visit/state":
                await asyncio.wait_for(revoked.wait(), 7)
            elif timing == "release" and incoming.url.path == "/visit/state":
                release.set()
            try:
                result = await upstream.send(
                    httpx.Request(
                        incoming.method,
                        f"http://127.0.0.1:{room.port}" + scope["raw_path"].decode("ascii"),
                        headers=headers,
                        content=await incoming.body(),
                    ),
                    stream=True,
                )
                # Keep the browser's content negotiation and the upstream wire format together.
                # A normal httpx response has already inflated gzip, leaving the original header.
                try:
                    payload = b"".join([chunk async for chunk in result.aiter_raw()])
                finally:
                    await result.aclose()
                if delay_join and incoming.method == "POST" and incoming.url.path == "/visit/join":
                    # The invitation has been spent. Hold the original cookie and body together.
                    assert result.status_code == 200 and "set-cookie" in result.headers
                    await asyncio.sleep(10.75)
                if timing == "hold" and incoming.url.path == "/visit/leave":
                    assert result.status_code == 204 and "set-cookie" in result.headers
                    revoked.set()
                    await asyncio.wait_for(release.wait(), 7)
                forwarded = {
                    k: v
                    for k, v in result.headers.items()
                    if k
                    not in {
                        "server",
                        "date",
                        "connection",
                        "transfer-encoding",
                        "content-length",
                    }
                }
                path = incoming.url.path
                startup = (
                    slow_start
                    and cold
                    and incoming.method == "GET"
                    and (
                        path in {"/", "/mark.svg"}
                        or (path.startswith("/assets/") and path.endswith((".js", ".css")))
                    )
                )
                reload_state = slow_reload and path == "/visit/state" and len(payload) >= 75_000
                if result.status_code == 200 and (startup or reload_state):
                    forwarded["content-length"] = str(len(payload))
                    chunks = paced_chunks(payload, startup_link if startup else None)
                    response = StreamingResponse(chunks, headers=forwarded)
                else:
                    response = Response(payload, status_code=result.status_code, headers=forwarded)
            except httpx.HTTPError:
                response = Response(status_code=502)
        await response(scope, receive, send)

    return relay


@asynccontextmanager
async def serving(server, sockets):
    task = asyncio.create_task(server.serve(sockets=sockets))
    try:
        async with asyncio.timeout(45):
            while not server.started:
                if task.done():
                    raise RuntimeError("Test service failed to start")
                await asyncio.sleep(0.05)
        yield
    finally:
        server.should_exit = True
        await task


@asynccontextmanager
async def caddy_relay(program, root, front, visitor, cert):
    """Use the example route with a test-only hostname, local certificate and no admin port."""
    https = front[0].getsockname()[1]
    template = (BACKEND.parent / "examples/remote/Caddyfile.example").read_text("utf-8")
    lines = [
        s.strip() for s in template.splitlines() if s.strip() and not s.strip().startswith("#")
    ]
    if lines != [
        "guest.example.org {",
        "reverse_proxy 127.0.0.1:17837 {",
        "header_up Host guest.example.org",
        "header_up X-Forwarded-Proto https",
        "}",
        "}",
    ]:
        raise RuntimeError("Review the example before running it in a local test")
    host = f"visit.example.test:{https}"
    config = (
        "{\n  admin off\n  auto_https off\n  persist_config off\n"
        "  servers {\n    protocols h1 h2\n  }\n}\n"
        f"https://{host} {{\n    bind 127.0.0.1\n    tls relay.pem relay.key\n"
    )
    config += (
        "\n".join(lines[1:]).replace("guest.example.org", host).replace("17837", str(visitor), 1)
        + "\n"
    )
    async with run_test_caddy(program, root, front, cert, config, "visit.example.test"):
        yield


@asynccontextmanager
async def run_test_caddy(program, root, front, cert, config, hostname):
    https = front[0].getsockname()[1]
    (root / "Caddyfile").write_text(config, encoding="utf-8")
    env = {
        k: v for k, v in os.environ.items() if k.upper() in {"PATH", "SYSTEMROOT", "TEMP", "TMP"}
    }
    for name in (
        "HOME",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
    ):
        env[name] = str(root)
    front[0].close()
    process = await asyncio.create_subprocess_exec(
        str(program),
        "run",
        "--config",
        "Caddyfile",
        "--adapter",
        "caddyfile",
        env=env,
        cwd=root,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        tls = ssl.create_default_context(cafile=cert)
        async with asyncio.timeout(15):
            while True:
                if process.returncode is not None:
                    raise RuntimeError("Caddy could not start the loopback test")
                try:
                    _, writer = await asyncio.open_connection(
                        "127.0.0.1", https, ssl=tls, server_hostname=hostname
                    )
                except ConnectionRefusedError:
                    await asyncio.sleep(0.1)
                else:
                    writer.close()
                    await writer.wait_closed()
                    break
        yield
        if process.returncode is not None:
            raise RuntimeError("Caddy exited early")
    finally:
        if process.returncode is None:
            process.terminate()
            await process.wait()


@asynccontextmanager
async def relay_server(caddy, root, front, visitor, remote, cert, key, slow_reload, slow_start):
    from app.remote.service import VisitorServer

    if caddy:
        async with caddy_relay(caddy, root, front, visitor, cert):
            yield
        return
    # Clients must never share the upstream proxy's cookie jar.
    async with httpx.AsyncClient(trust_env=False) as upstream:
        relay = VisitorServer(
            browser_config(
                test_relay(remote, upstream, slow_reload, slow_start),
                lifespan="off",
                ws="none",
                ssl_keyfile=key,
                ssl_certfile=cert,
            )
        )
        async with serving(relay, front):
            yield


async def exercise(
    root, browser_env, caddy, slow_reload=False, slow_upload=False, slow_start=False
):
    from app.core.loopback import browser_listener
    from app.db.database import engine
    from app.local_server import WorkspaceServer, create_local_app
    from app.remote import service
    from app.remote.service import RemoteService
    from app.services.local_access import LocalAccess

    # Exercise real status, task identity and cancellation across two local owner
    # sessions. No release downloads, platform checks or managed tunnel starts.
    samples = iter((14_001_700, 28_003_400))

    async def missing(home):
        assert home == root
        return "missing"

    async def download(home, *, progress):
        assert home == root
        progress(next(samples), 56_006_800)
        await asyncio.Future()  # Only the owner's explicit cancellation ends this.

    @asynccontextmanager
    async def offline_connectors():
        with (
            patch.object(service, "connector_status", missing),
            patch.object(service, "install_connector", download),
        ):
            yield

    class OfflineService(RemoteService):
        async def install(self):
            if service.install_connector is not download:
                raise RuntimeError("Downloads forbidden in offline tests")
            return await super().install()

        async def start(self, config, owner=None):
            if (
                config.mode != "custom"
                or config.origin != f"https://visit.example.test:{https}"
                or config.port != visitor
            ):
                raise RuntimeError("Only this test's loopback relay is allowed")
            return await super().start(config, owner)

    check_visitor_scripts(WEB / "dist")
    config = Config()
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    await asyncio.to_thread(command.upgrade, config, "head")
    cert, key, pin = certificate(root)
    with browser_listener() as local, browser_listener() as front, check_background_errors():
        port = local[0].getsockname()[1]
        https = front[0].getsockname()[1]
        app = create_local_app()
        remote = OfflineService(root, WEB / "dist", (port, https))
        app.state.remote = remote
        app.state.local_access = LocalAccess(TestIdentity(port), port, on_lock=remote.revoke)
        owner = WorkspaceServer(browser_config(app))
        with browser_listener() as reserved:
            visitor = reserved[0].getsockname()[1]
        try:
            async with (
                offline_connectors(),
                serving(owner, local),
                relay_server(
                    caddy, root, front, visitor, remote, cert, key, slow_reload, slow_start
                ),
            ):
                proc = await asyncio.create_subprocess_exec(
                    "node",
                    str(WEB / "qa/remote.mjs"),
                    str(port),
                    str(https),
                    str(visitor),
                    pin,
                    env={
                        **browser_env,
                        "AGENTDEMO_QA_DELAY_EXIT": "0" if caddy else "1",
                        "AGENTDEMO_QA_DELAY_JOIN": (
                            "0" if caddy or slow_start or slow_reload or slow_upload else "1"
                        ),
                        "AGENTDEMO_QA_SLOW_START": "1" if slow_start else "0",
                        "AGENTDEMO_QA_SLOW_RELOAD": "1" if slow_reload else "0",
                        "AGENTDEMO_QA_SLOW_UPLOAD": "1" if slow_upload else "0",
                    },
                )
                try:
                    timeout = (250 if slow_reload else 150) + (90 if slow_start else 0)
                    async with asyncio.timeout(timeout):
                        if await proc.wait():
                            raise RuntimeError("Visitor browser checks failed")
                finally:
                    if proc.returncode is None:
                        proc.terminate()
                        await proc.wait()
                if (root / "fetch.txt").exists() or (root / "searched.txt").exists():
                    raise RuntimeError("A visitor triggered a private tool")
                if remote.visit and remote.visit.active:
                    raise RuntimeError("Owner lock did not revoke access")
        finally:
            await remote.shutdown()
            await engine.dispose()
            await asyncio.sleep(0)


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--caddy", type=Path, help="Use this trusted Caddy binary on loopback")
    parser.add_argument("--model-port", type=int, help="Use a loopback Chat Completions endpoint")
    parser.add_argument("--model-id", help="Local test model ID (no credentials)")
    parser.add_argument(
        "--slow-start",
        action="store_true",
        help="Share 1,800 bytes per second across one cold visitor page and its static assets",
    )
    parser.add_argument(
        "--slow-reload",
        action="store_true",
        help="Pace a synthetic visitor reload at 1,800 bytes per second on the loopback relay",
    )
    parser.add_argument(
        "--slow-upload",
        action="store_true",
        help="Delay and drop synthetic receipts in Chrome after successful local uploads",
    )
    args = parser.parse_args()
    if args.slow_start and args.caddy:
        parser.error("--slow-start uses the built-in HTTPS relay. Run --caddy separately.")
    if args.slow_reload and args.caddy:
        parser.error("--slow-reload uses the built-in HTTPS relay. Run --caddy separately.")
    caddy = args.caddy.resolve(strict=True) if args.caddy else None
    if args.model_port is not None or args.model_id is not None:
        if not (args.model_id and args.model_port and 1024 <= args.model_port <= 65535):
            parser.error("Provide a local model ID and a port from 1024 to 65535")
    sys.path[:0] = [str(BACKEND), str(BACKEND.parent)]
    from desktop.cache_paths import cache_dir

    limits = {
        "slow_start": args.slow_start,
        "slow_reload": args.slow_reload,
        "slow_upload": args.slow_upload,
    }
    temporary = cache_dir("browser")
    temporary.mkdir(parents=True, exist_ok=True)
    async with scratch_database() as url:
        with tempfile.TemporaryDirectory(dir=temporary, prefix="remote-") as directory:
            root = Path(directory).resolve()
            with chdir(root):
                if args.model_port:
                    env = prepare(root, url, f"http://127.0.0.1:{args.model_port}/v1")
                    os.environ.update(
                        LLM_CHAT_MODEL=args.model_id,
                        LLM_PROVIDER="local-test",
                        LLM_EXTRA_MODELS="[]",
                        WEB_SEARCH_PROVIDER="disabled",
                        WEB_SEARCH_BASE_URL="",
                        LLM_OPTIONS='{"temperature":0,"max_output_tokens":128}',
                    )
                    await exercise(root, env, caddy, **limits)
                else:
                    with fixture_model(root) as model:
                        await exercise(root, prepare(root, url, model), caddy, **limits)


if __name__ == "__main__":
    asyncio.run(main())
