import asyncio
import gzip
import json
import time
from unittest.mock import Mock

import httpx
import pytest
from fastapi import HTTPException
from starlette.requests import ClientDisconnect

from app.core.config import Settings
from app.remote import answers
from app.remote.gateway import COOKIE, MAX_REQUEST, VisitorGateway, visitor_files
from app.remote.visits import IDLE_TTL, MAX_VISITORS, digest, stamp
from app.services.workspace_turn import targets

ORIGIN = "https://visit.example.test"
CHECK = {"X-AgentDemo-Check": "1"}
GZIP = {"content-type": "application/json", "content-encoding": "gzip"}
HEADERS = {
    "Origin": ORIGIN,
    "Sec-Fetch-Site": "same-origin",
    "X-AgentDemo-Visitor": "1",
    "X-Forwarded-Proto": "https",
}


def browser(room, dist, host="127.0.0.1"):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=VisitorGateway(room, dist), client=(host, 32109)),
        base_url=ORIGIN,
        headers=HEADERS,
    )


async def join(client, room):
    code = room.invite()
    assert code not in repr(room.__dict__)
    response = await client.post("/visit/join", json={"code": code.lower().replace("-", " ")})
    assert response.status_code == 200
    assert code not in response.text
    assert COOKIE in client.cookies
    header = response.headers["set-cookie"].lower()
    for part in ("__host-", "secure", "httponly", "path=/", "samesite=strict", "max-age="):
        assert part in header
    assert "domain=" not in header
    assert client.cookies.get(COOKIE) not in response.text
    assert response.json()["turns"] == [] and response.json()["text"] == ""
    client.headers["x-agentdemo-viewer"] = response.json()["viewer"]
    return code


async def test_guest_assets_and_api_have_no_host_routes(room, dist):
    async with browser(room, dist) as client:
        for path in ("/", "/assets/guest.js"):
            r = await client.get(path)
            assert r.status_code == 200
            assert "private test" not in r.text
            assert r.headers["cache-control"] == "no-store, no-transform"
            assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
            assert r.headers["referrer-policy"] == "no-referrer"
            assert "access-control-allow-origin" not in r.headers
        assert (await client.post("/visit/state", json={})).status_code == 401
        await join(client, room)
        for path in (
            "/api/auth/local/open",
            "/api/auth/local/remote/status",
            "/api/auth/status",
            "/api/conversations",
            "/api/workspace/items",
            "/api/tasks",
            "/api/mcp",
            "/api/tools",
            "/api/health/desktop",
            "/docs",
            "/openapi.json",
            "/assets/host.js",
            "/index.html",
            "/guest.html",
            "/?code=ignored",
            "/.env",
            "/visit/%73tate",
        ):
            assert (await client.get(path)).status_code == 404
            assert (await client.post(path, json={})).status_code == 404
        assert (await client.options("/visit/state")).status_code == 404
        assert (await client.get("/visit/state")).status_code == 404


def test_missing_or_unusable_guest_build(dist):
    (dist / "assets/guest.js").unlink()
    with pytest.raises(ValueError):
        visitor_files(dist)
    (dist / "guest.html").write_text("No script")
    with pytest.raises(ValueError):
        visitor_files(dist)
    (dist / "guest.html").unlink()
    with pytest.raises(ValueError):
        visitor_files(dist)


@pytest.mark.parametrize(
    "headers",
    [
        {"host": "another.example.test"},
        {"x-forwarded-proto": "http"},
        {"x-forwarded-proto": "https, http"},
        {"Origin": "https://another.example.test"},
        {"Origin": "null"},
        {"x-agentdemo-visitor": "0"},
        {"sec-fetch-site": "cross-site"},
    ],
)
async def test_wrong_forwarding_and_cross_origin_do_not_consume_code(room, dist, headers):
    async with browser(room, dist) as client:
        payload = {"code": room.invite()}
        r = await client.post("/visit/join", headers=headers, json=payload)
        assert r.status_code == 403 and not room.visitors
        assert (await client.post("/visit/join", json=payload)).status_code == 200


async def test_only_loopback_and_trusted_browser_metadata(room, dist):
    async with browser(room, dist, "192.0.2.123") as client:
        assert (await client.get("/")).status_code == 403
    async with browser(room, dist) as client:
        del client.headers["x-forwarded-proto"]
        assert (await client.get("/")).status_code == 403


