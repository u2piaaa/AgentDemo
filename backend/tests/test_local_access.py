"""Real password sessions, account isolation and the desktop-only entry boundary."""

import asyncio
from dataclasses import dataclass
from hashlib import sha256
import os
from uuid import uuid4

import httpx2 as httpx
import pytest
from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.routes.local_access import router
from app.api.routes.remote_access import router as remote_router
from app.core.config import get_settings
from app.core.loopback import listeners
from app.core.security import hash_password
from app.db.database import get_session
from app.main import create_app
from app.models.user import AuthRateLimit, User
from app.remote.service import RemoteService
from app.services.local_access import LocalAccess, PersonalProfile

ORIGIN = "http://127.0.0.1:5173"
LOCAL = "/api/auth/local/"
HEADERS = {"origin": ORIGIN, "sec-fetch-site": "same-origin", "x-agentdemo-local": "1"}
SECRET = "Synthetic launch passphrase!"
pytestmark = pytest.mark.integration


@dataclass
class Store:
    payload: bytes | None = None
    same_user: bool = True

    def owns_connection(self, client, server):
        return self.same_user and (client, server) == (43210, 5173)

    def read(self):
        return self.payload

    def write(self, data):
        self.payload = data


def authorization(r):
    return {"authorization": "Bearer " + r.json()["token"]}


@pytest.fixture
async def desktop(monkeypatch):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires test PostgreSQL")
    assert "test" in url.rsplit("/", 1)[-1]
    engine = create_async_engine(url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    app = create_app()
    app.include_router(router, prefix="/api")
    app.include_router(remote_router, prefix="/api")
    store = Store()
    app.state.local_access = LocalAccess(store, 5173)
    settings = get_settings()
    for name, value in [("agent_access_token", ""), ("auth_rate_ip_limit", 100),
                        ("auth_rate_account_limit", 100), ("auth_max_sessions", 5)]:
        monkeypatch.setattr(settings, name, value)
    name = "test_" + uuid4().hex
    account = {"username": name, "password": "Synthetic account passphrase!"}

    async def database():
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_session] = database
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 43210))
    try:
        async with httpx.AsyncClient(transport=transport, base_url=ORIGIN, headers=HEADERS) as client:
            yield client, app, store, account, sessions
    finally:
        names = [name]
        if store.payload and store.payload.startswith(b"{"):
            names.append(PersonalProfile.model_validate_json(store.payload).personal_name)
        async with sessions() as session:
            await session.execute(delete(User).where(User.username_normalized.in_(names)))
            keys = [sha256(k.encode()).hexdigest() for k in (
                "ip:127.0.0.1", f"account:127.0.0.1:{name}", "account:127.0.0.1:@local-unlock",
            )]
            await session.execute(delete(AuthRateLimit).where(AuthRateLimit.key.in_(keys)))
            await session.commit()
        await engine.dispose()


async def test_only_verified_owner_from_the_exact_desktop_origin_can_open(desktop, monkeypatch):
    client, app, store, _, _ = desktop
    assert (await client.get("/api/auth/status")).json() == {"required": False, "local": True}
    for headers in (
        {"origin": "https://example.invalid"}, {"origin": "http://127.0.0.1:8000"},
        {"host": "elsewhere.invalid"}, {"x-forwarded-for": "127.0.0.1"},
        {"sec-fetch-site": "cross-site"}, {"x-agentdemo-local": ""}, {"content-type": "text/plain"},
    ):
        response = await client.post(LOCAL + "open", headers=headers, json={})
        assert response.status_code == 403
    for peer in ["::1", "192.0.2.1"]:
        transport = httpx.ASGITransport(app=app, client=(peer, 43210))
        async with httpx.AsyncClient(transport=transport, base_url=ORIGIN, headers=HEADERS) as other:
            assert (await other.post(LOCAL + "open", json={})).status_code == 403
    store.same_user = False
    assert (await client.post(LOCAL + "open", json={})).status_code == 403
    store.same_user = True
    assert (await client.post("http://127.0.0.1:8000" + LOCAL + "open", json={})).status_code == 403
    monkeypatch.setattr(get_settings(), "agent_access_token", "fixture-only")
    assert (await client.post(LOCAL + "open", json={})).status_code == 401
    assert store.payload is None
    del app.state.local_access
    assert (await client.get("/api/auth/status")).json() == {"required": True}
    assert (await client.post(LOCAL + "open", headers={"x-agent-access-token": "fixture-only"},
                              json={})).status_code == 404


