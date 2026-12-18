"""The source-only control console is interactive and never creates a public tunnel."""

import asyncio
from io import StringIO
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.core.loopback import listeners
from app.remote.service import RemoteService


@pytest.fixture
def cli(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import share_visitors

    return share_visitors


ARGS = ["--origin", "https://visit.example.test"]


def test_redirected_console_or_missing_confirmation_never_opens_listener(cli, monkeypatch):
    remote = Mock()
    monkeypatch.setattr(cli, "RemoteService", remote)
    monkeypatch.setattr(cli, "sys", SimpleNamespace(stdin=StringIO(), stdout=StringIO()))
    with pytest.raises(SystemExit, match="交互终端"):
        cli.main(ARGS)
    interactive = SimpleNamespace(isatty=lambda: True)
    monkeypatch.setattr(cli, "sys", SimpleNamespace(stdin=interactive, stdout=interactive))
    monkeypatch.setattr("builtins.input", lambda _: "cancel")
    cli.main(ARGS)
    for extra in (["--port", "8000"], ["--origin", "http://visit.test"]):
        with pytest.raises(SystemExit, match="HTTPS"):
            cli.main(ARGS + extra)
    with pytest.raises(SystemExit, match="不可用"):
        cli.main(ARGS + ["--model", "default"])
    remote.assert_not_called()


async def test_operator_can_rotate_and_stop_without_database_or_public_connection(
    cli, dist, tmp_path, custom, monkeypatch, capsys
):
    remote = RemoteService(tmp_path, dist, (5173, 8000))
    with listeners(0) as ports:
        port = ports[0].getsockname()[1]
    keys = iter(["s", "n", "q"])
    codes = []

    def read():
        assert remote.state == "active" and remote.visit.port == port
        output = capsys.readouterr().out
        command = next(keys)
        found = re.search(r"[A-Z2-7]{4}(?:-[A-Z2-7]{4}){5}", output)
        if command == "n":
            assert "当前访客数 0" in output and not found
        else:
            assert found
            codes.append(found[0])
        if command == "q":
            assert codes[0] != codes[1]
            remote.visit.join(codes[1])
        return command

    monkeypatch.setattr(cli, "key", read)
    config = custom.model_copy(update={"port": port})
    await asyncio.wait_for(cli.serve(remote, config), 6)
    assert len(codes) == 2 and remote.state == "off" and not remote.visit
    with listeners(port):
        pass


async def test_console_exits_when_visit_expires_without_waiting_for_a_key(
    cli, dist, tmp_path, custom, monkeypatch
):
    remote = RemoteService(tmp_path, dist, ())
    with listeners(0) as ports:
        port = ports[0].getsockname()[1]

    def expire():
        remote.visit.deadline = 0

    monkeypatch.setattr(cli, "key", expire)
    await asyncio.wait_for(cli.serve(remote, custom.model_copy(update={"port": port})), 6)
    assert not remote.visit and remote.state == "off"
