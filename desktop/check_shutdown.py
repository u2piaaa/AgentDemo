"""Check that the bundled Windows loop closes sockets after a browser reset."""
import asyncio
import socket
import sys


class ResetSocket(socket.socket):
    """Inject the precise shutdown error while using a real, local socket handle."""

    resets = 0

    def shutdown(self, how):
        self.resets += 1
        raise ConnectionResetError(10054, "Synthetic browser reset during shutdown")


async def check():
    loop = asyncio.get_running_loop()
    errors = []

    class Peer(asyncio.Protocol):
        def __init__(self):
            self.closed = asyncio.Event()

        def connection_lost(self, exc):
            self.closed.set()

    previous = loop.get_exception_handler()
    loop.set_exception_handler(lambda _, ctx: errors.append(ctx.get("exception") or ctx["message"]))
    try:
        for _ in range(16):
            a, b = socket.socketpair()
            with b, ResetSocket(fileno=a.detach()) as injected:
                injected.setblocking(False)
                transport, peer = await loop.connect_accepted_socket(Peer, injected)
                transport.close()
                await asyncio.wait_for(peer.closed.wait(), timeout=2)
                if errors:
                    raise RuntimeError(f"Unexpected error on shutdown: {errors[0]}")
                if injected.resets != 1 or injected.fileno() != -1:
                    raise RuntimeError("The loop did not release the socket after the test reset")
    finally:
        loop.set_exception_handler(previous)
    print("PASS closed all 16 sockets after simulated Windows browser resets")


if __name__ == "__main__":
    if sys.platform != "win32":
        raise SystemExit("This check needs the bundled Windows interpreter.")
    asyncio.run(check())
