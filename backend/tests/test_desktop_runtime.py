import subprocess

import pytest

from app import desktop_runtime as host


def cluster(tmp_path):
    root = tmp_path / ".local/postgres"
    (root / "data").mkdir(parents=True)
    (root / "data/PG_VERSION").write_text("16")
    binary = root / "pgsql/bin"
    binary.mkdir(parents=True)
    (binary / "pg_ctl.exe").touch()
    return binary


URL = "postgresql+asyncpg://agent@127.0.0.1:5432/agent_demo"


def test_starts_existing_stopped_cluster_only_when_needed(tmp_path, monkeypatch):
    calls = []
    states = iter([3, 0, 0])
    binary = cluster(tmp_path)

    def control(bin_path, data, action, *options):
        calls.append((bin_path, data, action, options))
        return next(states)

    monkeypatch.setattr(host, "pg_control", control)
    monkeypatch.setattr(host, "reachable", lambda *args: False)
    assert host.ensure_database(tmp_path, binary, URL)
    assert not host.ensure_database(tmp_path, binary, URL)
    assert [c[2] for c in calls] == ["status", "start", "status"]
    assert "-w" in calls[1][3] and "-l" in calls[1][3]
    assert all(c[1] == tmp_path / ".local/postgres/data" for c in calls)


def test_do_not_claim_another_installation_or_reinitialize(tmp_path, monkeypatch):
    monkeypatch.setattr(host, "pg_control", lambda *args: pytest.fail("must not touch a cluster"))
    assert not host.ensure_database(tmp_path, tmp_path, URL)
    binary = cluster(tmp_path)
    assert not host.ensure_database(tmp_path, binary, URL.replace("5432", "5433"))
    assert not host.ensure_database(tmp_path, binary, URL.replace("127.0.0.1", "db.example"))
    with pytest.raises(host.StartupError, match="PROFILE"):
        host.ensure_database(tmp_path, tmp_path, URL, required=True)


@pytest.mark.parametrize("state,occupied,code", [(3, True, "PGPORT"), (4, False, "DATABASE")])
def test_other_server_or_unreadable_cluster_never_starts(
    tmp_path, monkeypatch, state, occupied, code
):
    binary = cluster(tmp_path)
    actions = []
    monkeypatch.setattr(host, "reachable", lambda *args: occupied)

    def control(*args):
        actions.append(args[2])
        return state

    monkeypatch.setattr(host, "pg_control", control)
    with pytest.raises(host.StartupError, match=code):
        host.ensure_database(tmp_path, binary, URL)
    assert actions == ["status"]


def test_github_cli_is_optional_and_never_logs_the_token(tmp_path, monkeypatch, capsys):
    cli = tmp_path / "GitHub CLI" / "gh.exe"
    cli.parent.mkdir()
    cli.touch()
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    monkeypatch.setenv("GITHUB_PERSONAL_ACCESS_TOKEN", "")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(args=[], returncode=0, stdout=b"synthetic\n"),
    )
    host.load_github_cli()
    assert host.os.environ["GITHUB_PERSONAL_ACCESS_TOKEN"] == "synthetic"
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("already set"))
    host.load_github_cli()
    assert capsys.readouterr() == ("", "")


def test_desktop_failure_does_not_return_credentials(monkeypatch, capsys):
    def fail(args):
        raise ValueError("fixture-sensitive-configuration")

    monkeypatch.setattr(host, "desktop", fail)
    monkeypatch.setattr(host.sys, "argv", ["app.desktop_runtime"])
    assert host.main() == 1
    out, err = capsys.readouterr()
    assert out == "AGENTDEMO:FAIL:CONFIG\n"
    assert "fixture-sensitive" not in err
