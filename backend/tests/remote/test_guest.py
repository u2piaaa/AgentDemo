import asyncio
import time
from unittest.mock import Mock

import httpx
import pytest
from fastapi import HTTPException

from app.core.config import Settings
from app.remote import answers
from app.remote.gateway import COOKIE, VisitorGateway, visitor_files
from app.remote.visits import IDLE_TTL, MAX_VISITORS, digest
from app.services.workspace_turn import targets

ORIGIN = "https://visit.example.test"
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
            assert r.headers["cache-control"] == "no-store"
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

    monkeypatch.setattr(answers.ModelGateway, "stream_messages", stream)
    async with browser(room, dist) as client:
        await join(client, room)
        payload = {"id": "b" * 32, "question": "你好"}
        assert (await client.post("/visit/ask", json=payload)).status_code == 200
        await asyncio.wait_for(started.wait(), 2)
        r = await client.post("/visit/ask", json=payload)
        assert r.json()["turns"][0]["answer"] == "第一句"
        assert r.json()["external"] and "credential" not in r.text and "example.test" not in r.text
        assert calls.call_count == 1
        assert (await client.post("/visit/ask", json=payload | {"id": "c" * 32})).status_code == 409
        assert (await client.post("/visit/text", json={"text": "change"})).status_code == 409
        if mode == "revoke":
            room.close()
        elif mode in ("clear", "stop", "leave"):
            await client.post("/visit/" + mode, json={})
        else:
            finish.set()
        await asyncio.wait_for(closed.wait(), 2)
        result = await client.post("/visit/state", json={})
        assert all(
            text not in result.text for text in ("<tool", "ignored", "test-provider-credential")
        )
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
        assert poll.headers["cache-control"] == "no-store"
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