async def test_concurrent_first_launch_restart_and_normal_session_are_isolated(desktop):
    client, app, store, account, sessions = desktop
    original = await client.post("/api/auth/register", json=account)
    a, b = await asyncio.gather(*(client.post(LOCAL + "open", json={}) for _ in range(2)))
    owner = a.json()["user"]
    assert owner["username"] == "本地工作区" and owner == b.json()["user"]
    assert owner["id"] != original.json()["user"]["id"] and a.json()["token"] != b.json()["token"]
    assert a.headers["cache-control"] == "no-store" and not a.json()["linked"]
    assert (await client.get("/api/auth/me", headers=authorization(b))).json() == owner
    assert (await client.get("http://127.0.0.1:8000/api/auth/me", headers=authorization(b))).status_code == 401
    assert (await client.get("/api/auth/me", headers={**authorization(b), "forwarded": "for=proxy"})).status_code == 401
    assert (await client.get("/api/conversations")).status_code == 401
    profile = PersonalProfile.model_validate_json(store.payload)
    async with sessions() as session:
        local = await session.get(User, profile.personal)
        assert local.username == profile.personal_name and local.password_hash.startswith("$argon2")
    assert (await client.post("/api/auth/login", json={
        **account, "username": profile.personal_name,
    })).status_code == 422
    app.state.local_access = LocalAccess(store, 5173)
    assert (await client.get("/api/auth/me", headers=authorization(a))).status_code == 401
    assert (await client.get("/api/auth/me", headers=authorization(original))).status_code == 200
    after = await client.post(LOCAL + "open", json={})
    assert after.json()["user"] == owner
    assert (await client.post("/api/auth/logout", headers=authorization(after))).status_code == 204
    assert (await client.get(LOCAL + "current", headers=authorization(after))).status_code == 401
    assert (await client.get("/api/auth/me", headers=authorization(after))).status_code == 401


async def test_link_requires_password_keeps_both_histories_and_verifies_binding(desktop):
    client, app, store, account, sessions = desktop
    old = await client.post("/api/auth/register", json=account)
    local = await client.post(LOCAL + "open", json={})
    async def titles(response):
        result = await client.get("/api/conversations", headers=authorization(response))
        assert result.status_code == 200
        return [r["title"] for r in result.json()]

    for response, title in ((old, "Old account"), (local, "Local note")):
        assert (await client.post("/api/conversations", headers=authorization(response),
                                  json={"title": title})).status_code == 200
    assert (await client.post(LOCAL + "link", json=account, headers=authorization(old))).status_code == 403
    wrong = await client.post(LOCAL + "link", json={**account, "password": "wrong"},
                              headers=authorization(local))
    assert wrong.status_code == 403
    assert await titles(local) == ["Local note"]
    linked = await client.post(LOCAL + "link", json=account, headers=authorization(local))
    assert linked.json()["linked"] and await titles(linked) == ["Old account"]
    assert account["password"].encode() not in store.payload
    assert (await client.get("/api/auth/me", headers=authorization(local))).status_code == 401
    app.state.local_access = LocalAccess(store, 5173)
    reopened = await client.post(LOCAL + "open", json={})
    assert reopened.json()["linked"] and await titles(reopened) == ["Old account"]
    unlinked = await client.post(LOCAL + "unlink", headers=authorization(reopened), json={})
    assert not unlinked.json()["linked"] and await titles(unlinked) == ["Local note"]
    assert await titles(old) == ["Old account"]
    await client.post(LOCAL + "link", json=account, headers=authorization(unlinked))
    async with sessions() as session:
        await session.execute(update(User).where(User.username == account["username"])
                              .values(password_hash=hash_password("New synthetic password")))
        await session.commit()
    fallback = await client.post(LOCAL + "open", json={})
    assert fallback.json()["lost_link"] and await titles(fallback) == ["Local note"]


