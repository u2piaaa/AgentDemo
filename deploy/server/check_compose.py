"""Linux CI only. Run from the repository root with a local Docker daemon."""

import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INPUTS = (
    ".dockerignore",
    "backend/app",
    "backend/migrations",
    "backend/alembic.ini",
    "backend/pyproject.toml",
    "backend/uv.lock",
    "frontend/src",
    "frontend/public",
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/tsconfig.json",
    "frontend/index.html",
    "frontend/vite.config.ts",
    "plugins",
    "deploy/server/Dockerfile",
    "deploy/server/compose.yaml",
    "deploy/server/init.py",
    "deploy/server/init-db.sh",
    "deploy/server/server.example.json",
)
DATABASE = "agentdemo_server"
RESTORE = "agentdemo_restore_check"
APP_USER = "agentdemo_app"


class CheckError(RuntimeError):
    """Safe diagnostics only. Process output can include credentials or test records."""


def diagnostic(raw: bytes, *, build=False) -> str:
    """Emit only fixed categories and numeric compiler / BuildKit codes."""
    hints = []
    if build:
        if stage_id := re.search(rb"(?m)^#([0-9]{1,4}) ERROR:", raw):
            hints.append("#" + stage_id[1].decode("ascii"))
        if code := re.search(rb"\berror (TS[0-9]{3,5}):", raw):
            hints.append(code[1].decode("ascii"))
    text = raw.lower()
    for phrase in (
        "permission denied",
        "no space left on device",
        "too many requests",
        "rate limit",
        "failed to resolve source metadata",
        "failed to calculate checksum",
        "failed to fetch",
        "connection refused",
        "timed out",
        "address already in use",
        "npm error",
        "no solution found",
        "failed to resolve import",
        "invalid command",
        "password authentication failed",
        "could not initialize the application role",
        "invalid application password file",
        "server command failed",
        "unhealthy",
    ):
        if phrase.encode() in text:
            hints.append(phrase)
    return ", ".join(hints[:4])


def stage(dest: Path) -> None:
    files = subprocess.run(
        ["git", "ls-files", "-z", "--", *INPUTS],
        cwd=ROOT,
        env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
        capture_output=True,
        check=True,
        timeout=20,
    ).stdout
    for name in files.decode("utf-8").split("\0"):
        if not name:
            continue
        source = ROOT / name
        if (
            Path(name).is_absolute()
            or source.resolve() != source
            or not source.is_file()
            or any(p.startswith(".") and p != ".dockerignore" for p in Path(name).parts)
        ):
            raise CheckError("Unexpected build input or link")
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        if name == "deploy/server/init-db.sh":
            target.chmod(
                0o644
            )  # Readable by the container postgres user under a strict host umask.


def check_ports(bindings: dict, port: int | None) -> None:
    expected = {"8787/tcp": [{"HostIp": "127.0.0.1", "HostPort": str(port)}]} if port else {}
    if {k: v for k, v in bindings.items() if v} != expected:
        raise CheckError("Unexpected Docker port publication")


# Run inside the actual app container. Test the image as well as the HTTP filter.
IMAGE_CHECK = b"""
import os, tempfile, zoneinfo
from pathlib import Path
root = Path('/opt/agentdemo')
assert os.geteuid() == 10001 and os.statvfs('/').f_flag & os.ST_RDONLY
assert Path.cwd() == root / 'backend'
assert [p.name for p in Path('/run/secrets').iterdir()] == ['server.json']
assert [p.name for p in (root / 'plugins').iterdir()] == ['web_search']
assert not {'DATABASE_URL', 'POSTGRES_PASSWORD', 'LLM_API_KEY'} & os.environ.keys()
assert not any((root / p).exists() for p in (
    '.local', 'desktop', 'config', 'backend/.env', 'backend/app/.env',
    'frontend/dist/guest.html', 'frontend/dist/ci-private.txt', 'plugins/web_search/.env',
))
assert not list((root / 'frontend/dist/assets').glob('guest*'))
assert (root / 'backend/alembic.ini').is_file()
assert (root / 'backend/migrations/env.py').is_file()
zoneinfo.ZoneInfo('Asia/Shanghai')
with tempfile.TemporaryFile(dir='/tmp') as tmp:
    tmp.write(b'ok')
"""


