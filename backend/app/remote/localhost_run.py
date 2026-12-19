"""An explicitly requested, anonymous localhost.run forward to one visitor gateway."""

import re

from .openssh import Registration, SSHForward, json_event, openssh_status as openssh_status

_HOST_KEY = (
    b"localhost.run ssh-ed25519 "
    b"AAAAC3NzaC1lZDI1NTE5AAAAILVqOuSMnyeGDVO1lG6EaG5In/dXABCchhmHKkuRU2s9\n"
)


def valid_origin(url: str) -> bool:
    return isinstance(url, str) and bool(
        re.fullmatch(r"https://[a-f0-9]{10,40}\.app\.lhr\.life", url)
    )


class _Registration(Registration):
    def _accept(self, row: bytes) -> None:
        if not row.lstrip().startswith(b"{"):
            return
        event = json_event(row)
        if event.get("type") != "run.localhost.tunnel.registered":
            return
        origin = "https://" + event["data"]["address"]
        if not valid_origin(origin) or self.origin not in (None, origin):
            raise ValueError
        self.origin = origin


class LocalhostRunTunnel(SSHForward):
    _host_key = _HOST_KEY
    _destination = ("nokey@localhost.run", "--", "--output", "json", "--inject-http-proxy-headers")
    _registration_type = _Registration
    _start_seconds = 35
    _connect_seconds = 14
