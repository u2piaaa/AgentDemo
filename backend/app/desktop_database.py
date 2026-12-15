"""Find and start the local cluster, without claiming external services."""

from pathlib import Path
import socket
import subprocess

from sqlalchemy.engine import make_url


class StartupError(RuntimeError):
    """Stable, non-sensitive error identifier for the native startup panel."""


def report(code: str):
    print("AGENTDEMO:" + code, flush=True)


def pg_control(pg_bin: Path, data: Path, action: str, *options: str, timeout: int = 45):
    try:
        return subprocess.run(
            [str(pg_bin / "pg_ctl.exe"), action, "-D", str(data), "-s", *options],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=timeout,
            check=False,
        ).returncode
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise StartupError("DATABASE") from exc


def reachable(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.3):
            return True
    except OSError:
        return False


def ensure_database(home: Path, pg_bin: Path, url: str, *, required=False) -> bool:
    """Start only the cluster associated with this profile. Never initialize an existing one."""
    db = make_url(url)
    cluster = home / ".local" / "postgres"
    data = cluster / "data"
    if (
        db.host not in {"localhost", "127.0.0.1", "::1"}
        or not (pg_bin / "pg_ctl.exe").is_file()
        or not (data / "PG_VERSION").is_file()
    ):
        if required:
            raise StartupError("PROFILE")
        return False
    metadata = cluster / "desktop-port"
    expected = int(metadata.read_text(encoding="ascii")) if metadata.is_file() else 5432
    if (db.port or 5432) != expected:
        if required:
            raise StartupError("PROFILE")
        return False
    state = pg_control(pg_bin, data, "status")
    if state == 0:
        return False
    if state != 3:
        raise StartupError("DATABASE")
    if reachable("127.0.0.1", expected):
        raise StartupError("PGPORT")
    state = pg_control(pg_bin, data, "start", "-w", "-t", "35", "-l", str(cluster / "postgres.log"))
    if state != 0:
        raise StartupError("DATABASE")
    return True