async def test_startup_password_and_lock_revoke_other_desktop_sessions(desktop, monkeypatch):
    client, app, store, account, _ = desktop
    ordinary = await client.post("/api/auth/register", json=account)
    one = await client.post(LOCAL + "open", json={})
    two = await client.post(LOCAL + "open", json={})
    for invalid in ("short", " " * 10):
        assert (await client.post(LOCAL + "password", headers=authorization(one),
                                  json={"new_password": invalid})).status_code in (400, 422)
    assert (await client.post(LOCAL + "lock", headers=authorization(one), json={})).status_code == 409
    setting = await client.post(LOCAL + "password", headers=authorization(one),
                                json={"new_password": SECRET})
    assert setting.json()["protected"] and SECRET.encode() not in store.payload
    assert b"$argon2id$" in store.payload
    for previous in (one, two):
        assert (await client.get("/api/auth/me", headers=authorization(previous))).status_code == 401
    assert (await client.get("/api/auth/me", headers=authorization(ordinary))).status_code == 200
    assert (await client.post(LOCAL + "open", json={})).json() == {"locked": True}
    assert (await client.post(LOCAL + "open", json={"password": "wrong"})).status_code == 403
    unlocked = await client.post(LOCAL + "open", json={"password": SECRET})
    assert unlocked.json()["user"] == one.json()["user"]
    assert (await client.get(LOCAL + "current", headers=authorization(unlocked))).status_code == 204
    assert (await client.post(LOCAL + "lock", headers=authorization(setting), json={})).status_code == 204
    expired = await client.get(LOCAL + "current", headers=authorization(unlocked))
    assert expired.status_code == 401 and expired.headers["X-AgentDemo-Reopen"] == "1"
    assert (await client.get("/api/auth/me", headers=authorization(unlocked))).status_code == 401
    app.state.local_access = LocalAccess(store, 5173)
    assert (await client.post(LOCAL + "open", json={})).json() == {"locked": True}
    reopened = await client.post(LOCAL + "open", json={"password": SECRET})
    assert (await client.post(LOCAL + "password", headers=authorization(reopened),
                              json={"new_password": None})).status_code == 403
    updated = await client.post(LOCAL + "password", headers=authorization(reopened), json={
        "current_password": SECRET, "new_password": SECRET + "2",
    })
    assert updated.json()["protected"]
    assert (await client.post(LOCAL + "open", json={"password": SECRET})).status_code == 403
    cleared = await client.post(LOCAL + "password", headers=authorization(updated), json={
        "current_password": SECRET + "2", "new_password": None,
    })
    assert not cleared.json()["protected"]
    assert (await client.post(LOCAL + "open", json={})).json()["user"] == one.json()["user"]
    assert (await client.post(LOCAL + "password", headers=authorization(cleared),
                              json={"new_password": SECRET})).status_code == 200
    monkeypatch.setattr(get_settings(), "auth_rate_account_limit", 1)
    assert (await client.post(LOCAL + "open", json={"password": "wrong"})).status_code == 429


async def test_unreadable_or_missing_profile_never_unlocks_a_saved_identity(desktop):
    client, app, store, _, _ = desktop
    first = await client.post(LOCAL + "open", json={})
    data = store.payload
    try:
        for invalid in (b"private-test-marker", None):
            store.payload = invalid
            result = await client.post(LOCAL + "open", json={})
            assert result.status_code == 503 and "private-test-marker" not in result.text
            assert store.payload == invalid
    finally:
        store.payload = data
    assert (await client.post(LOCAL + "open", json={})).json()["user"] == first.json()["user"]