async def test_isolation_single_use_clear_leave_and_refresh(room, dist):
    async with browser(room, dist) as a, browser(room, dist) as b:
        old = room.invite()
        code = await join(a, room)
        for duplicate in (old, code):
            assert (await b.post("/visit/join", json={"code": duplicate})).status_code == 401
        await join(b, room)
        assert len(room.visitors) == 2
        text = "海棠项目的负责人是林夏。工单 TK-7810 的地点是北区机房。\n工单 TK-78101 的地点是南区机房。"
        assert (await a.post("/visit/text", json={"text": text})).json()["text"] == text
        assert "林夏" in (await a.post("/visit/map", json={})).text
        assert (await b.post("/visit/map", json={})).json() == {"sources": []}
        payload = {"id": "a" * 32, "question": "比较工单 TK-7810 和 TK-7819 的地点"}
        first = (await a.post("/visit/ask", json=payload)).json()["turns"]
        assert "北区机房" in first[0]["answer"] and "南区" not in first[0]["answer"]
        assert "未覆盖 TK-7819" in first[0]["answer"]
        assert (await a.post("/visit/ask", json=payload)).json()["turns"] == first
        assert (await a.post("/visit/state", json={})).json()["turns"] == first
        assert (await b.post("/visit/state", json={})).json()["text"] == ""
        assert (await b.post("/visit/ask", json=payload)).status_code == 409
        assert (await a.post("/visit/clear", json={})).json()["turns"] == []
        assert (await a.post("/visit/state", json={})).json()["text"] == ""
        token = a.cookies.get(COOKIE)
        assert (await a.post("/visit/leave", json={})).status_code == 204
        assert COOKIE not in a.cookies and len(room.visitors) == 1
        assert (
            await a.post("/visit/state", json={}, headers={"cookie": f"{COOKIE}={token}"})
        ).status_code == 401
        assert (await b.post("/visit/state", json={})).status_code == 200
        room.close()
        assert (await b.post("/visit/state", json={})).status_code == 410


async def test_racing_consumers_are_serialized(room, dist):
    async with browser(room, dist) as a, browser(room, dist) as b:
        payload = {"code": room.invite()}
        responses = await asyncio.gather(*(c.post("/visit/join", json=payload) for c in (a, b)))
        assert sorted(r.status_code for r in responses) == [200, 401]
        assert len(room.visitors) == 1


async def test_lifetime_limits_and_idle_removal(room, dist):
    async with browser(room, dist) as client:
        code = room.invite()
        room.invite_until = time.time() - 1
        assert (await client.post("/visit/join", json={"code": code})).status_code == 401
        for _ in range(11):
            assert (await client.post("/visit/join", json={"code": "X"})).status_code == 401
        assert (await client.post("/visit/join", json={"code": code})).status_code == 429
        await join(client, room)
        for _ in range(MAX_VISITORS - 1):
            room.join(room.invite())
        with pytest.raises(HTTPException) as raised:
            room.invite()
        assert raised.value.status_code == 409
        visitor = room.visitors[digest(client.cookies.get(COOKIE))]
        visitor.text = "Transient guest"
        visitor.last_use -= IDLE_TTL + 1
        assert (await client.post("/visit/state", json={})).status_code == 401
        assert not visitor.text
        assert room.invite()
        room.deadline = time.monotonic() - 1
        assert (await client.get("/")).status_code == 410
        assert not room.visitors and room.invite_until is None


async def test_bad_input_bounded_and_no_action_injection(room, dist):
    async with browser(room, dist) as client:
        await join(client, room)
        for payload in (b"{", b'{"text":"\\udc00"}', b"\x81", b"[]", b'{"text":1}'):
            r = await client.post(
                "/visit/text", content=payload, headers={"Content-Type": "application/json"}
            )
            assert r.status_code == 400
        assert (await client.post("/visit/state", data={"a": "b"})).status_code == 400
        for n in (12001, 70000):
            assert (await client.post("/visit/text", json={"text": "X" * n})).status_code == 413
        msg = {"id": "a" * 32, "question": "问题"}
        for extra in (
            {"tools_enabled": True},
            {"model_id": "default"},
            {"url": "https://dummy.example"},
            {"workspace": {}},
            {"question": " "},
            {"question": "A" * 2001},
            {"id": "?"},
        ):
            assert (await client.post("/visit/ask", json=msg | extra)).status_code == 400


def test_identifier_boundary_and_graph_only_in_guest_text():
    long = "巡" * 2400 + "TK-78190 西区机房。"
    assert answers.excerpts(long, "TK-7819") == []
    assert "西区机房" in answers.excerpts(long, "TK-78190")[0]
    assert "林夏" in answers.excerpts("海棠项目的负责人是林夏。", "海棠项目负责人")[0]
    assert answers.excerpts("", "未知") == []
    assert "没有找到" in answers.local_answer("未知", [])


