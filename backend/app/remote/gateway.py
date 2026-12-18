"""The visitor listener is a separate ASGI application, never a proxy to the desktop."""

import asyncio
import json
import math
from pathlib import Path
import re
import time

from fastapi import HTTPException
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, Response

from app.remote.answers import ask, relationships
from app.remote.visits import Visit, Visitor, admitted, digest, stamp

COOKIE = "__Host-AgentDemoVisitor"
HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex, nofollow, noarchive",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
        "object-src 'none'; form-action 'self'"
    ),
}
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
}
MAX_REQUEST = 64 * 1024
SHAPES = {
    "join": {"code"},
    "state": set(),
    "ask": {"question", "id"},
    "stop": set(),
    "text": {"text"},
    "map": set(),
    "clear": set(),
    "leave": set(),
}


def visitor_files(root: Path) -> dict[str, tuple[bytes, str]]:
    """Serve only the assets referenced by the compiled visitor entry, with no file lookup per URL."""
    root = root.resolve()
    index = root / "guest.html"
    if index.is_symlink() or not index.is_file():
        raise ValueError("未找到访客网页，请重新构建前端或更新客户端。")
    page = index.read_text("utf8")
    paths = set(
        re.findall(r"""(?:src|href)=["'](/assets/[\w.-]+\.(?:js|css)|/mark\.svg)["']""", page)
    )
    if not any(item.endswith(".js") for item in paths):
        raise ValueError("访客网页构建不完整。")
    content = {"/": (page.encode(), TYPES[".html"])}
    for target in paths:
        file = root / target[1:]
        if file.is_symlink() or not file.is_file() or not file.resolve().is_relative_to(root):
            raise ValueError("访客网页构建不完整。")
        content[target] = (file.read_bytes(), TYPES[file.suffix])
    return content


def bad() -> HTTPException:
    return HTTPException(400, "请求格式不正确。")


async def body(request: Request, action: str) -> dict:
    if request.headers.getlist("content-type") != ["application/json"]:
        raise bad()
    if request.headers.get("content-encoding") is not None:
        raise bad()
    size = request.headers.getlist("content-length")
    if size and (
        len(size) != 1 or not re.fullmatch(r"[0-9]{1,6}", size[0]) or int(size[0]) > MAX_REQUEST
    ):
        raise HTTPException(413, "请求过大，请缩短内容。")
    parts = bytearray()
    async with asyncio.timeout(8):
        async for part in request.stream():
            if len(parts) + len(part) > MAX_REQUEST:
                raise HTTPException(413, "请求过大，请缩短内容。")
            parts.extend(part)
    try:
        obj = json.loads(parts.decode("utf8"))
        if not isinstance(obj, dict) or obj.keys() != SHAPES[action]:
            raise bad()
        for val in obj.values():
            if not isinstance(val, str) or "\0" in val:
                raise bad()
            val.encode("utf-8")  # also reject unpaired Unicode surrogates
        return obj
    except (RecursionError, ValueError):
        raise bad() from None


def snapshot(visit: Visit, guest: Visitor, *, with_text=False):
    data = {
        "viewer": guest.viewer,
        "expires_at": stamp(visit.expires),
        "local": visit.model.key == "local",
        "external": visit.model.key != "local" and not visit.model.settings.primary.loopback,
        "turns": guest.history,
        "revision": guest.revision,
    }
    if with_text:
        data["text"] = guest.text
    return JSONResponse(data)


