"""Dry checks of the isolated Compose harness. These tests never invoke Docker."""

import json
from pathlib import Path
import subprocess

import pytest


@pytest.fixture
def smoke(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "deploy/server"))
    import check_compose

    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected process launch")

    monkeypatch.setattr(check_compose.subprocess, "run", forbidden)
    return check_compose


def test_staging_only_copies_indexed_sources_and_rejects_links(smoke, tmp_path, monkeypatch):
    root, dest = tmp_path / "repo", tmp_path / "isolated"
    root.mkdir()
    (root / "backend").mkdir()
    (root / "backend/app").mkdir()
    (root / "backend/.env").write_text("PRIVATE")
    (root / "backend/app/main.py").write_text("# tracked")
    monkeypatch.setattr(smoke, "ROOT", root)

    def listed(argv, **kwargs):
        assert argv[:3] == ["git", "ls-files", "-z"]
        return subprocess.CompletedProcess(argv, 0, b"backend/app/main.py\0")

    monkeypatch.setattr(smoke.subprocess, "run", listed)
    smoke.stage(dest)
    assert (dest / "backend/app/main.py").read_text() == "# tracked"
    assert not (dest / "backend/.env").exists()
    try:
        (root / "backend/app/main.py").rename(root / "backend/app/real.py")
        (root / "backend/app/main.py").symlink_to(root / "backend/.env")
    except OSError:
        pytest.skip("Symlinks unavailable")
    with pytest.raises(smoke.CheckError):
        smoke.stage(tmp_path / "other")


def test_private_environment_and_credentials_never_enter_arguments(smoke, tmp_path, monkeypatch):
    for name in ("COMPOSE_FILE", "COMPOSE_PROJECT_NAME", "DOCKER_CONTEXT", "DATABASE_URL"):
        monkeypatch.setenv(name, "PRIVATE")
    runner = smoke.Project(tmp_path, 44556)
    calls = []

    def capture(argv, **kwargs):
        assert "PRIVATE" not in repr(argv) and "PRIVATE" not in repr(kwargs["env"])
        assert kwargs["input"] == b"PRIVATE\n"
        assert kwargs["timeout"] > 0
        assert kwargs["capture_output"]
        calls.append(argv)
        return subprocess.CompletedProcess(argv, len(calls) - 1, b"PRIVATE", b"PRIVATE")

    monkeypatch.setattr(smoke.subprocess, "run", capture)
    assert runner.admin("create-user", "qa_user", "PRIVATE")
    assert not runner.admin("reset-password", "qa_user", "PRIVATE")
    assert calls[0][-9:] == [
        "exec",
        "-T",
        "app",
        "python",
        "-m",
        "app.server",
        "create-user",
        "qa_user",
        "--password-stdin",
    ]
    with pytest.raises(smoke.CheckError, match="account"):
        runner.admin("serve", "qa_user", "PRIVATE")
    with pytest.raises(smoke.CheckError, match="account"):
        runner.admin("create-user", "qa_user", "PRIVATE\nsecond")
    assert len(calls) == 2


def test_actual_bindings_must_be_loopback_and_database_private(smoke):
    with pytest.raises(smoke.CheckError):
        smoke.check_ports({"5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": "5555"}]}, None)
    smoke.check_ports({"5432/tcp": None}, None)
    good = {"HostIp": "127.0.0.1", "HostPort": "44556"}
    smoke.check_ports({"8787/tcp": [good]}, 44556)
    for bad in ([], [{**good, "HostIp": "0.0.0.0"}], [good, {**good, "HostIp": "::"}]):
        with pytest.raises(smoke.CheckError):
            smoke.check_ports({"8787/tcp": bad}, 44556)


def test_cleanup_is_scoped_even_after_a_failed_build(smoke, tmp_path, monkeypatch):
    runner = smoke.Project(tmp_path, 44556)
    calls = []
    monkeypatch.setattr(runner, "preflight", lambda: None)
    monkeypatch.setattr(runner, "empty", lambda: True)

    def fail(argv, **kwargs):
        calls.append(argv)
        assert kwargs["timeout"] > 0 and runner.name in argv
        return subprocess.CompletedProcess(argv, int("build" in argv), b"PRIVATE", b"PRIVATE")

    monkeypatch.setattr(smoke.subprocess, "run", fail)
    with pytest.raises(smoke.CheckError, match="build") as failure:
        runner.run(None)
    assert "PRIVATE" not in str(failure.value)
    assert len(calls) == 2 and "down" in calls[-1] and "--volumes" in calls[-1]


def test_refuse_project_collisions_before_any_mutation(smoke, tmp_path, monkeypatch):
    runner = smoke.Project(tmp_path, 44556)
    monkeypatch.setattr(runner, "empty", lambda: False)
    with pytest.raises(smoke.CheckError, match="occupied"):
        runner.run(None)


