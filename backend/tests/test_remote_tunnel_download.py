"""Only synthetic release assets are used. No network or user configuration."""

import asyncio
import io
import ssl
import threading
from hashlib import sha256
from pathlib import Path

import pytest

from app.remote import cloudflared
from app.remote.tunnel import TunnelError, connector_status, install_connector

ASSET = b"test release"
ASSET_URL = "https://release-assets.githubusercontent.com/release/download?token=private"


@pytest.fixture
def target(tmp_path, monkeypatch):
    monkeypatch.setattr(cloudflared, "_supported", lambda: True)
    monkeypatch.setattr(cloudflared, "CONNECTOR_SHA256", sha256(ASSET).hexdigest())
    monkeypatch.setattr(cloudflared, "_MAX_BYTES", len(ASSET))
    return tmp_path / ".local" / "desktop" / "connectors" / "cloudflared.exe"


class Response(io.BytesIO):
    def __init__(self, status=200, body=ASSET, **headers):
        super().__init__(body)
        self.status = status
        self.headers = headers

    def getheader(self, name, default=None):
        return self.headers.get(name, default)


@pytest.fixture
def release(monkeypatch):
    calls = []
    responses = [Response(302, Location=ASSET_URL), Response()]

    class MockConnection:
        def __init__(self, host, *, timeout, context):
            self.host = host
            assert 0 < timeout <= 30
            assert context.check_hostname

        def set_debuglevel(self, level):
            assert level == 0

        def request(self, method, url, headers):
            assert method == "GET"
            assert headers["Accept"] == "application/octet-stream"
            assert not {"Authorization", "Cookie", "Proxy-Authorization"} & headers.keys()
            self.range = headers.get("Range")
            calls.append(f"https://{self.host}{url}")

        def getresponse(self):
            response = responses.pop(0)
            if isinstance(response, BaseException):
                raise response
            response.request_range = self.range
            return response

        def close(self):
            pass

    monkeypatch.setattr(cloudflared.http.client, "HTTPSConnection", MockConnection)
    return calls, responses


async def test_download_pinned_connector_only_once(tmp_path, target, release, caplog):
    calls, _ = release
    assert await connector_status(tmp_path) == "missing"
    assert not target.parent.exists()
    await install_connector(tmp_path)
    assert target.read_bytes() == ASSET
    assert await connector_status(tmp_path) == "ready"
    await install_connector(tmp_path)
    assert calls == [cloudflared.CONNECTOR_ASSET_URL, ASSET_URL]
    assert list(target.parent.iterdir()) == [target]
    assert "private" not in caplog.text


@pytest.mark.parametrize("value", [b"", b"unknown", b"tampered executable", b"x" * len(ASSET)])
async def test_never_replace_existing_binary(tmp_path, target, value, release):
    target.parent.mkdir(parents=True)
    target.write_bytes(value)
    assert await connector_status(tmp_path) == "unverified"
    with pytest.raises(TunnelError, match="^unverified$"):
        await install_connector(tmp_path)
    assert target.read_bytes() == value
    assert not release[0]


async def test_concurrent_file_arrival_is_preserved(tmp_path, target, release):
    class FastWriter(Response):
        def read1(self, n):
            target.write_bytes(b"do not replace")
            return super().read1(n)

    release[1][:] = [FastWriter()]
    with pytest.raises(TunnelError, match="^unverified$"):
        await install_connector(tmp_path)
    assert target.read_bytes() == b"do not replace"
    assert list(target.parent.iterdir()) == [target]


@pytest.mark.parametrize(
    "response,code",
    [
        (Response(403), "rate_limit"),
        (Response(429), "rate_limit"),
        (Response(404), "release"),
        (Response(206), "release"),
        (Response(**{"Content-Length": "0"}), "release"),
        (Response(**{"Content-Encoding": "gzip"}), "release"),
        (Response(503), "network"),
        (Response(302, Location="http://release-assets.githubusercontent.com/"), "release"),
        (
            Response(302, Location="https://release-assets.githubusercontent.com@evil.test/"),
            "release",
        ),
        (Response(302, Location="https://localhost/"), "release"),
        (Response(302, Location="https://release-assets.githubusercontent.com:9876/"), "release"),
        (Response(302, Location=ASSET_URL), "release"),
        (Response(**{"Content-Length": "999999999999"}), "release"),
        (Response(**{"Content-Length": "unknown"}), "release"),
        (Response(body=b"invalid"), "checksum"),
        (Response(body=b"x" * len(ASSET)), "checksum"),
        (TimeoutError("private"), "network"),
        (ssl.SSLCertVerificationError("private"), "network"),
    ],
)
async def test_download_failures_are_sanitized(tmp_path, target, release, response, code, caplog):
    calls, responses = release
    responses[1] = response
    with pytest.raises(TunnelError) as caught:
        await install_connector(tmp_path)
    assert caught.value.code == str(caught.value) == code
    assert len(calls) == 2
    assert not list(target.parent.iterdir())
    assert "private" not in caplog.text


async def test_limit_actual_bytes_without_content_length(tmp_path, target, release, monkeypatch):
    monkeypatch.setattr(cloudflared, "_MAX_BYTES", len(ASSET) - 1)
    with pytest.raises(TunnelError, match="^release$"):
        await install_connector(tmp_path)
    assert not list(target.parent.iterdir())