async def test_linked_page_refreshes_do_not_evict_password_sessions(desktop, monkeypatch):
    client, _, _, account, _ = desktop
    monkeypatch.setattr(get_settings(), "auth_max_sessions", 2)
    ordinary = await client.post("/api/auth/register", json=account)
    local = await client.post(LOCAL + "open", json={})
    first = await client.post(LOCAL + "link", headers=authorization(local), json=account)
    other = await client.post(LOCAL + "open", json={})
    fresh = await client.post(LOCAL + "open", json={})
    assert (await client.get("/api/auth/me", headers=authorization(first))).status_code == 401
    for item in (ordinary, other, fresh):
        assert (await client.get("/api/auth/me", headers=authorization(item))).json() == ordinary.json()["user"]
    for _ in range(2):
        assert (await client.post("/api/auth/login", json=account)).status_code == 200
    assert (await client.get("/api/auth/me", headers=authorization(ordinary))).status_code == 401
    assert (await client.get("/api/auth/me", headers=authorization(fresh))).status_code == 200


async def test_only_local_owner_can_signal_native_settings_without_any_configuration(desktop):
    client, app, store, account, _ = desktop
    local = authorization(await client.post(LOCAL + "open", json={}))
    regular = authorization(await client.post("/api/auth/register", json=account))
    path = LOCAL + "model-settings"
    assert (await client.post(path, json={}, headers=local)).status_code == 404
    calls = []
    app.state.show_model_settings = lambda: calls.append(True)
    assert (await client.post(path, json={}, headers=regular)).status_code == 403
    assert (await client.post(path, json={}, headers={**local, "origin": "https://example.org"})).status_code == 403
    store.same_user = False
    assert (await client.post(path, json={}, headers=local)).status_code == 403
    store.same_user = True
    for url, payload in ((path, {"key": "never-echo"}), (path + "?url=never-echo", {})):
        bad = await client.post(url, json=payload, headers=local)
        assert bad.status_code == 400 and "never-echo" not in bad.text
    assert calls == []
    old = store.payload
    response = await client.post(path, json={}, headers=local)
    assert response.status_code == 204 and not response.content
    assert calls == [True] and store.payload == old


