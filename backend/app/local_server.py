"""Run a built AgentDemo from one process bound only to the local machine."""

import argparse
import asyncio
from contextlib import ExitStack, contextmanager
from pathlib import Path
import re
import socket
import sys

from fastapi import FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles
import uvicorn

from app.api.routes.health import readiness
from app.api.routes.local_access import router as local_router
from app.desktop_protocol import ROOT, identity, publish_instance, watch_parent
from app.db.database import SessionLocal, engine
from app.main import create_app


class WorkspaceFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Referrer-Policy"] = "no-referrer"
        if response.headers.get("content-type", "").startswith("text/html"):
            response.headers["Cache-Control"] = "no-cache"
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; connect-src 'self'; worker-src 'self'; "
                "frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'"
            )
        elif path.replace("\\", "/").startswith("assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        if path.endswith(".js"):
            response.headers["Content-Type"] = "text/javascript; charset=utf-8"
        return response


def create_local_app(dist: Path | None = None) -> FastAPI:
    root = dist or Path(__file__).resolve().parents[2] / "frontend" / "dist"
    index = root / "index.html"
    if not index.is_file():
        raise FileNotFoundError("请先在 frontend 目录执行 npm ci 和 npm run build。")
    assets = re.findall(
        r"""(?:src|href)=["']/assets/([a-zA-Z0-9._-]+)["']""", index.read_text(encoding="utf-8")
    )
    if not assets or any(not (root / "assets" / name).is_file() for name in assets):
        raise FileNotFoundError("前端入口引用的构建文件不完整，请重新执行 npm run build。")
    app = create_app()
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    app.get("/api/health/desktop", include_in_schema=False)(identity)
    app.include_router(local_router, prefix="/api", include_in_schema=False)
    app.mount("/", WorkspaceFiles(directory=root, html=True), name="workspace")
    return app


@contextmanager
def listeners(*ports: int):
    """Reserve both ports before the task scheduler starts. Never stop an existing process."""
    with ExitStack() as stack:
        sockets = []
        for port in dict.fromkeys(ports):
            if not 0 <= port <= 65535:
                raise ValueError("端口超出有效范围")
            sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
                sock.listen()
                sock.setblocking(False)
            except OSError as exc:
                raise OSError(f"无法监听本机端口 {port}。请检查已运行的服务。") from exc
            sockets.append(sock)
        yield sockets


async def run(
    ui_port: int, api_port: int, *, check: bool = False,
    desktop: bool = False, home: Path | None = None,
):
    app = create_local_app()
    with listeners(ui_port, api_port) as sockets:
        try:
            async with SessionLocal() as session:
                ready = await readiness(session)
            if not isinstance(ready, dict) or ready.get("status") != "ready":
                raise RuntimeError("请检查 PostgreSQL 服务、数据库连接和 Alembic 版本。")
            if check:
                print("AgentDemo  前端入口、本机端口、数据库与迁移版本检查通过。")
                return
            # Bound shutdown even if Windows never reports a reset browser transport as closed.
            config = uvicorn.Config(
                app, access_log=False, proxy_headers=False, timeout_graceful_shutdown=30
            )
            server = uvicorn.Server(config)
            print(f"AgentDemo  http://127.0.0.1:{sockets[0].getsockname()[1]}/", flush=True)
            with publish_instance(home or ROOT, ui_port, api_port) as key:
                app.state.desktop_key = key
                if desktop:
                    if sys.platform == "win32":
                        from app.desktop_database import report
                        from app.desktop_windows import WindowsAccount
                        from app.services.local_access import LocalAccess

                        store = WindowsAccount((home or ROOT) / ".local" / "desktop")
                        app.state.local_access = LocalAccess(store, ui_port)
                        app.state.show_model_settings = lambda: report("OPEN_MODELS")
                    watch_parent(server)
                await server.serve(sockets=sockets)
        finally:
            await engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ui-port", type=int, default=5173)
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--check", action="store_true", help="检查配置与数据库后退出")
    args = parser.parse_args()
    try:
        asyncio.run(run(args.ui_port, args.api_port, check=args.check))
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
