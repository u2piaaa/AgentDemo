from hashlib import sha256
import hmac
import os
from types import SimpleNamespace

import httpx
import pytest

from app.desktop_protocol import identity, publish_instance, watch_parent
from app.local_server import create_local_app


async def test_only_current_local_installation_can_prove_both_listeners(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text('<script src="/assets/work.js"></script>')
    (dist / "assets").mkdir()
    (dist / "assets" / "work.js").touch()
    app = create_local_app(dist)
    endpoint = "/api/health/desktop"
    challenge = "ac" * 32
    keyfile = tmp_path / ".local/desktop/instance-5111-8222.key"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
        for port in [5111, 8222]:
            url = f"http://127.0.0.1:{port}" + endpoint
            assert (await client.get(url, params={"challenge": challenge})).status_code == 404
        with publish_instance(tmp_path, 5111, 8222) as key:
            assert keyfile.read_bytes() == key and len(key) == 32
            app.state.desktop_key = key
            for port in [5111, 8222]:
                url = f"http://127.0.0.1:{port}" + endpoint
                res = await client.get(url, params={"challenge": challenge})
                assert (
                    res.text
                    == hmac.digest(key, f"AgentDemo/1/{port}/{challenge}".encode(), sha256).hex()
                )
                assert res.headers["cache-control"] == "no-store" and key.hex() not in res.text
                assert (await client.get(url, params={"challenge": "bad"})).status_code == 422
                assert (await client.post(url)).status_code == 405
                assert (
                    await client.get(url, headers={"Host": "untrusted.invalid"})
                ).status_code == 400
            assert (
                await client.get("http://127.0.0.1:5111/.local/desktop/" + keyfile.name)
            ).status_code == 404
        assert not keyfile.exists()
        with publish_instance(tmp_path, 5111, 8222) as other:
            assert other != key
            keyfile.write_bytes(b"x" * 32)
        assert keyfile.read_bytes() == b"x" * 32


async def test_handshake_uses_bound_port_not_request_header():
    key = b"z" * 32
    challenge = "ff" * 32
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(desktop_key=key)),
        scope={"server": ("127.0.0.1", 5511)},
    )
    res = await identity(request, challenge)
    assert (
        res.body.decode()
        == hmac.digest(key, f"AgentDemo/1/5511/{challenge}".encode(), sha256).hex()
    )


@pytest.mark.parametrize("explicit", [False, True])
def test_pipe_closure_and_explicit_exit_both_signal_graceful_shutdown(explicit):
    reader, writer = os.pipe()
    server = SimpleNamespace(should_exit=False)
    try:
        watcher = watch_parent(server, reader)
        if explicit:
            os.write(writer, b"quit\n")
        else:
            os.close(writer)
            writer = None
        watcher.join(timeout=2)
        assert server.should_exit and not watcher.is_alive()
    finally:
        if writer is not None:
            os.close(writer)
        os.close(reader)
