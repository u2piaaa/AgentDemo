from dataclasses import asdict, replace
import json
from pathlib import Path
import subprocess

import pytest

from app import desktop_profile as desktop
from app.desktop_database import StartupError


def test_initial_profile_is_local_unique_and_persistent(tmp_path):
    other = tmp_path / "other"
    first = tmp_path / "first"
    other.mkdir()
    first.mkdir()
    initial = desktop.load_profile(first)
    assert initial == desktop.load_profile(first)
    assert len({initial.owner, initial.password, desktop.load_profile(other).password}) == 3
    assert "127.0.0.1" in initial.url and not initial.initialized
    assert initial.owner not in initial.url
    assert 1024 <= initial.port <= 65535


@pytest.mark.parametrize("contents", [None, "{}", "bad-json", '{"password":"p"}'])
def test_bad_profile_is_never_replaced(tmp_path, contents):
    existing = tmp_path / "data"
    existing.mkdir()
    file = tmp_path / "connection.json"
    if contents is not None:
        file.write_text(contents)
    with pytest.raises(StartupError, match="PROFILE"):
        desktop.load_profile(tmp_path)
    assert existing.is_dir()
    assert (file.read_text() if file.is_file() else None) == contents


def test_completed_data_missing_or_different_major_fails_closed(tmp_path):
    profile = replace(desktop.load_profile(tmp_path), initialized=True)
    with pytest.raises(StartupError, match="PROFILE"):
        desktop.init_cluster(tmp_path, tmp_path, profile)
    data = tmp_path / "data"
    data.mkdir()
    (data / "PG_VERSION").write_text("17")
    with pytest.raises(StartupError, match="PROFILE"):
        desktop.init_cluster(tmp_path, tmp_path, profile)
    assert (data / "PG_VERSION").read_text() == "17"


@pytest.mark.parametrize("binary_name", ["programs", "程序 文件"])
def test_initdb_stages_scram_loopback_only_and_no_secrets_in_arguments(
    tmp_path, binary_name, monkeypatch
):
    profile = desktop.load_profile(tmp_path)
    inputs = []

    def run(cmd, **kwargs):
        assert profile.owner not in str(cmd) and profile.password not in str(cmd)
        assert "--auth=scram-sha-256" in cmd and "--locale=C" in cmd
        assert kwargs["stderr"] == subprocess.DEVNULL
        secret = Path(cmd[-1])
        assert secret.read_text().strip() == profile.owner
        inputs.append(secret)
        data = Path(cmd[cmd.index("-D") + 1])
        data.mkdir()
        (data / "PG_VERSION").write_text("16")

    monkeypatch.setattr(desktop.subprocess, "run", run)
    desktop.init_cluster(tmp_path / binary_name, tmp_path, profile)
    desktop.init_cluster(tmp_path / binary_name, tmp_path, profile)
    assert len(inputs) == 1 and not inputs[0].exists()
    config = (tmp_path / "data/postgresql.conf").read_text()
    assert "listen_addresses = '127.0.0.1'" in config and str(profile.port) in config
    assert profile.password not in config and profile.owner not in config


def test_partial_initdb_failure_allows_retry(tmp_path, monkeypatch):
    profile = desktop.load_profile(tmp_path)

    def fail(*args, **kwargs):
        raise subprocess.TimeoutExpired("initdb", 90)

    monkeypatch.setattr(desktop.subprocess, "run", fail)
    with pytest.raises(StartupError, match="DATABASE"):
        desktop.init_cluster(tmp_path, tmp_path, profile)
    assert [p.name for p in tmp_path.iterdir()] == ["connection.json"]
    assert desktop.load_profile(tmp_path) == profile


@pytest.mark.parametrize("owned", [True, False])
def test_first_run_migrates_once_and_only_stops_owned_process(tmp_path, owned, monkeypatch):
    pg = tmp_path / "runtime/postgres/bin"
    pg.mkdir(parents=True)
    for name in ("initdb.exe", "pg_ctl.exe"):
        (pg / name).touch()
    actions = []

    async def create_db(profile):
        actions.append("database")

    monkeypatch.setattr(desktop, "init_cluster", lambda *a: None)
    monkeypatch.setattr(desktop, "configure", lambda *a: None)
    monkeypatch.setattr(desktop, "start_private_cluster", lambda pg, root, port, reserved: (owned, port))
    monkeypatch.setattr(desktop, "pg_control", lambda *a: actions.append(a[2]) or 0)
    async def read_version(profile):
        from app.api.routes.health import REQUIRED_SCHEMA
        return REQUIRED_SCHEMA

    monkeypatch.setattr(desktop, "private_schema", read_version)
    monkeypatch.setattr(desktop, "create_database", create_db)
    monkeypatch.setattr(desktop, "migrate", lambda *a: actions.append("migrate"))
    cluster = tmp_path / ".local/postgres"

    for _ in range(2):
        with desktop.personal_database(tmp_path, tmp_path):
            actions.append("serve")
    assert actions == ["database", "migrate"] + (["serve", "stop"] if owned else ["serve"]) * 2
    assert desktop.load_profile(cluster).initialized
    (cluster / "connection.json").unlink()
    with pytest.raises(StartupError, match="PROFILE"), desktop.personal_database(tmp_path, tmp_path):
        pytest.fail("no workspace served")


