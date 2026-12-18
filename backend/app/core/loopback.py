"""Reserve loopback-only sockets without disturbing existing listeners."""

from contextlib import ExitStack, contextmanager
import socket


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