async def test_storage_failure_is_not_a_network_error(tmp_path, target, release, monkeypatch):
    def denied(*args, **kwargs):
        raise PermissionError("private path")

    monkeypatch.setattr(Path, "mkdir", denied)
    with pytest.raises(TunnelError, match="^storage$"):
        await install_connector(tmp_path)
    assert not release[0]


async def test_unsupported_platform_does_not_touch_disk_or_network(
    tmp_path, target, release, monkeypatch
):
    monkeypatch.setattr(cloudflared, "_supported", lambda: False)
    assert await connector_status(tmp_path) == "unsupported"
    with pytest.raises(TunnelError, match="^unsupported$"):
        await install_connector(tmp_path)
    assert not target.parent.exists()
    assert not release[0]


async def test_no_linked_program_directory(tmp_path, target, release):
    existing = tmp_path / "external"
    existing.mkdir()
    (existing / target.name).write_bytes(ASSET)
    target.parent.parent.mkdir(parents=True)
    try:
        target.parent.symlink_to(existing, target_is_directory=True)
    except OSError:
        pytest.skip("creating links requires privileges on some Windows hosts")
    assert await connector_status(tmp_path) == "unverified"
    with pytest.raises(TunnelError, match="^unverified$"):
        await install_connector(tmp_path)
    assert not release[0]


@pytest.mark.parametrize(
    "location",
    [
        "http://release-assets.githubusercontent.com/",
        "https://release-assets.githubusercontent.com@evil.test/",
        "https://127.0.0.1/",
        "https://objects.githubusercontent.com:8123/",
        "https://release-assets.githubusercontent.com.evil.test/asset",
        "//release-assets.githubusercontent.com/asset",
        "/release",
    ],
)
async def test_never_request_untrusted_redirect(tmp_path, target, release, location):
    calls, responses = release
    responses[0] = Response(302, Location=location)
    with pytest.raises(TunnelError, match="^release$"):
        await install_connector(tmp_path)
    assert calls == [cloudflared.CONNECTOR_ASSET_URL]
    assert not list(target.parent.iterdir())


@pytest.mark.parametrize("timeout", [False, True])
async def test_abandoned_download_cannot_install_in_background(
    tmp_path, target, release, monkeypatch, timeout
):
    reading, resume = threading.Event(), threading.Event()
    observations = []

    class SlowResponse(Response):
        def read1(self, n):
            reading.set()
            resume.wait(timeout=3)
            return super().read1(n)

    if timeout:
        monkeypatch.setattr(cloudflared, "_DOWNLOAD_SECONDS", 0.25)
    release[1][:] = [SlowResponse()]
    task = asyncio.create_task(
        install_connector(tmp_path, progress=lambda *p: observations.append(p))
    )
    try:
        assert await asyncio.to_thread(reading.wait, 2)
        if timeout:
            with pytest.raises(TunnelError, match="^network$"):
                await task
        else:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
    finally:
        resume.set()
    async with asyncio.timeout(2):
        while list(target.parent.glob("*.part")):
            await asyncio.sleep(0.01)
    assert not target.exists() and not observations


async def test_progress_is_byte_count_on_callers_loop(tmp_path, target, release):
    readings = []
    caller = asyncio.get_running_loop()

    class ChunkedResponse(Response):
        def read1(self, n):
            return super().read1(min(3, n))

    def progress(received, total):
        readings.append((received, total, asyncio.get_running_loop()))

    release[1][:] = [ChunkedResponse()]
    await install_connector(tmp_path, progress=progress)
    assert readings[0] == (3, len(ASSET), caller)
    assert readings[-1] == (len(ASSET), len(ASSET), caller)
    assert target.read_bytes() == ASSET


class Interrupted(Response):
    def read1(self, n):
        if self.tell():
            raise TimeoutError("private")
        return super().read1(3)


def partial(start, **kw):
    return Response(
        206,
        ASSET[start:],
        **{
            "Content-Range": f"bytes {start}-{len(ASSET) - 1}/{len(ASSET)}",
            "Content-Length": str(len(ASSET) - start),
            **kw,
        },
    )


async def test_resume_only_missing_bytes_and_verify_whole_file(tmp_path, target, release):
    rest = partial(3)
    requested = []
    release[1][:] = [Interrupted(), Response(302, Location=ASSET_URL), rest]
    await install_connector(tmp_path, progress=lambda n, total: requested.append(n))
    assert rest.request_range == "bytes=3-"
    assert requested == [3, len(ASSET)]
    assert target.read_bytes() == ASSET


@pytest.mark.parametrize(
    "continuation,code",
    [
        (partial(4), "release"),
        (partial(3, **{"Content-Range": "bytes 3-11/99"}), "release"),
        (Response(), "release"),
        (Response(206, b"tampered!", **{"Content-Range": "bytes 3-11/12"}), "checksum"),
    ],
)
async def test_reject_inconsistent_resume(tmp_path, target, release, continuation, code):
    release[1][:] = [Interrupted(), continuation]
    with pytest.raises(TunnelError, match=f"^{code}$"):
        await install_connector(tmp_path)
    assert not list(target.parent.iterdir())


async def test_retry_budget_does_not_launch_unbounded_requests(tmp_path, target, release):
    calls, responses = release
    responses[:] = [Interrupted(), TimeoutError(), TimeoutError()]
    with pytest.raises(TunnelError, match="^network$"):
        await install_connector(tmp_path)
    assert len(calls) == 3
    assert not list(target.parent.iterdir())
