"""The visitor listener is a separate ASGI application, never a proxy to the desktop."""

import asyncio
import gzip
import json
import math
from pathlib import Path
import re
import time
from typing import Literal
import zlib

from fastapi import HTTPException
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, Response

from app.remote.answers import ask, relationships
from app.remote.visits import MAX_TURNS, Visit, Visitor, admitted, digest, stamp

COOKIE = "__Host-AgentDemoVisitor"
HEADERS = {
    # Relay/CDN HTML rewriting can otherwise add scripts to the isolated visitor page.
    "Cache-Control": "no-store, no-transform",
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
_CODING = re.compile(
    r"([!#$%&'*+.^_`|~a-zA-Z0-9-]+)(?:[ \t]*;[ \t]*[qQ]=(0(?:\.[0-9]{0,3})?|1(?:\.0{0,3})?))?"
)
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


def _asset_response(data: bytes, mime: str, packed: bytes, encodings: list[str]) -> Response:
    """Negotiate only prebuilt assets. Explicit codings override '*' (RFC 9110 §12.5.3)."""
    weights: dict[str, float] = {}
    valid = True
    for field in encodings:
        for item in field.split(","):
            item = item.strip(" \t")
            if not item:
                continue
            match = _CODING.fullmatch(item)
            if not match:
                valid = False
                continue
            name = match[1].lower()
            if name == "x-gzip":
                name = "gzip"
            if name in ("gzip", "identity", "*"):
                # A later duplicate must never undo an explicit refusal.
                weights[name] = min(weights.get(name, 1.0), float(match[2] or "1"))

    wildcard = weights.get("*")
    identity_q = weights.get("identity", 0 if wildcard == 0 else None)
    gzip_q = weights.get("gzip", wildcard or 0)
    prefer_gzip = len(packed) < len(data) and gzip_q >= (identity_q or 0)
    headers = {"Vary": "Accept-Encoding"}
    if valid and gzip_q > 0 and (identity_q == 0 or prefer_gzip):
        headers["Content-Encoding"] = "gzip"
        return Response(packed, media_type=mime, headers=headers)
    if identity_q == 0:
        return Response(status_code=406, headers=headers)
    return Response(data, media_type=mime, headers=headers)


def bad() -> HTTPException:
    return HTTPException(400, "请求格式不正确。")


def current_visitor(request: Request, visit: Visit) -> Visitor | None:
    token = request.cookies.get(COOKIE, "")
    if re.fullmatch(r"[\w-]{43}", token, re.ASCII):
        return visit.visitors.get(digest(token))
    return None


def _current_tab(request: Request, visit: Visit) -> bool:
    guest = current_visitor(request, visit)
    return guest is not None and request.headers.getlist("x-agentdemo-viewer") == [guest.viewer]


def body_timeout(request: Request, visit: Visit, action: str) -> int:
    # A slow upload may take longer than an ordinary command. Only a current visitor
    # in their own tab can occupy a connection for longer. Recheck after reading.
    return 30 if action == "text" and _current_tab(request, visit) else 8


def _unpack_upload(data: bytearray) -> bytes:
    # A single bounded inflate verifies the gzip trailer without following extra members.
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        raw = decoder.decompress(data, MAX_REQUEST + 1)
    except zlib.error:
        raise bad() from None
    if len(raw) > MAX_REQUEST:
        raise HTTPException(413, "请求过大，请缩短内容。")
    if not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
        raise bad()
    return raw


async def body(request: Request, visit: Visit, action: str) -> dict:
    if request.headers.getlist("content-type") != ["application/json"]:
        raise bad()
    encodings = request.headers.getlist("content-encoding")
    if encodings:
        if action != "text" or len(encodings) != 1 or encodings[0].lower() != "gzip":
            raise bad()
        if not _current_tab(request, visit):
            raise HTTPException(401, "访客身份已变化，请重新打开页面。")
    size = request.headers.getlist("content-length")
    if size and (
        len(size) != 1 or not re.fullmatch(r"[0-9]{1,6}", size[0]) or int(size[0]) > MAX_REQUEST
    ):
        raise HTTPException(413, "请求过大，请缩短内容。")
    parts = bytearray()
    try:
        async with asyncio.timeout(body_timeout(request, visit, action)):
            async for part in request.stream():
                if len(parts) + len(part) > MAX_REQUEST:
                    raise HTTPException(413, "请求过大，请缩短内容。")
                parts.extend(part)
    except TimeoutError:
        if action == "text":
            visit.prune()
            if _current_tab(request, visit):
                raise HTTPException(408, "上传超时，请核对保存状态，必要时缩短资料再试。") from None
        raise
    if encodings:
        visit.prune()
        if not _current_tab(request, visit):
            raise HTTPException(401, "访客身份已变化，请重新打开页面。")
        raw = _unpack_upload(parts)
    else:
        raw = parts
    try:
        obj = json.loads(raw.decode("utf8"))
        if not isinstance(obj, dict) or obj.keys() != SHAPES[action]:
            raise bad()
        for val in obj.values():
            if not isinstance(val, str) or "\0" in val:
                raise bad()
            val.encode("utf-8")  # also reject unpaired Unicode surrogates
        return obj
    except (RecursionError, ValueError):
        raise bad() from None


def known_turns(guest: Visitor, fields: list[str], version: int | None) -> frozenset[int]:
    """Only reuse terminal turns known *before* applying the current command."""
    if version is None or version > guest.revision or len(fields) != 1:
        return frozenset()
    parts = fields[0].split(",", MAX_TURNS)
    if (
        len(parts) > MAX_TURNS
        or len(set(parts)) != len(parts)
        or not all(re.fullmatch(r"[1-9][0-9]{0,11}", part) for part in parts)
    ):
        return frozenset()
    requested = {int(part) for part in parts}
    return frozenset(
        turn["serial"]
        for turn in guest.history
        if turn.get("serial") in requested and turn["state"] in {"done", "error", "stopped"}
    )


def snapshot(
    visit: Visit,
    guest: Visitor,
    *,
    with_text=False,
    known: frozenset[int] = frozenset(),
    text_status: Literal["text_accepted", "text_unchanged"] | None = None,
):
    data = {
        "viewer": guest.viewer,
        "expires_at": stamp(visit.expires),
        "local": visit.model.key == "local",
        "external": visit.model.key != "local" and not visit.model.settings.primary.loopback,
        "turns": [
            {"serial": turn["serial"]} if turn.get("serial") in known else turn
            for turn in guest.history
        ],
        "revision": guest.revision,
    }
    if text_status:
        data[text_status] = True
    elif with_text:
        data["text"] = guest.text
        data["upload_encoding"] = "gzip"
    return JSONResponse(data)


class VisitorGateway:
    def __init__(self, visit: Visit, root: Path):
        self.visit = visit
        self.assets = visitor_files(root)
        self._gzip = {
            path: gzip.compress(data, compresslevel=6, mtime=0)
            for path, (data, _) in self.assets.items()
            if path.endswith((".js", ".css", ".svg"))
        }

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
            if path in self._gzip:
                return _asset_response(
                    content, media_type, self._gzip[path], headers.getlist("accept-encoding")
                )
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
        checks = headers.getlist("x-agentdemo-check")
        if checks and (action != "state" or checks != ["1"]):
            raise bad()
        values = await body(request, visit, action)
        visit.prune()
        if not visit.active:
            raise HTTPException(410, "本次访问已结束。")
        guest = current_visitor(request, visit)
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
            visit.forget(request.cookies[COOKIE])
            response = Response(status_code=204)
            response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
            return response
        if not admitted(guest.requests, 300):
            raise HTTPException(429, "请求过多，请稍后重试。")
        if checks:
            # Revalidate a slow transfer without resending content or extending idle time.
            return JSONResponse(
                {
                    "check": True,
                    "viewer": guest.viewer,
                    "revision": guest.revision,
                    "text_revision": guest.text_revision,
                    "expires_at": stamp(visit.expires),
                }
            )
        compact = viewers == [guest.viewer] and headers.getlist("x-agentdemo-compact") == ["1"]
        versions = headers.getlist("x-agentdemo-revision")
        version = (
            int(versions[0])
            if len(versions) == 1 and re.fullmatch(r"(?:0|[1-9][0-9]{0,11})", versions[0])
            else None
        )
        known = (
            known_turns(guest, headers.getlist("x-agentdemo-known-turns"), version)
            if viewers
            else frozenset()
        )
        if action != "state":
            # Older clients omit the version. Once supplied it must describe the
            # document in this tab. An answer-only update must not block commands.
            if versions and action in {"ask", "map", "text", "clear"}:
                if version is None:
                    raise bad()
                if not guest.text_revision <= version <= guest.revision:
                    return JSONResponse(
                        {
                            "code": "text_changed",
                            "detail": "另一个页面已修改资料。请核对最新内容后重试。",
                        },
                        status_code=409,
                    )
            guest.last_use = time.time()
        elif viewers:
            if version == guest.revision:
                return Response(status_code=204)
            # Only the current cookie and tab may claim a synchronized document.
            # Missing, conflicting or future revisions always get a full snapshot.
            if compact and version is not None and guest.text_revision <= version < guest.revision:
                return snapshot(visit, guest, known=known, text_status="text_unchanged")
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
            guest.set_text(values["text"].strip())
            # The submitting browser can reuse exactly what it sent. A change in
            # normalization (such as leading whitespace) requires the actual text.
            if compact and guest.text == values["text"]:
                return snapshot(visit, guest, known=known, text_status="text_accepted")
        elif action == "map":
            return JSONResponse({"sources": relationships(guest.text)})
        elif action == "clear":
            guest.clear()
        return snapshot(visit, guest, known=known, with_text=action in {"state", "text", "clear"})
