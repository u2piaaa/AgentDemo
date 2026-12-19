"""An anonymous, non-persistent tunnl.gg connection to one visitor gateway."""

import re

from .openssh import Registration, SSHForward, json_event

# Published at https://tunnl.gg/docs under "Verify the host key".
_HOST_KEY = (
    b"proxy.tunnl.gg ssh-ed25519 "
    b"AAAAC3NzaC1lZDI1NTE5AAAAIN3HFkIcqgWI6Sa1E31KiUbcfcrX/5MZl4LnaQnUYL8K\n"
)
_ORIGIN = re.compile(r"https://[a-z][a-z0-9]+-[a-z][a-z0-9]+-[0-9a-f]{8}\.tunnl\.gg")


def valid_origin(url: str) -> bool:
    return (
        isinstance(url, str)
        and len(url) <= len("https://.tunnl.gg") + 63
        and _ORIGIN.fullmatch(url) is not None
    )


class _Registration(Registration):
    def _accept(self, row: bytes) -> None:
        event = json_event(row)
        if self.origin is not None:
            # Never retain traffic, or follow a second registration on the same session.
            if event.get("event") not in ("request", "notice"):
                raise ValueError
            return
        origin = event.get("url")
        if (
            event.get("event") != "tunnel"
            or event.get("stable") is not False
            or not valid_origin(origin)
            or origin != "https://" + event["subdomain"] + ".tunnl.gg"
        ):
            raise ValueError
        self.origin = origin


class TunnlGG(SSHForward):
    _host_key = _HOST_KEY
    _destination = ("guest@proxy.tunnl.gg", "output=json")
    _registration_type = _Registration
    _start_seconds = 45
    _connect_seconds = 27
    _no_stdin = True
