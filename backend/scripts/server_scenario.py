"""The same acceptance checks run against Compose and the native server command."""

from collections.abc import Callable
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import secrets
import subprocess
from urllib.parse import urlsplit

WEB = Path(__file__).resolve().parents[2] / "frontend"


def exercise(
    origin: str,
    admin: Callable[[str, str, str], bool],
    restart: Callable[[], None],
) -> None:
    """Use only the fresh listener and database created by the test harness."""
    if not __debug__:
        raise RuntimeError("Run checks with assertions enabled.")
    url = urlsplit(origin)
    port = url.port
    if (
        not port
        or port < 1024
        or port in {5173, 8000, 5432}
        or origin != f"http://127.0.0.1:{port}"
    ):
        raise RuntimeError("Disposable loopback origin required.")

    def request(path, *, send=None, expect=200, token=None, headers=None, raw=False):
        client = HTTPConnection("127.0.0.1", port, timeout=20)
        try:
            fields = {"Origin": origin, **(headers or {})}
            if token:
                fields["Authorization"] = "Bearer " + token
            body = None
            if send is not None:
                body = json.dumps(send).encode()
                fields["Content-Type"] = "application/json"
            client.request("GET" if body is None else "POST", path, body, fields)
            response = client.getresponse()
            content = response.read()
            if response.status != expect:
                raise AssertionError(f"{path} returned {response.status}, expected {expect}")
            if raw:
                return response, content
            return json.loads(content) if content else None
        finally:
            client.close()

    def sign_in(who, status=200):
        response, data = request("/api/auth/login", send=who, expect=status, raw=True)
        assert response.getheader("Cache-Control") == "no-store"
        assert who["password"].encode() not in data
        if status == 200:
            auth = json.loads(data)
            assert auth["user"]["username"] == who["username"]
            assert not auth["token"].startswith("local.")
            return auth

    def account():
        return {"username": "qa_" + secrets.token_hex(6), "password": secrets.token_urlsafe(28)}

    def add(identity):
        return admin("create-user", identity["username"], identity["password"])

    def verify_profile():
        assert request("/api/health/ready") == {"status": "ready", "database": "ok", "schema": "ok"}
        assert request("/api/auth/status") == {
            "required": False,
            "server": True,
            "registration": False,
        }

    verify_profile()
    home, html = request("/", raw=True)
    assert b"/assets/" in html
    assert "frame-ancestors 'none'" in home.getheader("Content-Security-Policy", "")
    for path in (
        "/.env",
        "/guest.html",
        "/openapi.json",
        "/docs",
        "/api/auth/local/current",
        "/api/health/desktop",
        "/api/remote/status",
        "/api/does-not-exist",
    ):
        request(path, expect=404, raw=True)
    request("/api/auth/status", expect=400, headers={"Host": "another.invalid"})
    request("/api/auth/status", expect=403, headers={"Origin": "https://outside.invalid"})
    request("/api/auth/status", expect=403, headers={"Sec-Fetch-Site": "cross-site"})
    assert request("/api/auth/status", headers={"X-Forwarded-Host": "bad.invalid"})["server"]
    docs = "/api/knowledge/documents"
    request(docs, expect=401)
    first, second, visitor = account(), account(), account()
    request("/api/auth/register", send=first, expect=404, raw=True)
    sign_in(first, 401)
    sign_in({**first, "password": "xyz"}, 422)
    assert not add({**first, "password": "too short"})
    assert add(first) and add(second)
    assert not add({**first, "username": first["username"].upper()})
    a, b = sign_in(first), sign_in(second)
    assert a["user"]["id"] != b["user"]["id"]
    for endpoint in ("/api/tools", "/api/mcp/servers"):
        assert request(endpoint, token=a["token"]) == []
    request("/api/tools/read_file/run", send={"confirmed": True}, token=a["token"], expect=404)
    conversations = "/api/conversations"
    mine = request(conversations, token=a["token"], send={"title": "Scoped record"})["id"]
    other = request(conversations, token=b["token"], send={})["id"]
    records = f"{docs}?conversation_id={mine}"
    empty = f"{docs}?conversation_id={other}"
    doc = request(
        docs,
        token=a["token"],
        send={
            "conversation_id": mine,
            "title": "Server check " + secrets.token_hex(6),
            "content": "Harbour archive. Shelf violet. Note 219.",
            "user_id": b["user"]["id"],
        },
    )
    request(records, token=b["token"], expect=404)
    assert request(empty, token=b["token"]) == []
    request(f"{docs}/{doc['id']}/reindex", send={}, token=b["token"], expect=404)
    assert [d["id"] for d in request(records, token=a["token"])] == [doc["id"]]
    print(
        "Registration closed, local routes absent, host restrictions and two-account isolation passed."
    )

    restart()
    verify_profile()
    assert request(records, token=a["token"])[0]["title"] == doc["title"]
    request(records, token=b["token"], expect=404)
    assert request(empty, token=b["token"]) == []
    rotated = {**first, "password": secrets.token_urlsafe(30)}
    assert admin("reset-password", first["username"], rotated["password"])
    request("/api/auth/me", token=a["token"], expect=401)
    sign_in(first, 401)
    fresh = sign_in(rotated)
    assert request(records, token=fresh["token"])[0]["id"] == doc["id"]
    for session in (fresh, b):
        request("/api/auth/logout", token=session["token"], send={}, expect=204)
        request("/api/auth/me", token=session["token"], expect=401)
    print("Account data survived restart. Password reset and logout revoked earlier sessions.")

    assert add(visitor)
    browser(origin, visitor)


def browser(origin: str, visitor: dict[str, str], *, pin: str = ""):
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper()
        in {
            "PATH",
            "SYSTEMROOT",
            "WINDIR",
            "COMSPEC",
            "USERPROFILE",
            "HOME",
            "LANG",
            "APPDATA",
            "LOCALAPPDATA",
            "PROGRAMFILES",
            "PROGRAMFILES(X86)",
            "TEMP",
            "TMP",
            "TMPDIR",
            "CHROME_PATH",
            "AGENTDEMO_QA_REPORT_DIR",
        }
    }
    if pin:
        env["SERVER_TEST_TLS_PIN"] = pin
    subprocess.run(
        ["node", "qa/server.mjs", origin],
        cwd=WEB,
        env=env,
        check=True,
        timeout=150,
        input=(json.dumps(visitor) + "\n").encode("utf-8"),
    )