@pytest.mark.parametrize("mode", ["done", "error", "stop", "revoke", "clear", "leave"])
async def test_gated_model_cancellation_and_no_protocol_spill(room, dist, mode, monkeypatch):
    settings = Settings.model_construct(
        llm_chat_model="fixture",
        llm_base_url="https://model.example.test/v1",
        llm_api_key="test-provider-credential",
        llm_options=Settings.model_construct().llm_options,
    )
    room.model = targets(settings)["default"]
    started, finish, closed = asyncio.Event(), asyncio.Event(), asyncio.Event()
    calls = Mock()

    async def stream(self, name, messages):
        calls(name, messages)
        try:
            yield "第一句"
            yield "<tool_"
            started.set()
            await finish.wait()
            if mode == "error":
                raise RuntimeError("test-provider-credential")
            yield "calls>ignored</tool_calls>第二句"
        finally:
            closed.set()
            if mode == "stop":
                raise RuntimeError("transport failed after cancellation")

    monkeypatch.setattr(answers.ModelGateway, "stream_messages", stream)
    async with browser(room, dist) as client:
        await join(client, room)
        payload = {"id": "b" * 32, "question": "你好"}
        assert (await client.post("/visit/ask", json=payload)).status_code == 200
        await asyncio.wait_for(started.wait(), 2)
        partial = (await client.post("/visit/state", json={})).json()
        hints = {
            "x-agentdemo-known-turns": str(partial["turns"][0]["serial"]),
            "x-agentdemo-revision": str(partial["revision"]),
        }
        r = await client.post("/visit/ask", json=payload, headers=hints)
        assert r.json()["turns"][0]["answer"] == "第一句"
        assert r.json()["external"] and "credential" not in r.text and "example.test" not in r.text
        assert calls.call_count == 1
        assert (await client.post("/visit/ask", json=payload | {"id": "c" * 32})).status_code == 409
        assert (await client.post("/visit/text", json={"text": "change"})).status_code == 409
        if mode == "revoke":
            room.close()
        elif mode in ("clear", "stop", "leave"):
            action = await client.post("/visit/" + mode, json={}, headers=hints)
            if mode == "stop":
                assert action.json()["turns"][0]["answer"] == "第一句"
                assert action.json()["turns"][0]["state"] == "stopped"
        else:
            finish.set()
        await asyncio.wait_for(closed.wait(), 2)
        result = await client.post("/visit/state", json={})
        assert all(
            text not in result.text for text in ("<tool", "ignored", "test-provider-credential")
        )
        if mode in {"done", "stop", "error"}:
            refs = await client.post("/visit/state", json={}, headers=hints)
            assert refs.json()["turns"] == [{"serial": partial["turns"][0]["serial"]}]
        if mode == "done":
            assert result.json()["turns"][0]["answer"] == "第一句第二句"
        elif mode in ("stop", "error"):
            assert result.json()["turns"][0]["state"] == ("stopped" if mode == "stop" else "error")
        elif mode == "clear":
            assert result.json()["turns"] == []
        else:
            assert result.status_code in (401, 410)


async def test_unchanged_state_is_empty_but_always_rechecks_the_visitor(room, dist):
    async with browser(room, dist) as client:
        await join(client, room)
        original = client.headers["x-agentdemo-viewer"]
        revision = {"x-agentdemo-revision": "0"}
        poll = await client.post("/visit/state", headers=revision, json={})
        assert poll.status_code == 204 and poll.content == b""
        assert poll.headers["cache-control"] == "no-store, no-transform"
        response = await client.post("/visit/text", json={"text": "red sun"})
        assert response.json()["revision"] == 1
        update = await client.post("/visit/state", headers=revision, json={})
        assert update.json()["text"] == "red sun"
        guest = next(iter(room.visitors.values()))
        before = guest.last_use
        assert (await client.post("/visit/state", json={})).status_code == 200
        assert guest.last_use == before
        await client.post("/visit/leave", json={})
        await join(client, room)
        assert client.headers["x-agentdemo-viewer"] != original
        stale = {**revision, "x-agentdemo-viewer": original}
        for action in ("state", "leave", "clear"):
            denied = await client.post("/visit/" + action, headers=stale, json={})
            assert denied.status_code == 401 and "red sun" not in denied.text
        del client.headers["x-agentdemo-viewer"]
        # Reload bootstraps the new viewer from its cookie, even with the same revision number.
        fresh = await client.post("/visit/state", headers=revision, json={})
        assert fresh.status_code == 200 and fresh.json()["text"] == ""
        assert fresh.json()["viewer"] != original


async def test_state_check_returns_only_current_metadata_even_for_matching_revisions(room, dist):
    async with browser(room, dist) as client:
        await join(client, room)
        viewer = client.headers.pop("x-agentdemo-viewer")
        guest = next(iter(room.visitors.values()))
        room.invite()  # Neither the invitation nor its metadata belongs in this reply.

        async def check(revision, text_revision, *, since=None):
            touched = guest.last_use
            headers = {
                **CHECK,
                "x-agentdemo-revision": str(revision if since is None else since),
                "x-agentdemo-compact": "1",
                "x-agentdemo-known-turns": "2",
                "accept-encoding": "gzip",
            }
            result = await client.post("/visit/state", headers=headers, json={})
            assert result.status_code == 200
            assert result.json() == {
                "check": True,
                "viewer": viewer,
                "revision": revision,
                "text_revision": text_revision,
                "expires_at": stamp(room.expires),
            }
            assert result.headers["cache-control"] == "no-store, no-transform"
            assert "content-encoding" not in result.headers and "set-cookie" not in result.headers
            assert len(result.content) < 256 and guest.last_use == touched

        await check(0, 0)  # A cold reload has a cookie and no viewer header.
        client.headers["x-agentdemo-viewer"] = viewer
        await client.post("/visit/text", json={"text": "海棠项目负责人是林夏。".ljust(12000, "甲")})
        await check(1, 1)
        await client.post("/visit/ask", json={"id": "1" * 32, "question": "海棠项目负责人是谁？"})
        await check(2, 1)
        assert (await client.post("/visit/state", json={})).json()["turns"]
        del client.headers["x-agentdemo-viewer"]
        await check(2, 1, since=0)  # Full document and history must stay out of a cold check.
        client.headers["x-agentdemo-viewer"] = viewer
        await client.post("/visit/clear", json={})
        await check(3, 3, since=2)


