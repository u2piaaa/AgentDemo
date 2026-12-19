"""HTTP boundary for the independent account server, separate from the desktop UI."""

import re
from urllib.parse import urlsplit

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.web_assets import WorkspaceFiles


class ServerOriginMiddleware:
    """Use one canonical public origin. Ignore client-supplied proxy identity."""

    def __init__(self, app: ASGIApp, *, origin: str):
        self.app = app
        self.origin = origin.encode("ascii")
        parsed = urlsplit(origin)
        self.authority = parsed.netloc.encode("ascii")
        self.scheme = parsed.scheme

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = scope["headers"]
        hosts = [v.lower() for k, v in headers if k.lower() == b"host"]
        origins = [v for k, v in headers if k.lower() == b"origin"]
        if hosts != [self.authority]:
            await JSONResponse({"detail": "Unexpected host"}, 400)(scope, receive, send)
            return
        foreign_request = scope["path"].startswith("/api/") and any(
            k.lower() == b"sec-fetch-site" and v in (b"cross-site", b"same-site")
            for k, v in headers
        )
        if foreign_request or (origins and origins != [self.origin]):
            await JSONResponse({"detail": "Unexpected origin"}, 403)(scope, receive, send)
            return
        # Absolute redirects must also use the configured scheme behind TLS.
        clean = [
            (k, v)
            for k, v in headers
            if k.lower() not in {b"forwarded", b"x-real-ip"}
            and not k.lower().startswith(b"x-forwarded-")
        ]
        await self.app({**scope, "scheme": self.scheme, "headers": clean}, receive, send)


class ServerFiles(WorkspaceFiles):
    """Never serve configuration, the visitor app, or API paths as static files."""

    async def get_response(self, path, scope):
        name = path.replace("\\", "/")
        if name not in {".", "index.html", "mark.svg"} and not re.fullmatch(
            r"assets/(?!guest[-.])[a-zA-Z0-9_-][a-zA-Z0-9._-]*\.(?:js|css|svg|png|woff2?)",
            name,
        ):
            raise HTTPException(status_code=404)
        return await super().get_response(path, scope)