class VisitorGateway:
    def __init__(self, visit: Visit, root: Path):
        self.visit = visit
        self.assets = visitor_files(root)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
            return
        try:
            response = await self.dispatch(Request(scope, receive))
        except HTTPException as exc:
            response = JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
        except (ClientDisconnect, TimeoutError):
            response = Response(status_code=408)
        except Exception:
            response = JSONResponse({"detail": "暂时无法完成请求。"}, status_code=500)
        if not self.visit.active:
            response = JSONResponse({"detail": "访问已经结束。"}, status_code=410)
        response.headers.update(HEADERS)
        await response(scope, receive, send)

    async def dispatch(self, request: Request) -> Response:
        visit = self.visit
        visit.prune()
        headers = request.headers
        target = visit.origin
        path = request.scope["path"]
        if not visit.active or not target:
            raise HTTPException(410, "本次访问已结束。")
        # The relay must keep the public Host and overwrite X-Forwarded-Proto.
        # Neither the client IP nor an arbitrary forwarded Host is an authentication factor.
        if (
            not request.client
            or request.client.host != "127.0.0.1"
            or headers.getlist("host") != [target[8:]]
            or headers.getlist("x-forwarded-proto") != ["https"]
        ):
            raise HTTPException(403, "请从邀请人提供的 HTTPS 地址访问。")
        if (
            request.scope["query_string"]
            or request.scope.get("raw_path", path.encode()) != path.encode()
        ):
            raise HTTPException(404, "页面不存在。")
        if request.method == "GET" and path in self.assets:
            content, media_type = self.assets[path]
            return Response(content, media_type=media_type)
        action = path.removeprefix("/visit/")
        if request.method != "POST" or not path.startswith("/visit/") or action not in SHAPES:
            raise HTTPException(404, "页面不存在。")
        if (
            headers.getlist("origin") != [target]
            or headers.getlist("x-agentdemo-visitor") != ["1"]
            or headers.get("sec-fetch-site", "same-origin") != "same-origin"
        ):
            raise HTTPException(403, "请使用当前访客页面操作。")
        values = await body(request, action)
        visit.prune()
        if not visit.active:
            raise HTTPException(410, "本次访问已结束。")
        token = request.cookies.get(COOKIE, "")
        guest = (
            visit.visitors.get(digest(token))
            if re.fullmatch(r"[\w-]{43}", token, re.ASCII)
            else None
        )
        if action == "join":
            if guest:
                raise HTTPException(409, "这个浏览器已进入访客空间，请刷新页面。")
            if not 1 <= len(values["code"]) <= 64:
                raise bad()
            key = visit.join(values["code"])
            response = snapshot(visit, visit.visitors[digest(key)], with_text=True)
            response.set_cookie(
                COOKIE,
                key,
                max_age=max(1, math.ceil(visit.expires - time.time())),
                path="/",
                secure=True,
                httponly=True,
                samesite="strict",
            )
            return response
        if not guest:
            raise HTTPException(401, "请使用新的安全码进入。")
        # A browser may replace the cookie in a second tab. Do not let a stale page
        # edit or clear the next visitor's workspace. The ID alone grants no access.
        viewers = headers.getlist("x-agentdemo-viewer")
        if (viewers or action != "state") and viewers != [guest.viewer]:
            raise HTTPException(401, "访客身份已变化，请重新打开页面。")
        if action == "leave":
            visit.forget(token)
            response = Response(status_code=204)
            response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
            return response
        if not admitted(guest.requests, 300):
            raise HTTPException(429, "请求过多，请稍后重试。")
        if action != "state":
            guest.last_use = time.time()
        elif viewers and headers.getlist("x-agentdemo-revision") == [str(guest.revision)]:
            # Polls without changes need not resend the entire document and conversation.
            # Always validate the cookie, tab identity and expiry first.
            return Response(status_code=204)
        if action == "ask":
            question = values["question"].strip()
            if not 1 <= len(question) <= 2000 or not re.fullmatch("[0-9a-f]{32}", values["id"]):
                raise bad()
            ask(visit, guest, question, values["id"])
        elif action == "stop":
            guest.cancel()
        elif action == "text":
            if len(values["text"]) > 12000:
                raise HTTPException(413, "资料最多可用 12,000 字。")
            if guest.generating:
                raise HTTPException(409, "请等当前回答结束或先停止生成。")
            guest.text = values["text"].strip()
            guest.revision += 1
        elif action == "map":
            return JSONResponse({"sources": relationships(guest.text)})
        elif action == "clear":
            guest.clear()
        return snapshot(visit, guest, with_text=action in {"state", "text", "clear"})