async def test_state_check_requires_current_cookie_and_optional_viewer(room, dist):
    async with browser(room, dist) as client:
        assert (await client.post("/visit/state", headers=CHECK, json={})).status_code == 401
        await join(client, room)
        original = client.headers["x-agentdemo-viewer"]
        assert (await client.post("/visit/leave", json={})).status_code == 204
        await join(client, room)
        viewer = client.headers["x-agentdemo-viewer"]
        duplicate = [*CHECK.items(), ("x-agentdemo-viewer", viewer), ("x-agentdemo-viewer", viewer)]
        for headers in ({**CHECK, "x-agentdemo-viewer": original}, duplicate):
            denied = await client.post("/visit/state", headers=headers, json={})
            assert denied.status_code == 401 and viewer not in denied.text
        guest = next(iter(room.visitors.values()))
        guest.last_use -= IDLE_TTL + 1
        assert (await client.post("/visit/state", headers=CHECK, json={})).status_code == 401
        assert not room.visitors


@pytest.mark.parametrize("change", ["expire", "revoke", "leave"])
async def test_state_check_revalidates_after_reading_body(room, dist, change):
    async with browser(room, dist) as client:
        await join(client, room)

        async def interrupted():
            yield b"{"
            if change == "leave":
                room.forget(client.cookies[COOKIE])
            elif change == "expire":
                room.deadline = time.monotonic() - 1
            else:
                room.close()
            yield b"}"

        reply = await client.post(
            "/visit/state",
            headers={**CHECK, "content-type": "application/json"},
            content=interrupted(),
        )
        assert reply.status_code == (401 if change == "leave" else 410)
        assert (
            "viewer" not in reply.json()
            and reply.headers["cache-control"] == "no-store, no-transform"
        )


async def test_state_check_keeps_origin_body_and_shared_request_limit(room, dist):
    async with browser(room, dist) as client:
        await join(client, room)
        guest = next(iter(room.visitors.values()))
        for field in ({"origin": "null"}, {"x-forwarded-proto": "http"}, {"host": "other.test"}):
            invalid = await client.post("/visit/state", headers={**CHECK, **field}, json={})
            assert invalid.status_code == 403
        bad = await client.post("/visit/state", headers=CHECK, json={"check": "1"})
        assert bad.status_code == 400 and not guest.requests
        guest.requests.extend([time.monotonic()] * 299)
        assert (await client.post("/visit/state", headers=CHECK, json={})).status_code == 200
        for headers in ({}, CHECK):
            limited = await client.post("/visit/state", headers=headers, json={})
            assert limited.status_code == 429 and "viewer" not in limited.json()


async def test_state_check_rejects_duplicate_invalid_or_misplaced_headers_before_actions(
    room, dist
):
    async with browser(room, dist) as client:
        payload = {"code": room.invite()}
        denied = await client.post("/visit/join", headers=CHECK, json=payload)
        assert denied.status_code == 400 and not room.visitors
        joined = await client.post("/visit/join", json=payload)
        client.headers["x-agentdemo-viewer"] = joined.json()["viewer"]
        guest = next(iter(room.visitors.values()))
        guest.set_text("保留原文")
        touched = guest.last_use
        for values in (["1", "1"], ["1", "0"], ["1, 1"], ["true"], ["0"], [""]):
            headers = [("x-agentdemo-check", value) for value in values]
            result = await client.post("/visit/state", headers=headers, json={})
            assert result.status_code == 400 and "保留原文" not in result.text
        for action, data in (
            ("ask", {"id": "1" * 32, "question": "查找原文"}),
            ("text", {"text": "新资料"}),
            ("clear", {}),
            ("stop", {}),
            ("map", {}),
            ("leave", {}),
        ):
            result = await client.post("/visit/" + action, headers=CHECK, json=data)
            assert result.status_code == 400
        assert guest.text == "保留原文" and not guest.history and guest.last_use == touched
        assert not guest.requests and not guest.turns and len(room.visitors) == 1


