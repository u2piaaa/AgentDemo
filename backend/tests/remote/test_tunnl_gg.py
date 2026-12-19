"""Synthetic tunnl.gg JSON lines. No live SSH connection or user keys."""

from io import BytesIO
import json

import pytest

from app.remote import tunnl_gg as gg

LABEL = "happy-tiger-a1b2c3d4"
URL = f"https://{LABEL}.tunnl.gg"


def event(**fields):
    data = {"event": "tunnel", "url": URL, "stable": False, "subdomain": LABEL}
    return json.dumps({**data, **fields}).encode() + b"\r\n"


@pytest.mark.parametrize(
    "url",
    [
        None,
        1,
        URL.upper(),
        URL.replace("https:", "http:"),
        URL.replace("happy", "a"),
        URL.replace("tiger", "1tiger"),
        URL.replace("a1b2c3d4", "a1b2c3d"),
        URL.replace("a1b2c3d4", "g1b2c3d4"),
        URL.replace("happy", "happy.extra"),
        URL + ".example.test",
        URL + ":443",
        URL + "@example.test",
        URL + "/",
        URL + "?private",
        URL + "#private",
        URL + "\n",
    ],
)
def test_only_canonical_temporary_https_origin(url):
    assert gg.valid_origin(URL) and not gg.valid_origin(url)


def test_dns_label_byte_limit():
    label = "a" * 50 + "-cat-a1b2c3d4"
    assert len(label) == 63
    assert gg.valid_origin(f"https://{label}.tunnl.gg")
    assert not gg.valid_origin(f"https://a{label}.tunnl.gg")


@pytest.mark.parametrize(
    "row",
    [
        b"\n",
        b"banner\n",
        b"[]\n",
        b'{"event":"request"}\n',
        b'{"event":"notice"}\n',
        b'{"event":"tunnel"}\n',
        event(stable=True),
        event(stable=0),
        event(stable="false"),
        event().replace(b'"stable": false, ', b""),
        event(url=None),
        event(url=URL + "/"),
        event(subdomain=None),
        event(subdomain="other-tiger-a1b2c3d4"),
        event().replace(b'"stable":', b'"stable":true,"stable":'),
        event().replace(b'"event":', b'"nested":{"key":1,"key":2},"event":'),
        event().replace(b'"event":', b'"extra":NaN,"event":'),
        event()[:-3] + b"\n",
        event() + event(),
        event() + event(url=URL.replace("happy", "angry"), subdomain="angry-tiger-a1b2c3d4"),
        event() + b'{"event":"error","message":"private"}\n',
        event() + b'{"event":"request","event":"notice"}\n',
        event() + b"\xff\n",
    ],
)
def test_malformed_unexpected_and_second_registration_are_terminal(row, caplog):
    stream = BytesIO(row + event())
    registration = gg._Registration()
    registration.read(stream)
    assert registration.invalid and registration.origin is None
    assert stream.tell() == len(row)
    registration.read(stream)
    assert registration.origin is None and "private" not in caplog.text


def test_bounded_json_reader_drops_request_and_notice_details(caplog, capsys):
    registration = gg._Registration()
    traffic = b'{"event":"request","path":"/private"}\n{"event":"notice","text":"private"}\n'
    registration.read(BytesIO(event() + traffic * 2048))
    assert not registration.invalid and registration.origin == URL
    assert "private" not in repr(vars(registration)) + caplog.text
    assert capsys.readouterr() == ("", "")
    oversized = BytesIO(b'{"event":"request","path":"' + b"x" * 1000000)
    registration.read(oversized)
    assert oversized.tell() <= 16385 and registration.invalid and registration.origin is None
