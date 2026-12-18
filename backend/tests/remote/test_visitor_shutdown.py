"""Late loopback reads can arrive while an idle visitor socket is closing on Windows."""

import asyncio

import pytest

from app.remote.gateway import VisitorGateway
from app.remote.service import VisitorServer

GET = b"GET / HTTP/1.1\r\nHost: visit.example.test\r\nX-Forwarded-Proto: https\r\n\r\n"


class MemoryTransport(asyncio.Transport):
    def __init__(self):
        super().__init__(extra={"peername": ("127.0.0.1", 12345)})
        self.closing = False
        self.data = bytearray()

    def close(self):
        self.closing = True

    def is_closing(self):
        return self.closing

    def write(self, data):
        assert not self.closing, "A response was attempted after close"
        self.data.extend(data)


@pytest.fixture
async def connection(room, dist):
    server = VisitorServer.for_gateway(VisitorGateway(room, dist))
    server.config.load()
    protocol = server.config.http_protocol_class(server.config, server.server_state, {})
    transport = MemoryTransport()
    protocol.connection_made(transport)
    try:
        yield protocol, transport
    finally:
        protocol.connection_lost(None)
        await asyncio.gather(*protocol.tasks)
        assert not server.server_state.connections


async def request(protocol, transport):
    transport.data.clear()
    protocol.data_received(GET)
    await asyncio.gather(*protocol.tasks)
    return bytes(transport.data)


@pytest.mark.parametrize("close", ["shutdown", "timeout_keep_alive_handler"])
async def test_no_more_requests_after_transport_starts_closing(connection, close):
    protocol, transport = connection
    reply = await request(protocol, transport)
    assert reply.startswith(b"HTTP/1.1 200") and b"guest.js" in reply
    getattr(protocol, close)()
    assert transport.is_closing()

    # An already completed read may be delivered between close() and connection_lost().
    protocol.data_received(GET)
    assert not protocol.tasks
    assert bytes(transport.data) == reply


async def test_open_transport_still_notifies_visitors_about_revocation(connection, room):
    protocol, transport = connection
    assert (await request(protocol, transport)).startswith(b"HTTP/1.1 200")
    room.close()
    reply = await request(protocol, transport)
    assert reply.startswith(b"HTTP/1.1 410") and b"guest.js" not in reply


async def test_late_request_after_normal_connection_close(connection):
    protocol, transport = connection
    protocol.data_received(GET[:-2] + b"Connection: close\r\n\r\n")
    await asyncio.gather(*protocol.tasks)
    assert transport.is_closing() and transport.data.startswith(b"HTTP/1.1 200")
    reply = bytes(transport.data)
    protocol.data_received(GET)
    assert not protocol.tasks and bytes(transport.data) == reply


async def test_bad_input_after_an_early_reply_does_not_produce_a_second_response(connection):
    protocol, transport = connection
    # This route can reply without waiting for the request body.
    protocol.data_received(GET[:-2] + b"Transfer-Encoding: chunked\r\n\r\n")
    await asyncio.gather(*protocol.tasks)
    assert transport.data.startswith(b"HTTP/1.1 200") and not transport.is_closing()
    reply = bytes(transport.data)
    protocol.data_received(b"invalid length\r\n")
    assert transport.is_closing() and bytes(transport.data) == reply


async def test_invalid_request_on_an_open_transport_still_returns_one_400(connection):
    protocol, transport = connection
    protocol.data_received(b"invalid request\r\n\r\n")
    assert transport.is_closing() and transport.data.startswith(b"HTTP/1.1 400")
    reply = bytes(transport.data)
    protocol.data_received(GET)
    assert bytes(transport.data) == reply


async def test_parse_failure_before_dispatch_disconnects_pending_turn(connection, caplog):
    protocol, transport = connection
    # The queued ASGI task has not yet started when the HTTP parser rejects the body.
    protocol.data_received(GET[:-2] + b"Transfer-Encoding: chunked\r\n\r\ninvalid length\r\n")
    await asyncio.gather(*protocol.tasks)
    assert transport.is_closing() and transport.data.startswith(b"HTTP/1.1 400")
    assert transport.data.count(b"HTTP/1.1") == 1
    assert not [r for r in caplog.records if r.levelname in {"ERROR", "CRITICAL"}]