@pytest.mark.parametrize(
    ("action", "payload"),
    [
        ("map", {}),
        ("ask", {"id": "a" * 32, "question": "负责人是谁？"}),
        ("text", {"text": "覆盖内容"}),
        ("clear", {}),
    ],
)
async def test_stale_tab_must_review_document_before_acting(
    room, dist, monkeypatch, action, payload
):
    from app.remote import gateway

    revision = "x-agentdemo-revision"
    async with browser(room, dist) as client:
        await join(client, room)
        saved = await client.post("/visit/text", json={"text": "海棠项目的负责人是林夏。"})
        old = str(saved.json()["revision"])
        update = "海棠项目的负责人是周宁。"
        latest = await client.post("/visit/text", headers={revision: old}, json={"text": update})
        synced = str(latest.json()["revision"])
        guest = next(iter(room.visitors.values()))
        touched = guest.last_use
        with monkeypatch.context() as block:
            ask = Mock()
            graph = Mock()
            block.setattr(gateway, "ask", ask)
            block.setattr(gateway, "relationships", graph)
            for value, status in [(old, 409), ("10", 409), ("-1", 400), ("01", 400), ("", 400)]:
                response = await client.post(
                    "/visit/" + action, headers={revision: value}, json=payload
                )
                assert response.status_code == status and "周宁" not in response.text
                if status == 409:
                    assert response.json()["code"] == "text_changed"
            duplicate = [(revision, old), (revision, synced)]
            assert (
                await client.post("/visit/" + action, json=payload, headers=duplicate)
            ).status_code == 400
            ask.assert_not_called()
            graph.assert_not_called()
        assert guest.text == update and guest.last_use == touched and not guest.history
        # A second tab may have added a turn while the user is reviewing the text.
        other = {"id": "b" * 32, "question": "海棠项目的负责人是谁？"}
        assert (await client.post("/visit/ask", json=other)).status_code == 200
        assert guest.revision > int(synced)
        actual = await client.post("/visit/" + action, headers={revision: synced}, json=payload)
        assert actual.status_code == 200
        if action == "map":
            assert "周宁" in actual.text and "林夏" not in actual.text
        if action == "ask":
            assert "周宁" in actual.json()["turns"][-1]["answer"]
        if action == "text":
            assert guest.text == payload["text"]
        if action == "clear":
            assert not guest.text and not guest.history


@pytest.mark.parametrize("compressed", [False, True])
async def test_document_changed_during_upload_rechecks_before_writing(room, dist, compressed):
    async with browser(room, dist) as client:
        await join(client, room)
        guest = next(iter(room.visitors.values()))
        data = b'{"text":"first"}'
        headers = {"content-type": "application/json", "x-agentdemo-revision": "0"}
        if compressed:
            data = gzip.compress(data)
            headers.update(GZIP)

        async def body():
            yield data[:-2]
            guest.set_text("new tab")
            yield data[-2:]

        reply = await client.post("/visit/text", headers=headers, content=body())
        assert reply.status_code == 409 and reply.json()["code"] == "text_changed"
        assert guest.text == "new tab"


async def test_gzip_offer_only_in_full_snapshots_and_preserves_small_upload_receipt(room, dist):
    async with browser(room, dist) as client:
        joined = await client.post("/visit/join", json={"code": room.invite()})
        assert joined.json()["upload_encoding"] == "gzip"
        state = (await client.post("/visit/state", json={})).json()
        assert state == joined.json()
        client.headers["x-agentdemo-viewer"] = state["viewer"]
        compact = {"x-agentdemo-compact": "1", "x-agentdemo-revision": "0"}
        text = "巡检记录。" * 2400
        raw = json.dumps({"text": text}, ensure_ascii=False).encode()
        packed = gzip.compress(raw)
        assert len(packed) < len(raw) < MAX_REQUEST
        saved = await client.post("/visit/text", headers={**GZIP, **compact}, content=packed)
        assert saved.status_code == 200 and len(saved.content) == 168
        assert saved.json() == {
            **{
                key: value for key, value in state.items() if key not in {"text", "upload_encoding"}
            },
            "revision": 1,
            "text_accepted": True,
        }
        assert "content-encoding" not in saved.headers and "set-cookie" not in saved.headers
        assert saved.headers["cache-control"] == "no-store, no-transform"
        full = await client.post("/visit/state", json={})
        assert full.json() == {**state, "text": text, "revision": 1}
        assert "content-encoding" not in full.headers
        compact["x-agentdemo-revision"] = "1"
        poll = await client.post("/visit/state", headers=compact, json={})
        assert poll.status_code == 204 and not poll.content
        normalized = await client.post(
            "/visit/text",
            headers={**GZIP, **compact, "content-encoding": "GZip"},
            content=gzip.compress(b'{"text":" trimmed "}'),
        )
        assert normalized.json() == {**state, "text": "trimmed", "revision": 2}


