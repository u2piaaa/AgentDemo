"""Shared constraints for operator-supplied service destinations and credentials."""

import re
from typing import Literal
from urllib.parse import urlsplit

AuthMode = Literal["auto", "bearer", "x-api-key", "api-key"]
EndpointMode = Literal["base", "full"]


def loopback(url: str) -> bool:
    try:
        return urlsplit(url).hostname in {"127.0.0.1", "::1", "localhost"}
    except ValueError:
        return False


def valid_endpoint(url: str) -> bool:
    if not url or len(url) > 2048 or re.search(r"[\s\\?#\x00-\x1f\x7f]", url):
        return False
    try:
        parsed = urlsplit(url)
        return bool(
            parsed.hostname
            and parsed.port != 0
            and parsed.username is None
            and "%" not in parsed.netloc
            and not parsed.netloc.endswith(":")
            and not any(part in {".", ".."} for part in parsed.path.split("/"))
            and (parsed.scheme == "https" or (loopback(url) and parsed.scheme == "http"))
        )
    except ValueError:
        return False


def valid_key(key: str) -> bool:
    return bool(re.fullmatch(r"[!-~]{1,4096}", key))


def credential_headers(key: str, auth: AuthMode, *, default: str = "bearer") -> dict[str, str]:
    if not key:
        return {}
    if not valid_key(key):
        raise ValueError("Check the configured service key")
    mode = default if auth == "auto" else auth
    if mode == "bearer":
        return {"Authorization": f"Bearer {key}"}
    if mode not in {"x-api-key", "api-key", "X-Subscription-Token", "Ocp-Apim-Subscription-Key"}:
        raise ValueError("Unsupported authentication method")
    return {mode: key}


def request_url(address: str, mode: EndpointMode, suffix: str) -> str:
    if mode == "full":
        return address
    return f"{address.rstrip('/')}/{suffix.lstrip('/')}"
