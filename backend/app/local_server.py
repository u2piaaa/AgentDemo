"""Run a built AgentDemo from one process bound only to the local machine."""

import argparse
import asyncio
from pathlib import Path
import sys

from fastapi import FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

from app.api.routes.health import readiness
from app.api.routes.local_access import router as local_router
from app.api.routes.remote_access import router as remote_router
from app.core.loopback import listeners
from app.remote.service import RemoteService
from app.desktop_protocol import ROOT, identity, publish_instance, watch_parent
from app.db.database import SessionLocal, engine
from app.main import create_app
from app.core.config import get_settings
from app.web_assets import WorkspaceFiles, built_workspace


class WorkspaceServer(uvicorn.Server):
    async def shutdown(self, sockets=None):
        # The main server can wait up to 30 seconds for active chats. Stop
        # admitting visitors before this grace period, including pending starts.
        remote = getattr(self.config.app.state, "remote", None)
        if remote is not None:
            remote.begin_shutdown()
        await super().shutdown(sockets=sockets)


def create_local_app(dist: Path | None = None) -> FastAPI:
    if get_settings().is_server:
        raise RuntimeError("Use python -m app.server for the server configuration.")
    root = built_workspace(dist)
    app = create_app()
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    app.get("/api/health/desktop", include_in_schema=False)(identity)
    app.include_router(local_router, prefix="/api", include_in_schema=False)
    app.include_router(remote_router, prefix="/api", include_in_schema=False)
    app.mount("/", WorkspaceFiles(directory=root, html=True), name="workspace")
    return app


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
            server = WorkspaceServer(config)
            print(f"AgentDemo  http://127.0.0.1:{sockets[0].getsockname()[1]}/", flush=True)
            with publish_instance(home or ROOT, ui_port, api_port) as key:
                app.state.desktop_key = key
                if desktop:
                    if sys.platform == "win32":
                        from app.desktop_database import report
                        from app.desktop_windows import WindowsAccount
                        from app.services.local_access import LocalAccess

                        store = WindowsAccount((home or ROOT) / ".local" / "desktop")
                        remote = RemoteService(home or ROOT, ROOT / "frontend/dist", (ui_port, api_port))
                        app.state.remote = remote
                        app.state.local_access = LocalAccess(store, ui_port, on_lock=remote.revoke)
                        app.state.show_model_settings = lambda: report("OPEN_MODELS")
                    watch_parent(server)
                await server.serve(sockets=sockets)
        finally:
            remote = getattr(app.state, "remote", None)
            if remote is not None:
                await remote.shutdown()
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