async def test_gzip_single_complete_member_and_json_shape_required(room, dist):
    async with browser(room, dist) as client:
        await join(client, room)
        guest = next(iter(room.visitors.values()))
        guest.set_text("original")
        before = guest.last_use
        raw = b'{"text":"replacement"}'
        packed = gzip.compress(raw)
        for invalid in (
            b"",
            raw,
            packed[:-1],
            packed[:-8],
            packed + b"\0",
            packed + gzip.compress(b""),
            gzip.compress(raw[:5]) + gzip.compress(raw[5:]),
            packed[:-8] + bytes([packed[-8] ^ 1]) + packed[-7:],  # CRC
            packed[:-1] + bytes([packed[-1] ^ 1]),  # decoded size
            gzip.compress(b'{"text":1}'),
            gzip.compress(b'{"text":"x","other":"y"}'),
            gzip.compress(b'{"text":"\\udc00"}'),
            gzip.compress(b'{"text":"\xff"}'),
        ):
            result = await client.post("/visit/text", headers=GZIP, content=invalid)
            assert result.status_code == 400 and "original" not in result.text
        for encodings in (["gzip", "gzip"], ["gzip, gzip"], ["br"], ["identity"], [""]):
            headers = [("content-type", "application/json")]
            headers.extend(("content-encoding", item) for item in encodings)
            assert (
                await client.post("/visit/text", headers=headers, content=packed)
            ).status_code == 400
        wrong = {**GZIP, "content-type": "text/plain"}
        assert (await client.post("/visit/text", headers=wrong, content=packed)).status_code == 400
        assert guest.text == "original" and guest.revision == 1
        assert guest.last_use == before and not guest.requests


async def test_gzip_limits_wire_and_decoded_bytes_and_document_length(room, dist):
    async with browser(room, dist) as client:
        await join(client, room)
        guest = next(iter(room.visitors.values()))
        raw = b'{"text":"fits"}'.ljust(MAX_REQUEST)
        oversized = gzip.compress(raw, compresslevel=0)
        assert len(oversized) > MAX_REQUEST

        async def streamed():
            yield oversized[:MAX_REQUEST]
            yield oversized[MAX_REQUEST:]

        for invalid in (
            oversized,
            streamed(),
            gzip.compress(raw + b" "),
            gzip.compress(raw * 64),
            gzip.compress(b'{"text":"' + b"x" * 12001 + b'"}'),
        ):
            result = await client.post("/visit/text", headers=GZIP, content=invalid)
            assert result.status_code == 413 and guest.revision == 0
        saved = await client.post("/visit/text", headers=GZIP, content=gzip.compress(raw))
        assert saved.status_code == 200 and guest.text == "fits"


async def test_gzip_only_reads_text_for_current_cookie_and_viewer(room, dist):
    async with browser(room, dist) as client:
        reads = []

        async def stream():
            reads.append(True)
            yield gzip.compress(b'{"text":"private"}')

        assert (await client.post("/visit/text", headers=GZIP, content=stream())).status_code == 401
        await join(client, room)
        viewer = client.headers.pop("x-agentdemo-viewer")
        field = "x-agentdemo-viewer"
        for fields in ([], [(field, "other")], [(field, viewer)] * 2):
            headers = [*GZIP.items(), *fields]
            assert (
                await client.post("/visit/text", headers=headers, content=stream())
            ).status_code == 401
        client.headers[field] = viewer
        for action in ("join", "ask", "state", "map", "clear", "stop", "leave"):
            result = await client.post("/visit/" + action, headers=GZIP, content=stream())
            assert result.status_code == 400
        for headers in ({"origin": "null"}, {"x-agentdemo-visitor": "0"}, {"host": "other.test"}):
            result = await client.post("/visit/text", headers={**GZIP, **headers}, content=stream())
            assert result.status_code == 403
        assert not reads
        guest = next(iter(room.visitors.values()))
        guest.requests.extend([time.monotonic()] * 300)
        result = await client.post("/visit/text", headers=GZIP, content=stream())
        assert result.status_code == 429 and guest.revision == 0


@pytest.mark.parametrize("change", ["expire", "revoke", "leave"])
async def test_gzip_revalidates_before_decoding_after_slow_upload(room, dist, change):
    async with browser(room, dist) as client:
        await join(client, room)

        async def interrupted():
            yield b"bad gzip"
            if change == "leave":
                room.forget(client.cookies[COOKIE])
            elif change == "expire":
                room.deadline = time.monotonic() - 1
            else:
                room.close()
            yield b"trailer"

        result = await client.post("/visit/text", headers=GZIP, content=interrupted())
        assert result.status_code == (401 if change == "leave" else 410)
        assert not room.visitors


@pytest.mark.parametrize("case", ["plain", "gzip", "disconnect", "state", "stale", "revoke"])
async def test_only_live_text_upload_timeouts_return_json(room, dist, case, monkeypatch):
    async with browser(room, dist) as client:
        await join(client, room)
        guest = next(iter(room.visitors.values()))
        guest.set_text("private")
        before = guest.last_use
        headers = GZIP if case == "gzip" else {"content-type": "application/json"}
        if case == "stale":
            client.headers["x-agentdemo-viewer"] = "stale"

        async def stalled():
            yield b"partial"
            if case == "disconnect":
                raise ClientDisconnect
            if case == "revoke":
                room.close()
            await asyncio.sleep(0)  # Let the actual asyncio deadline interrupt receive().
            pytest.fail("the stalled request outlasted its deadline")

        path = "/visit/state" if case == "state" else "/visit/text"
        monkeypatch.setattr("app.remote.gateway.body_timeout", lambda *_: 0)
        result = await client.post(path, headers=headers, content=stalled())
        assert result.headers["cache-control"] == "no-store, no-transform"
        if case == "revoke":
            assert result.status_code == 410 and not room.visitors
            return
        assert result.status_code == 408
        assert guest.text == "private" and guest.last_use == before and guest.revision == 1
        if case in {"plain", "gzip"}:
            assert result.json() == {"detail": "上传超时，请核对保存状态，必要时缩短资料再试。"}
        else:
            assert not result.content


