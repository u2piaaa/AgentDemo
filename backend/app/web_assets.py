"""Shared validation and response headers for the compiled workspace."""

from pathlib import Path
import re

from starlette.staticfiles import StaticFiles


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


def built_workspace(dist: Path | None = None) -> Path:
    root = dist or Path(__file__).resolve().parents[2] / "frontend" / "dist"
    index = root / "index.html"
    if not index.is_file():
        raise FileNotFoundError("请先在 frontend 目录执行 npm ci 和 npm run build。")
    assets = re.findall(
        r"""(?:src|href)=["']/assets/([a-zA-Z0-9._-]+)["']""", index.read_text(encoding="utf-8")
    )
    if not assets or any(not (root / "assets" / name).is_file() for name in assets):
        raise FileNotFoundError("前端入口引用的构建文件不完整，请重新执行 npm run build。")
    return root