class Project:
    def __init__(self, tmp: Path, port: int):
        self.port = port
        self.name = "agentdemo-ci-" + secrets.token_hex(12)
        self.src = tmp / "src"
        self.work = self.src / "deploy/server"
        self.env = {
            "PATH": os.environ["PATH"],
            "HOME": str(tmp),
            "TMPDIR": str(tmp),
            "DOCKER_CONFIG": str(tmp / "docker"),
            "DOCKER_HOST": "unix:///var/run/docker.sock",
            "COMPOSE_DISABLE_ENV_FILE": "1",
            "BUILDKIT_PROGRESS": "plain",
            "AGENTDEMO_PORT": str(port),
        }

    def command(self, step, *argv, data=b"", timeout=45, allow_failure=False):
        try:
            result = subprocess.run(
                list(argv),
                cwd=self.work,
                env=self.env,
                input=data,
                capture_output=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise CheckError(f"{step} timed out") from None
        if result.returncode and not (allow_failure and result.returncode == 1):
            # Never parse a binary database dump as a log.
            raw = result.stderr + (result.stdout if step == "build" else b"")
            hint = diagnostic(raw, build=step == "build") or "output withheld"
            raise CheckError(f"{step} failed (exit {result.returncode}, {hint})")
        return result

    def compose(self, *args, step=None, **options):
        return self.command(
            step or args[0],
            "docker",
            "compose",
            "-p",
            self.name,
            "-f",
            "compose.yaml",
            *args,
            **options,
        )

    def empty(self):
        label = f"label=com.docker.compose.project={self.name}"
        for resource in ("container", "volume", "network"):
            extra = ("--all",) if resource == "container" else ()
            if self.command(
                "check isolation", "docker", resource, "ls", "--quiet", *extra, "--filter", label
            ).stdout.strip():
                return False
        return True

    def preflight(self):
        self.command("init", sys.executable, "-IB", "init.py", "--port", str(self.port))
        # These fake files must never be copied by the tested build.
        for path in (
            "backend/.env",
            "backend/app/.env",
            "plugins/web_search/.env",
            "frontend/public/ci-private.txt",
        ):
            (self.src / path).write_text("CI_CANARY=not-a-secret\n", encoding="ascii")
        config = json.loads(self.compose("config", "--format", "json").stdout)
        if (
            config.get("name") != self.name
            or set(config["services"]) != {"app", "db"}
            or set(config["volumes"]) != {"pgdata"}
            or set(config["networks"]) != {"default"}
            or config["volumes"]["pgdata"].get("external")
            or config["networks"]["default"].get("external")
            or config["volumes"]["pgdata"]["name"] != self.name + "_pgdata"
            or config["networks"]["default"]["name"] != self.name + "_default"
        ):
            raise CheckError("Unexpected Compose project or storage scope")
        app, db = config["services"]["app"], config["services"]["db"]
        (binding,) = app["ports"]
        if (
            db.get("ports")
            or binding["host_ip"] != "127.0.0.1"
            or str(binding["published"]) != str(self.port)
            or binding["target"] != 8787
            or Path(app["build"]["context"]) != self.src
            or app.get("volumes")
        ):
            raise CheckError("Unexpected Compose port, bind or build context")
        mounts = {m["target"]: m for m in db["volumes"]}
        init = mounts["/docker-entrypoint-initdb.d/10-agentdemo.sh"]
        data = mounts["/var/lib/postgresql/data"]
        if (
            len(db["volumes"]) != 2
            or not init.get("read_only")
            or init["type"] != "bind"
            or Path(init["source"]) != self.work / "init-db.sh"
            or data["type"] != "volume"
            or data["source"] != "pgdata"
        ):
            raise CheckError("Unexpected database mount")

    def admin(self, action: str, username: str, password: str) -> bool:
        if action not in {"create-user", "reset-password"} or "\n" in password or "\r" in password:
            raise CheckError("Invalid test account command")
        return (
            self.compose(
                "exec",
                "-T",
                "app",
                "python",
                "-m",
                "app.server",
                action,
                username,
                "--password-stdin",
                step=action,
                data=(password + "\n").encode(),
                allow_failure=True,
            ).returncode
            == 0
        )

    def start(self, *, recreate=False):
        self.compose(
            "up",
            "--detach",
            "--no-build",
            "--wait",
            "--wait-timeout",
            "150",
            *(["--force-recreate"] if recreate else []),
            timeout=270,
        )
        containers = set()
        for name in ("app", "db"):
            cid = self.compose("ps", "-q", name).stdout.decode().strip()
            if not re.fullmatch("[0-9a-f]{12,64}", cid):
                raise CheckError("Expected one running container per service")
            containers.add(cid)
            bindings = self.command(
                "inspect bindings",
                "docker",
                "inspect",
                "--format",
                "{{json .NetworkSettings.Ports}}",
                cid,
            ).stdout
            check_ports(json.loads(bindings), self.port if name == "app" else None)
        self.compose("exec", "-T", "app", "python", "-m", "app.server", "probe", step="probe")
        self.compose("exec", "-T", "app", "python", "-B", "-", data=IMAGE_CHECK, step="image")
        return containers

    def sql(self, db, sql, user=APP_USER):
        return self.compose(
            "exec",
            "-T",
            "db",
            "psql",
            "-XAtw",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            user,
            "-d",
            db,
            "-c",
            sql,
            step="database check",
        ).stdout.strip()

    def check_backup(self):
        # Never redirect a dump to a terminal or a file, or restore into the running DB.
        print("Checking pg_dump and a separate restore with the application role.", flush=True)
        query = """SELECT json_build_array(
            (SELECT version_num FROM alembic_version),
            (SELECT array_agg(id ORDER BY id) FROM users),
            (SELECT array_agg(id ORDER BY id) FROM knowledge_documents),
            (SELECT tableowner FROM pg_tables WHERE schemaname='public' AND tablename='users'))"""
        snapshot = json.loads(self.sql(DATABASE, query))
        if not all(snapshot) or snapshot[3] != APP_USER:
            raise CheckError("Expected app-owned schema, accounts and documents")
        flags = ("-w", "-U", APP_USER, "--no-owner", "--no-acl", "--no-comments")
        dump = self.compose(
            "exec",
            "-T",
            "db",
            "pg_dump",
            *flags,
            "-Fc",
            "-d",
            DATABASE,
            step="pg_dump",
        ).stdout
        self.compose("exec", "-T", "db", "createdb", "-w", "-U", "postgres", RESTORE)
        self.sql(
            RESTORE,
            f"""
            CREATE EXTENSION vector;
            REVOKE ALL ON DATABASE {RESTORE} FROM PUBLIC;
            GRANT CONNECT ON DATABASE {RESTORE} TO {APP_USER};
            REVOKE ALL ON SCHEMA public FROM PUBLIC;
            GRANT USAGE, CREATE ON SCHEMA public TO {APP_USER};""",
            "postgres",
        )
        self.compose(
            "exec",
            "-T",
            "db",
            "pg_restore",
            *flags,
            "--exit-on-error",
            "--single-transaction",
            "-d",
            RESTORE,
            data=dump,
            step="pg_restore",
        )
        if json.loads(self.sql(RESTORE, query)) != snapshot:
            raise CheckError("Restore did not reproduce the application-owned records")

    def run(self, exercise, release_port=None):
        if not self.empty():
            raise CheckError("Generated project name is occupied")
        self.preflight()
        try:
            print("Building an isolated Compose project.", flush=True)
            self.compose("build", "app", timeout=600)
            if release_port:
                release_port()
            print("Checking container readiness, image contents and published ports.", flush=True)
            original = self.start()
            restarted = False

            def restart():
                nonlocal restarted
                if original & self.start(recreate=True):
                    raise CheckError("A container survived forced recreation")
                restarted = True

            exercise(f"http://127.0.0.1:{self.port}", self.admin, restart)
            if not restarted:
                raise CheckError("Persistence across recreation was not exercised")
            self.check_backup()
        finally:
            self.compose("down", "--volumes", "--rmi", "local", "--timeout", "40", timeout=100)
            if not self.empty():
                raise CheckError("Disposable project cleanup incomplete")


def main():
    if sys.platform != "linux" or not __debug__:
        raise CheckError("Requires Linux with Python assertions enabled")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT / "desktop"))
    from cache_paths import cache_dir

    sys.path.insert(0, str(ROOT / "backend/scripts"))
    from server_scenario import exercise

    cache = cache_dir("server", "deployment")
    cache.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryDirectory(dir=cache, prefix="compose-") as directory,
        socket.socket() as sock,
    ):
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        project = Project(Path(directory), port)
        stage(project.src)
        project.run(exercise, sock.close)
    print("Compose recreation, browser checks, database restore and cleanup passed.")


if __name__ == "__main__":
    try:
        main()
    except CheckError as exc:
        sys.exit(str(exc))
    except (
        AssertionError,
        OSError,
        ValueError,
        RuntimeError,
        subprocess.SubprocessError,
        KeyError,
        IndexError,
        TypeError,
    ) as exc:
        trace = exc.__traceback__
        location = ""
        while trace:
            name = Path(trace.tb_frame.f_code.co_filename).name
            if name in {"check_compose.py", "server_scenario.py"}:
                location = f" in {name}:{trace.tb_lineno}"
            trace = trace.tb_next
        sys.exit(f"Compose check failed ({type(exc).__name__}){location}. Raw output withheld.")