async def test_large_history_reuses_only_declared_terminal_turns(room, dist):
    known = "x-agentdemo-known-turns"
    revision = "x-agentdemo-revision"
    async with browser(room, dist) as client:
        await join(client, room)
        guest = next(iter(room.visitors.values()))
        text = "。".join(f"工单 TK-7810 第{n}段" + "甲" * 360 for n in range(3))
        await client.post("/visit/text", json={"text": text})
        source = {revision: str(guest.revision)}
        question = {"question": "查询 TK-7810"}
        for n in range(12):
            if n == 10:
                guest.turns.clear()  # Start the next minute of the fixture.
            payload = {**question, "id": f"{n:032x}"}
            result = await client.post("/visit/ask", headers=source, json=payload)
            assert result.status_code == 200
        turns = result.json()["turns"]
        keys = [turn["serial"] for turn in turns]
        assert len(set(keys)) == 12 and sorted(keys) == keys
        assert len(result.content) > 75000
        headers = {**source, known: ",".join(map(str, keys)), "x-agentdemo-compact": "1"}
        refs = [{"serial": key} for key in keys]
        poll = await client.post("/visit/state", headers=headers, json={})
        assert poll.json()["turns"] == refs and poll.json()["text_unchanged"]
        assert len(poll.content) < 512 and poll.headers["cache-control"] == "no-store, no-transform"
        assert "content-encoding" not in poll.headers
        save = await client.post("/visit/text", headers=headers, json={"text": text + "。"})
        assert save.json()["turns"] == refs and save.json()["text_accepted"]
        headers[revision] = str(save.json()["revision"])
        payload = {**question, "id": f"{12:032x}"}
        updated = await client.post("/visit/ask", headers=headers, json=payload)
        current = updated.json()["turns"]
        assert current[:-1] == refs[1:] and current[-1]["serial"] > keys[-1]
        assert (
            "TK-7810" in current[-1]["answer"] and len(updated.content) < len(result.content) / 10
        )
        full = (await client.post("/visit/state", json={})).json()
        assert full["turns"] == turns[1:] + current[-1:]
        # Reusing the same request id after clearing must not alias an old answer.
        await client.post("/visit/clear", json={})
        await client.post("/visit/text", json={"text": "工单 TK-7810 已关闭。"})
        headers[revision] = str(guest.revision)
        new = await client.post("/visit/ask", headers=headers, json=payload)
        assert new.json()["turns"][0]["serial"] > current[-1]["serial"]
        assert "已关闭" in new.json()["turns"][0]["answer"]


async def test_history_hints_need_current_viewer_and_bounded_unambiguous_values(room, dist):
    known = "x-agentdemo-known-turns"
    revision = ("x-agentdemo-revision", "1")
    async with browser(room, dist) as client:
        await join(client, room)
        await client.post("/visit/text", json={"text": "海棠项目负责人是林夏。"})
        payload = {"question": "海棠项目负责人是谁？", "id": "0" * 32}
        first = await client.post("/visit/ask", headers=[revision, (known, "2")], json=payload)
        turns = first.json()["turns"]
        assert turns[0]["serial"] == 2 and "林夏" in turns[0]["answer"]
        for fields in (
            ["2", "2"],
            ["2,2"],
            ["02"],
            ["2, 3"],
            ["2,-1"],
            ["2,"],
            ["2,0"],
            ["2," + "9" * 5000],
            [",".join(map(str, range(1, 14)))],
        ):
            options = [revision] + [(known, field) for field in fields]
            reply = await client.post("/visit/state", headers=options, json={})
            assert reply.json()["turns"] == turns
        for options in ([(known, "2")], [(known, "2"), ("x-agentdemo-revision", "99")]):
            reply = await client.post("/visit/state", headers=options, json={})
            assert reply.json()["turns"] == turns
        options = [revision, (known, "2")]
        reply = await client.post("/visit/state", headers=options, json={})
        assert reply.json()["turns"] == [{"serial": 2}]
        del client.headers["x-agentdemo-viewer"]
        fresh = await client.post("/visit/state", headers=options, json={})
        assert fresh.json()["turns"] == turns
        client.headers["x-agentdemo-viewer"] = "different"
        stale = await client.post("/visit/state", headers=options, json={})
        assert stale.status_code == 401 and "林夏" not in stale.text


