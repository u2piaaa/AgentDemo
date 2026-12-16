"""Parse public HTTP links without connecting. The original URL remains the dispatch target."""

from dataclasses import dataclass
from ipaddress import ip_address
import re
from urllib.parse import unquote_plus, urlsplit

_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_TRACKING = {"gclid", "fbclid", "msclkid", "dclid", "mc_cid", "mc_eid", "igshid", "yclid"}
_SECRET = {"token", "access_token", "api_key", "apikey", "password", "authorization", "client_secret"}
_BAD_CHAR = re.compile(r'[\s\x00-\x1f\x7f-\x9f<>"\\\u200b-\u200f\u202a-\u202e\u2066-\u2069\ud800-\udfff]')
_LOCAL = (".localhost", ".local", ".internal", ".home.arpa", ".lan")


def host_name(raw: str) -> str:
    if not raw or "%" in raw or _BAD_CHAR.search(raw):
        raise ValueError("Invalid host")
    name = raw.casefold().removesuffix(".")
    try:
        ip = ip_address(name)
    except ValueError:
        name = name.encode("idna").decode("ascii").lower()
        labels = name.split(".")
        if (len(name) > 253 or len(labels) < 2 or name.endswith(_LOCAL)
                or any(not _LABEL.fullmatch(label) for label in labels)
                or re.fullmatch(r"(?:0x[0-9a-f]+|[0-9]+)", labels[-1])):
            raise ValueError("Non-public domain")
        return name
    if not ip.is_global or ip.is_multicast or ip.is_reserved:
        raise ValueError("Non-public address")
    return ip.compressed


@dataclass(frozen=True)
class Link:
    url: str
    host: str
    key: tuple[str, str, int, str, str]


def public_link(raw: object) -> Link | None:
    if not isinstance(raw, str) or not raw or len(raw) > 2048 or _BAD_CHAR.search(raw):
        return None
    try:
        parsed = urlsplit(raw)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None
                or parsed.port == 0 or parsed.netloc.endswith(":")):
            return None
        host = host_name(parsed.hostname)
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        pairs = []
        for part in parsed.query.split("&"):
            key = unquote_plus(part.partition("=")[0]).casefold().replace("-", "_")
            if key in _SECRET:
                return None
            if key not in _TRACKING and not key.startswith("utm_"):
                pairs.append(part)
        # Do not case-fold paths, reorder repeating query keys, or mutate signed targets.
        key = parsed.scheme, host, port, parsed.path or "/", "&".join(pairs)
        return Link(raw, host, key)
    except (ValueError, UnicodeError):
        return None


def domains(raw: str) -> tuple[str, ...]:
    if not raw.strip():
        return ()
    values = list(filter(None, re.split(r"[\s,，]+", raw.strip())))
    if not values or len(values) > 64 or len(raw) > 4096:
        raise ValueError("Invalid domain list")
    return tuple(sorted({host_name(item) for item in values}))


def allows(host: str, allow: tuple[str, ...], block: tuple[str, ...]) -> bool:
    def matches(items):
        return any(host == item or host.endswith("." + item) for item in items)
    return (not allow or matches(allow)) and not matches(block)


_URL = re.compile(r"https?://[^\s<>\x22，。；！？、\u201d\u300d]+", re.I)
_TRAILING = ".,;:!?)'\u2019\u3001\u3002\uff0c\uff1b\uff1a\uff01\uff1f\uff09\u3011\u300d]"


def first_url(prompt: str) -> str | None:
    match = _URL.search(prompt)
    return match.group(0).rstrip(_TRAILING) if match else None


def without_urls(prompt: str) -> str:
    return _URL.sub(" ", prompt)


def mentioned_urls(prompt: str) -> set[str]:
    return {url.rstrip(_TRAILING) for url in _URL.findall(prompt)}