async def test_remote_controls_follow_workspace_lock_not_page_lifetime(desktop, tmp_path):
    client, app, store, account, _ = desktop
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "guest.js").write_text("export default 1")
    (tmp_path / "guest.html").write_text('<script src="/assets/guest.js"></script>')
    service = app.state.remote = RemoteService(tmp_path, tmp_path, (5173, 8000))
    app.state.local_access.on_lock = service.revoke
    regular = await client.post("/api/auth/register", json=account)
    a = await client.post(LOCAL + "open", json={})
    b = await client.post(LOCAL + "open", json={})

    async def activity(user):
        response = await client.get(LOCAL + "current", headers=authorization(user))
        assert response.status_code == 204
        return response.headers["X-AgentDemo-Remote"]

    async def command(action, user=a, **data):
        return await client.post(LOCAL + "remote/" + action, json=data, headers=authorization(user))

    async def start(user):
        with listeners(0) as sockets:
            port = sockets[0].getsockname()[1]
        result = await command("start", user, mode="custom", origin="https://visit.example.test",
                               port=port, confirmed=True)
        assert result.status_code == 200 and result.json()["code"]
        async with asyncio.timeout(4):
            while service.state == "starting":
                await asyncio.sleep(0.02)
        assert await activity(user) == "active"
        return service.visit

    try:
        assert await activity(a) == "off"
        assert (await command("status", regular)).status_code == 403
        assert (await command("cancel-install", regular, install_id="a" * 32)).status_code == 403
        store.same_user = False
        assert (await command("status")).status_code in {401, 403}
        assert (await command("cancel-install", install_id="a" * 32)).status_code in {401, 403}
        store.same_user = True
        assert (await command("start", mode="quick", confirmed=1)).status_code == 422
        assert (await command("install", confirmed=False)).status_code == 422
        assert (await command("cancel-install")).status_code == 422
        assert (await command("cancel-install", install_id="A" * 32)).status_code == 422
        assert (await command("status", cookie="ignored")).status_code == 422
        assert (await command("status", refresh=1)).status_code == 422
        assert (await command("status", refresh=True)).json()["state"] == "off"
        for ssh_mode in ("localhost_run", "tunnl_gg"):
            response = await command("start", mode=ssh_mode, confirmed=True, port=17837)
            assert response.status_code == 422
            assert (await command("start", mode=ssh_mode, confirmed=False)).status_code == 422
        assert (await command("status?origin=unused")).status_code == 400
        visit = await start(a)
        stale = await command("cancel-install", b, install_id="a" * 32)
        assert stale.status_code == 200 and stale.json()["share_id"] == visit.share_id
        assert stale.json().get("install_id") is None and visit.active
        assert "code" not in (await command("status", b)).json()
        # Every local tab posts /logout on pagehide, including a simple refresh.
        assert (await client.post("/api/auth/logout", headers=authorization(a))).status_code == 204
        assert visit.active and await activity(b) == "active"
        changed = await client.post(LOCAL + "password", headers=authorization(b),
                                    json={"new_password": SECRET})
        assert changed.status_code == 200 and not visit.active
        async with asyncio.timeout(5):
            while service.visit:
                await asyncio.sleep(0.02)
        assert await activity(changed) == "off"
        visit = await start(changed)
        assert (await client.post("/api/auth/logout-all", headers=authorization(regular))).status_code == 204
        assert visit.active
        assert (await client.post("/api/auth/logout-all", headers=authorization(changed))).status_code == 204
        assert not visit.active
        assert (await client.get(LOCAL + "current", headers=authorization(changed))).status_code == 401
    finally:
        await service.shutdown()


async def test_revoke_all_during_start_cannot_leave_an_unattended_visitor_port(
    desktop, tmp_path, monkeypatch,
):
    client, app, _, _, _ = desktop
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "guest.js").write_text("export default 1")
    (tmp_path / "guest.html").write_text('<script src="/assets/guest.js"></script>')
    service = app.state.remote = RemoteService(tmp_path, tmp_path, (5173, 8000))
    app.state.local_access.on_lock = service.revoke
    host = await client.post(LOCAL + "open", json={})
    other = await client.post(LOCAL + "open", json={})
    started, release, queued = asyncio.Event(), asyncio.Event(), asyncio.Event()

    class ObservedLock(asyncio.Lock):
        async def acquire(self):
            if self.locked():
                queued.set()
            return await super().acquire()

    app.state.local_access.mutex = ObservedLock()

    async def verify(*args):
        started.set()
        await release.wait()
        return "missing"

    monkeypatch.setattr("app.remote.service.connector_status", verify)
    with listeners(0) as sockets:
        port = sockets[0].getsockname()[1]
    job = asyncio.create_task(client.post(LOCAL + "remote/start", headers=authorization(host), json={
        "mode": "custom", "confirmed": True, "port": port, "origin": "https://visit.example.test",
    }))
    try:
        await asyncio.wait_for(started.wait(), 4)
        revoked = asyncio.create_task(client.post("/api/auth/logout-all", headers=authorization(other)))
        # Stop the connector until the real logout request is queued for the local mutex.
        await asyncio.wait_for(queued.wait(), 4)
        release.set()
        assert (await revoked).status_code == 204
        assert (await job).status_code == 200
        assert not service.visit or not service.visit.active
        assert not app.state.local_access.accepts(host.json()["token"])
    finally:
        release.set()
        await asyncio.gather(job, return_exceptions=True)
        await service.shutdown()