async def test_large_document_synced_once_then_only_conversation_updates(room, dist):
    compact = {"x-agentdemo-compact": "1"}
    async with browser(room, dist) as client:
        await join(client, room)
        text = ("每日巡检。" * 3000)[:11990] + "海棠项目负责人是林夏"
        assert len(text) == 12000
        saved = await client.post("/visit/text", headers=compact, json={"text": text})
        assert saved.json()["text_accepted"] is True and "text" not in saved.json()
        assert saved.json()["revision"] == 1 and len(saved.content) == 168
        assert "content-encoding" not in saved.headers
        question = {"id": "c" * 32, "question": "海棠项目负责人是谁？"}
        first = (await client.post("/visit/ask", json=question)).json()
        assert "林夏" in first["turns"][0]["answer"]
        since = {**compact, "x-agentdemo-revision": "1"}
        reply = await client.post("/visit/state", headers=since, json={})
        state = reply.json()
        assert state["text_unchanged"] is True and "text" not in state
        assert "upload_encoding" not in state and "upload_encoding" not in first
        assert state["turns"] == first["turns"] and len(reply.content) < 4096
        assert reply.headers["cache-control"] == "no-store, no-transform"
        assert "content-encoding" not in reply.headers
        current = {**since, "x-agentdemo-revision": str(state["revision"])}
        assert (await client.post("/visit/state", headers=current, json={})).status_code == 204
        # An older client and an initial load still receive the whole document.
        for headers in ({"x-agentdemo-revision": "1"}, compact):
            full = await client.post("/visit/state", headers=headers, json={})
            assert full.json()["text"] == text and len(full.content) > 36000
        # Another tab of the same browser changes the document, then clears it.
        change = await client.post("/visit/text", headers=compact, json={"text": " 乙 "})
        assert change.json()["text"] == "乙" and "text_accepted" not in change.json()
        assert (await client.post("/visit/state", headers=current, json={})).json()["text"] == "乙"
        await client.post("/visit/clear", json={})
        clear = (await client.post("/visit/state", headers=current, json={})).json()
        assert clear["text"] == "" and clear["turns"] == []


async def test_document_poll_optimization_never_substitutes_for_authentication(room, dist):
    option = ("x-agentdemo-compact", "1")
    version = ("x-agentdemo-revision", "1")
    async with browser(room, dist) as client:
        assert (
            await client.post("/visit/state", headers=[option, version], json={})
        ).status_code == 401
        await join(client, room)
        await client.post("/visit/text", json={"text": "例行检查"})
        guest = next(iter(room.visitors.values()))
        guest.revision += 1
        for headers in (
            [option, version, version],
            [option, option, version],
            [option, ("x-agentdemo-revision", "-1")],
            [option, ("x-agentdemo-revision", "01")],
            [option, ("x-agentdemo-revision", "9" * 5000)],
            [option, ("x-agentdemo-revision", "3")],
            [("x-agentdemo-compact", "true"), version],
        ):
            result = await client.post("/visit/state", json={}, headers=headers)
            assert result.json()["text"] == "例行检查"
        stale = [option, version, ("x-agentdemo-viewer", "wrong")]
        assert (await client.post("/visit/state", headers=stale, json={})).status_code == 401
        del client.headers["x-agentdemo-viewer"]
        fresh = await client.post("/visit/state", headers=[option, version], json={})
        assert fresh.json()["text"] == "例行检查"
        room.close()
        assert (
            await client.post("/visit/state", headers=[option, version], json={})
        ).status_code == 410


async def test_longer_upload_window_only_for_current_guest_and_recheck_after_body(room, dist):
    from starlette.requests import Request

    from app.remote.gateway import body_timeout

    async with browser(room, dist) as client:
        await join(client, room)
        viewer = client.headers["x-agentdemo-viewer"]
        token = client.cookies[COOKIE]
        headers = [
            (b"cookie", f"{COOKIE}={token}".encode()),
            (b"x-agentdemo-viewer", viewer.encode()),
        ]
        request = Request({"type": "http", "headers": headers})
        assert body_timeout(request, room, "text") == 30
        assert body_timeout(request, room, "state") == 8
        for incomplete in (headers[:1], headers[1:], headers * 2):
            assert body_timeout(Request({"type": "http", "headers": incomplete}), room, "text") == 8

        async def interrupted():
            yield b'{"text":'
            room.forget(token)
            yield b'"private"}'

        result = await client.post(
            "/visit/text", content=interrupted(), headers={"content-type": "application/json"}
        )
        assert result.status_code == 401 and not room.visitors
        assert body_timeout(request, room, "text") == 8


def test_rotating_an_invitation_near_expiry_has_a_new_id_even_with_same_deadline(room):
    room.expires = time.time() + 90
    old_code = room.invite()
    old_id = room.invite_id
    old_expiry = room.invite_until
    code = room.invite()
    assert room.invite_until == old_expiry and room.invite_id != old_id
    with pytest.raises(HTTPException):
        room.join(old_code)
    room.join(code)
    assert room.invite_id is None and room.invite_until is None
