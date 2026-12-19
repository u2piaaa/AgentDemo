"""Content negotiation for the static visitor build. No real proxy or network."""

import gzip
from unittest.mock import Mock

import httpx
import pytest

from app.remote import gateway

SCRIPT = "/assets/guest.js"
FILES = {
    SCRIPT: (b"export const fixture = '" + b"sample" * 3000 + b"';", "text/javascript"),
    "/assets/guest.css": (b".guest{color:blue}" * 200, "text/css"),
    "/mark.svg": (b"<svg>" + b"<path/>" * 200 + b"</svg>", "image/svg+xml"),
}


@pytest.fixture
def app(room, dist):
    (dist / "guest.html").write_text(
        '<link rel="icon" href="/mark.svg"><link href="/assets/guest.css">'
        '<script src="/assets/guest.js"></script>' + " " * 4000,
        encoding="utf-8",
    )
    for path, (data, _) in FILES.items():
        (dist / path[1:]).write_bytes(data)
    return gateway.VisitorGateway(room, dist)


def browser(app, host="127.0.0.1"):
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(host, 32109)),
        base_url=app.visit.origin,
        headers={"X-Forwarded-Proto": "https"},
    )
    del client.headers["accept-encoding"]
    return client


async def test_prepared_assets_are_complete_without_request_time_compression(app, monkeypatch):
    compress = Mock(side_effect=AssertionError("Unexpected request-time compression"))
    monkeypatch.setattr(gzip, "compress", compress)
    async with browser(app) as client:
        for path, (original, mime) in FILES.items():
            async with client.stream("GET", path, headers={"Accept-Encoding": "br, gzip"}) as r:
                assert r.status_code == 200
                assert r.headers["content-encoding"] == "gzip"
                assert r.headers["content-type"].split(";")[0] == mime
                assert r.headers["vary"] == "Accept-Encoding"
                assert r.headers["cache-control"] == "no-store, no-transform"
                assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
                assert "set-cookie" not in r.headers
                raw = b"".join([part async for part in r.aiter_raw()])
                assert len(raw) == int(r.headers["content-length"]) < len(original)
                assert gzip.decompress(raw) == original
            plain = await client.get(path)
            assert plain.content == original and "content-encoding" not in plain.headers
            assert plain.headers["vary"] == "Accept-Encoding"
    compress.assert_not_called()


@pytest.mark.parametrize(
    ("encodings", "expected"),
    [
        ([], "identity"),
        ([""], "identity"),
        (["br, deflate"], "identity"),
        (["gzip, deflate, br, zstd"], "gzip"),
        (["GZip ; Q=0.5"], "gzip"),
        (["x-gzip"], "gzip"),
        (["*;q=0.5"], "gzip"),
        (["gzip;q=0.000", "*;q=1"], "identity"),
        (["*;q=0", "gzip;q=0.1"], "gzip"),
        (["gzip;q=0.5, identity;q=0.8"], "identity"),
        (["identity;q=0.1, gzip;q=0.2"], "gzip"),
        (["gzip, gzip;q=0"], "identity"),
        (["gzip;q=0", "x-gzip"], "identity"),
        (["gzip;q=1.001"], "identity"),
        (["gzip;q=0.0001, *"], "identity"),
        (["gzip;q=nan"], "identity"),
        (["gzip;q=0;q=1, *"], "identity"),
        (["gzipX"], "identity"),
        (["*;q=0, identity"], "identity"),
        (["*;q=0"], None),
        (["identity;q=0, gzip;q=0, br"], None),
    ],
)
async def test_encoding_negotiation(app, encodings, expected):
    async with browser(app) as client:
        r = await client.get(SCRIPT, headers=[("Accept-Encoding", item) for item in encodings])
    assert (
        r.headers["vary"] == "Accept-Encoding"
        and r.headers["cache-control"] == "no-store, no-transform"
    )
    if expected is None:
        assert r.status_code == 406 and not r.content and "content-encoding" not in r.headers
    else:
        assert r.status_code == 200 and r.content == FILES[SCRIPT][0]
        assert r.headers.get("content-encoding", "identity") == expected


async def test_small_asset_only_expands_when_client_forbids_identity(room, dist):
    async with browser(gateway.VisitorGateway(room, dist)) as client:
        plain = await client.get(SCRIPT, headers={"accept-encoding": "gzip"})
        forced = await client.get(SCRIPT, headers={"accept-encoding": "gzip, identity;q=0"})
    assert plain.content == forced.content == b"export default 1"
    assert "content-encoding" not in plain.headers and forced.headers["content-encoding"] == "gzip"


async def test_html_cookies_and_visitor_content_are_never_compressed(app, room):
    async with browser(app) as client:
        client.headers.update(
            {"Accept-Encoding": "gzip", "Origin": room.origin, "X-AgentDemo-Visitor": "1"}
        )
        page = await client.get("/")
        joined = await client.post("/visit/join", json={"code": room.invite()})
        assert (
            gateway.COOKIE in client.cookies and "httponly" in joined.headers["set-cookie"].lower()
        )
        client.headers["X-AgentDemo-Viewer"] = joined.json()["viewer"]
        text = "guest note " * 900
        result = await client.post("/visit/text", json={"text": text})
        assert result.json()["text"] == text.strip()
        for response in (page, joined, result):
            assert (
                response.status_code == 200
                and response.headers["cache-control"] == "no-store, no-transform"
            )
            assert "content-encoding" not in response.headers and "vary" not in response.headers


async def test_compressed_assets_preserve_listener_and_path_checks(app, room):
    accepts = {"Accept-Encoding": "gzip"}
    async with browser(app, "192.0.2.10") as other, browser(app) as client:
        assert (await other.get(SCRIPT, headers=accepts)).status_code == 403
        client.headers.update(accepts)
        for headers in ({"host": "wrong.test"}, {"x-forwarded-proto": "http"}):
            assert (await client.get(SCRIPT, headers=headers)).status_code == 403
        for path in ("/assets/host.js", SCRIPT + ".gz", SCRIPT + "?q=1", "/assets/%67uest.js"):
            assert (await client.get(path)).status_code == 404
        room.close()
        expired = await client.get(SCRIPT)
        assert expired.status_code == 410 and "content-encoding" not in expired.headers