def test_preflight_rejects_shared_or_external_storage(smoke, tmp_path, monkeypatch):
    runner = smoke.Project(tmp_path, 44556)
    for path in ("backend/app", "plugins/web_search", "frontend/public", "deploy/server"):
        (runner.src / path).mkdir(parents=True)
    binding = {"host_ip": "127.0.0.1", "target": 8787, "published": "44556"}
    init = {
        "type": "bind",
        "source": str(runner.work / "init-db.sh"),
        "read_only": True,
        "target": "/docker-entrypoint-initdb.d/10-agentdemo.sh",
    }
    db = {"type": "volume", "source": "pgdata", "target": "/var/lib/postgresql/data"}
    config = {
        "name": runner.name,
        "networks": {"default": {"name": runner.name + "_default"}},
        "volumes": {"pgdata": {"name": runner.name + "_pgdata"}},
        "services": {
            "app": {"ports": [binding], "build": {"context": str(runner.src)}},
            "db": {"volumes": [init, db]},
        },
    }

    def inspect(argv, **kwargs):
        assert kwargs["cwd"] == runner.work and kwargs["env"]["AGENTDEMO_PORT"] == "44556"
        if argv[0] == "docker":
            assert argv[-3:] == ["config", "--format", "json"]
        else:
            assert argv[-3:] == ["init.py", "--port", "44556"]
        return subprocess.CompletedProcess(argv, 0, json.dumps(config).encode())

    monkeypatch.setattr(smoke.subprocess, "run", inspect)
    runner.preflight()
    init["read_only"] = False
    with pytest.raises(smoke.CheckError, match="mount"):
        runner.preflight()
    init["read_only"] = True
    binding["host_ip"] = "0.0.0.0"
    with pytest.raises(smoke.CheckError, match="port"):
        runner.preflight()
    binding["host_ip"] = "127.0.0.1"
    config["volumes"]["pgdata"]["external"] = True
    with pytest.raises(smoke.CheckError, match="storage"):
        runner.preflight()


def test_only_allowlisted_build_diagnostics_are_reported(smoke, tmp_path, monkeypatch):
    runner = smoke.Project(tmp_path, 44556)
    raw = (
        b"#17 [frontend 6/6] RUN PRIVATE_KEY=PRIVATE command\n"
        b"#17 1.28 src/PRIVATE.ts: error TS2307: PRIVATE\n"
        b"#17 ERROR: process PRIVATE did not complete\n"
    )

    def fail(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 1, b"PRIVATE", raw)

    monkeypatch.setattr(smoke.subprocess, "run", fail)
    with pytest.raises(smoke.CheckError) as result:
        runner.compose("build", "app")
    assert "#17" in str(result.value) and "TS2307" in str(result.value)
    assert "PRIVATE" not in str(result.value)
    assert smoke.diagnostic(b"PRIVATE invalid input") == ""
    assert smoke.diagnostic(b"PRIVATE permission denied for schema public") == "permission denied"


def test_restore_uses_a_different_database_and_checks_ownership(smoke, tmp_path, monkeypatch):
    runner = smoke.Project(tmp_path, 44556)
    calls = []
    ids = ["schema", ["a", "b", "c"], ["doc"], smoke.APP_USER]

    def capture(argv, **kwargs):
        assert "PRIVATE" not in repr(argv)
        calls.append(argv)
        if "pg_dump" in argv:
            assert smoke.DATABASE in argv and smoke.APP_USER in argv
            data = b"PRIVATE"
        elif "pg_restore" in argv:
            assert smoke.RESTORE in argv and smoke.DATABASE not in argv
            assert kwargs["input"] == b"PRIVATE"
            assert {"--no-owner", "--no-acl", "--exit-on-error", smoke.APP_USER} <= set(argv)
            data = b""
        elif "createdb" in argv:
            assert argv[-1] == smoke.RESTORE
            data = b""
        else:
            assert "psql" in argv
            if "postgres" in argv:
                assert smoke.RESTORE in argv and "CREATE EXTENSION vector" in argv[-1]
            data = json.dumps(ids).encode()
        return subprocess.CompletedProcess(argv, 0, data)

    monkeypatch.setattr(smoke.subprocess, "run", capture)
    runner.check_backup()
    assert len(calls) == 6
    ids[-1] = "postgres"
    with pytest.raises(smoke.CheckError, match="app-owned"):
        runner.check_backup()


def test_force_recreation_and_failure_do_not_skip_cleanup(smoke, tmp_path, monkeypatch):
    runner = smoke.Project(tmp_path, 44556)
    monkeypatch.setattr(runner, "preflight", lambda: None)
    monkeypatch.setattr(runner, "empty", lambda: True)
    calls = []

    def capture(argv, **kwargs):
        calls.append(argv)
        if "ps" in argv:
            data = (b"a" if argv[-1] == "app" else b"b") * 64
        elif "inspect" in argv:
            bindings = (
                {"8787/tcp": [{"HostIp": "127.0.0.1", "HostPort": "44556"}]}
                if argv[-1].startswith("a")
                else {"5432/tcp": None}
            )
            data = json.dumps(bindings).encode()
        else:
            data = b""
        return subprocess.CompletedProcess(argv, 0, data)

    monkeypatch.setattr(smoke.subprocess, "run", capture)
    with pytest.raises(smoke.CheckError, match="survived"):
        runner.run(lambda origin, admin, restart: restart())
    up = [call for call in calls if "up" in call]
    assert len(up) == 2 and "--force-recreate" in up[-1]
    assert all("--wait" in call and "--wait-timeout" in call for call in up)
    assert "down" in calls[-1] and "--volumes" in calls[-1]
