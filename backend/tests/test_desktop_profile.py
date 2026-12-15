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
    monkeypatch.setattr(desktop, "ensure_database", lambda *a, **kw: owned)
    monkeypatch.setattr(desktop, "pg_control", lambda *a: actions.append(a[2]) or 0)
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
