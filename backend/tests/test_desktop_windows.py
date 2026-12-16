import socket
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop only")


def test_account_binding_is_protected_and_survives_a_restart(tmp_path):
    import pywintypes

    from app.desktop_windows import WindowsAccount

    profile = WindowsAccount(tmp_path)
    assert profile.read() is None
    data = b"private binding fixture"
    profile.write(data)
    assert data not in profile.path.read_bytes()
    assert WindowsAccount(tmp_path).read() == data
    profile.write(data + b"-2")
    assert profile.read() == data + b"-2"
    assert list(tmp_path.iterdir()) == [profile.path]
    profile.path.write_bytes(profile.path.read_bytes()[:-3])
    with pytest.raises((ValueError, pywintypes.error)):
        profile.read()


def test_only_a_matching_established_local_connection_is_accepted(tmp_path):
    from app.desktop_windows import WindowsAccount

    owner = WindowsAccount(tmp_path)
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
        with socket.create_connection(server.getsockname()) as client:
            connection, address = server.accept()
            with connection:
                assert address == client.getsockname()
                assert owner.owns_connection(address[1], port)
                assert not owner.owns_connection(address[1], 0)
                owner.owner = (-1, owner.owner[1])
                assert not owner.owns_connection(address[1], port)