def test_untrusted_password_field_is_rejected(tmp_path):
    profile = desktop.load_profile(tmp_path)
    file = tmp_path / "connection.json"
    file.write_text(json.dumps({**asdict(profile), "password": "'"}))
    with pytest.raises(StartupError, match="PROFILE"):
        desktop.load_profile(tmp_path)


def test_port_choice_skips_reserved_and_occupied_sockets(monkeypatch):
    ports = iter([11, 12, 13])
    monkeypatch.setattr(desktop.secrets, "randbelow", lambda limit: next(ports))
    monkeypatch.setattr(desktop, "available", lambda p: p != 20012)
    assert desktop.free_port((20011,)) == 20013
    monkeypatch.setattr(desktop.secrets, "randbelow", lambda limit: 12)
    with pytest.raises(StartupError, match="PGPORT"):
        desktop.free_port()


def test_bound_but_not_listening_is_not_a_free_database_port():
    with desktop.socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        assert not desktop.available(sock.getsockname()[1])


@pytest.mark.parametrize("busy", ["web", "socket", "race"])
def test_private_db_retries_conflict_only_on_loopback(tmp_path, busy, monkeypatch):
    calls = []

    def control(pg, data, action, *options):
        if action == "status":
            return 3
        assert action == "start" and "-o" in options
        calls.append(options[options.index("-o") + 1])
        if busy == "race" and len(calls) == 1:
            (tmp_path / "postgres.log").write_bytes(b"could not bind IPv4 address")
            return 1
        return 0

    monkeypatch.setattr(desktop, "pg_control", control)
    monkeypatch.setattr(desktop, "available", lambda port: busy != "socket" or port != 22100)
    monkeypatch.setattr(desktop, "free_port", lambda excluded: 22111 if 22100 in excluded else 22100)
    reserved = (22100,) if busy == "web" else ()
    assert desktop.start_private_cluster(tmp_path, tmp_path, 22100, reserved) == (True, 22111)
    assert calls[-1] == "-h 127.0.0.1 -p 22111"
    assert len(calls) == (2 if busy == "race" else 1)


def test_old_bind_error_does_not_trigger_retry_after_unrelated_failure(tmp_path, monkeypatch):
    log = tmp_path / "postgres.log"
    log.write_bytes(b"could not bind IPv4 address\n")
    calls = []

    def control(pg, data, action, *options):
        calls.append(action)
        if action == "status":
            return 3
        with log.open("ab") as f:
            f.write(b"FATAL: missing control file")
        return 1

    monkeypatch.setattr(desktop, "pg_control", control)
    monkeypatch.setattr(desktop, "available", lambda port: True)
    with pytest.raises(StartupError, match="DATABASE"):
        desktop.start_private_cluster(tmp_path, tmp_path, 22200, ())
    assert calls == ["status", "start", "status"]


def test_already_running_private_cluster_keeps_ownership_and_actual_port(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop, "pg_control", lambda *args: 0)
    data = tmp_path / "data"
    data.mkdir()
    pid = data / "postmaster.pid"
    with pytest.raises(StartupError, match="DATABASE"):
        desktop.start_private_cluster(tmp_path, tmp_path, 27000, ())
    pid.write_bytes(b"123\nprofile\n1000000000\n27001\n")
    assert desktop.start_private_cluster(tmp_path, tmp_path, 27000, ()) == (False, 27001)
    with pytest.raises(StartupError, match="PGPORT"):
        desktop.start_private_cluster(tmp_path, tmp_path, 27000, (27001,))


@pytest.mark.parametrize("revision", ["0014_episode_ranges", "0015_workspace_memory", "0016_body_atlas", "unknown", "future_version"])
def test_only_verified_private_schema_can_advance(tmp_path, revision, monkeypatch):
    actions = []

    async def read_version(profile):
        return revision

    monkeypatch.setattr(desktop, "private_schema", read_version)
    monkeypatch.setattr(desktop, "migrate", lambda root: actions.append(root))
    current = replace(desktop.load_profile(tmp_path), initialized=True)
    if revision == "0016_body_atlas":
        desktop.upgrade_private(tmp_path, current)
        assert not actions
    elif revision in {"0014_episode_ranges", "0015_workspace_memory"}:
        desktop.upgrade_private(tmp_path, current)
        assert actions == [tmp_path]
    else:
        with pytest.raises(StartupError, match="SCHEMA"):
            desktop.upgrade_private(tmp_path, current)
        assert not actions
