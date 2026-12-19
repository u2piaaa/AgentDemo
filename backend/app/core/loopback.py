"""Reserve loopback-only sockets without disturbing existing listeners."""

from contextlib import ExitStack, contextmanager
import socket

# https://fetch.spec.whatwg.org/#port-blocking · browser destinations only.
# A relay's private upstream is not a browser destination.
BROWSER_BLOCKED_PORTS = frozenset({
    0, 1, 7, 9, 11, 13, 15, 17, 19, 20, 21, 22, 23, 25, 37, 42, 43, 53, 69, 77, 79, 87, 95, 101,
    102, 103, 104, 109, 110, 111, 113, 115, 117, 119, 123, 135, 137, 139, 143, 161, 179, 389,
    427, 465, 512, 513, 514, 515, 526, 530, 531, 532, 540, 548, 554, 556, 563, 587, 601, 636,
    989, 990, 993, 995, 1719, 1720, 1723, 2049, 3659, 4045, 4190, 5060, 5061, 6000, 6566, 6665,
    6666, 6667, 6668, 6669, 6679, 6697, 10080,
})  # fmt: skip


@contextmanager
def listeners(*ports: int):
    """Reserve both ports before the task scheduler starts. Never stop an existing process."""
    with ExitStack() as stack:
        sockets = []
        for port in dict.fromkeys(ports):
            if not 0 <= port <= 65535:
                raise ValueError("端口超出有效范围")
            sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
                sock.listen()
                sock.setblocking(False)
            except OSError as exc:
                raise OSError(f"无法监听本机端口 {port}。请检查已运行的服务。") from exc
            sockets.append(sock)
        yield sockets


@contextmanager
def browser_listener():
    """Keep the selected socket open from allocation through the browser run."""
    for _ in range(16):
        with listeners(0) as sockets:
            if sockets[0].getsockname()[1] in BROWSER_BLOCKED_PORTS:
                continue
            yield sockets
            return
    raise OSError("未能为浏览器分配可用的本机端口。")
