"""First-run provisioning for a per-user, offline Windows installation only."""

import asyncio
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess

import asyncpg

from app.desktop_database import StartupError, pg_control, report


@dataclass(frozen=True)
class Profile:
    port: int
    owner: str
    password: str
    initialized: bool = False

    @property
    def url(self):
        return f"postgresql+asyncpg://agent:{self.password}@127.0.0.1:{self.port}/agent_demo"


def write_atomic(path: Path, text: str):
    temp = path.with_name(f".{path.name}.{secrets.token_hex(6)}.tmp")
    try:
        with temp.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def available(port: int) -> bool:
    # Test an exclusive bind. An outbound socket may own this port without listening.
    # Never send startup traffic or credentials to an unknown process.
    try:
        with socket.socket() as sock:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind(("127.0.0.1", port))
            return True
    except OSError:
        return False


def free_port(excluded=()) -> int:
    # Do not persist a port from the OS pool allocated to transient outbound connections.
    for _ in range(32):
        port = 20000 + secrets.randbelow(25000)
        if port not in excluded and available(port):
            return port
    raise StartupError("PGPORT")


def start_private_cluster(pg: Path, cluster: Path, preferred: int, reserved: tuple[int, ...]):
    data = cluster / "data"
    state = pg_control(pg, data, "status")
    if state == 0:
        # A previous host may have closed before its database, including on a fallback port.
        try:
            port = int((data / "postmaster.pid").read_bytes().splitlines()[3])
        except (OSError, ValueError, IndexError) as exc:
            raise StartupError("DATABASE") from exc
        if not 1024 <= port <= 65535 or port in reserved:
            raise StartupError("PGPORT")
        return False, port
    if state != 3:
        raise StartupError("DATABASE")

    log = cluster / "postgres.log"
    port = preferred
    for _ in range(2):
        if port in reserved or not available(port):
            port = free_port((*reserved, port))
        offset = log.stat().st_size if log.exists() else 0
        result = pg_control(
            pg, data, "start", "-w", "-t", "35", "-l", str(log),
            "-o", f"-h 127.0.0.1 -p {port}",
        )
        if result == 0:
            return True, port
        # There is still a race between releasing our test socket and PostgreSQL binding.
        # Only retry a confirmed bind failure from this attempt, never a damaged cluster.
        if pg_control(pg, data, "status") != 3 or not log.is_file():
            raise StartupError("DATABASE")
        with log.open("rb") as stream:
            stream.seek(offset)
            if b"could not bind IPv4 address" not in stream.read(16384):
                raise StartupError("DATABASE")
        reserved = (*reserved, port)
    raise StartupError("PGPORT")


def load_profile(cluster: Path) -> Profile:
    # Only an empty directory is a new installation. A missing file never resets user data.
    path = cluster / "connection.json"
    if not path.exists():
        if any(cluster.iterdir()):
            raise StartupError("PROFILE")
        profile = Profile(free_port(), secrets.token_hex(32), secrets.token_hex(32))
        write_atomic(path, json.dumps(asdict(profile)))
        return profile
    try:
        profile = Profile(**json.loads(path.read_bytes()))
        if not (1024 <= profile.port <= 65535 and isinstance(profile.initialized, bool)):
            raise ValueError()
        if not all(re.fullmatch("[a-f0-9]{64}", p) for p in (profile.owner, profile.password)):
            raise ValueError()
    except (TypeError, ValueError, OSError) as exc:
        raise StartupError("PROFILE") from exc
    return profile


def init_cluster(pg: Path, cluster: Path, profile: Profile):
    # Only publish a complete cluster. An interrupted initdb can start again in a new directory.
    data = cluster / "data"
    if data.exists():
        version = data / "PG_VERSION"
        if not version.is_file() or version.read_text(encoding="ascii").strip() != "16":
            raise StartupError("PROFILE")
        return
    if profile.initialized:
        raise StartupError("PROFILE")
    report("INITIALIZING")
    # A Windows 0o700 temporary directory denies access to initdb's restricted token.
    # The app already created a private profile with an inheritable user SID.
    temp = cluster / f"create-{secrets.token_hex(12)}"
    temp.mkdir()
    # initdb interpolates the ANSI share path into bootstrap SQL. A single-byte
    # template is needed for non-ASCII Windows paths. User data is always UTF-8.
    encoding = "UTF8" if str(pg).isascii() else "LATIN1"
    try:
        auth = temp / "owner"
        auth.write_text(profile.owner + "\n", encoding="ascii")
        stage = temp / "new"
        subprocess.run(
            [
                str(pg / "initdb.exe"), "-D", str(stage), "-U", "postgres",
                "--locale=C", f"--encoding={encoding}", "--auth=scram-sha-256",
                "--no-instructions", "--pwfile", str(auth),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=True,
            timeout=90,
        )
        with (stage / "postgresql.conf").open("a", encoding="ascii", newline="\n") as f:
            f.write(
                "\n# AgentDemo private cluster\n"
                "listen_addresses = '127.0.0.1'\n"
                f"port = {profile.port}\n"
                "password_encryption = 'scram-sha-256'\n"
                "shared_buffers = '64MB'\nmax_connections = 48\n"
            )
        stage.rename(data)
    except (subprocess.SubprocessError, OSError) as exc:
        raise StartupError("DATABASE") from exc
    finally:
        shutil.rmtree(temp)


async def create_database(profile: Profile):
    # Fixed SQL identifiers. The literal is generated and validated as 64 hex characters.
    credentials = {
        "host": "127.0.0.1", "port": profile.port, "user": "postgres",
        "password": profile.owner, "timeout": 6, "command_timeout": 30,
    }
    admin = await asyncpg.connect(**credentials, database="postgres")
    try:
        if not await admin.fetchval("SELECT 1 FROM pg_roles WHERE rolname='agent'"):
            await admin.execute(
                f"CREATE ROLE agent LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '{profile.password}'"
            )
        if not await admin.fetchval("SELECT 1 FROM pg_database WHERE datname='agent_demo'"):
            await admin.execute(
                "CREATE DATABASE agent_demo WITH TEMPLATE template0 OWNER agent ENCODING 'UTF8'"
            )
    finally:
        await admin.close()
    db = await asyncpg.connect(**credentials, database="agent_demo")
    try:
        await db.execute("CREATE EXTENSION IF NOT EXISTS vector")
    finally:
        await db.close()


def configure(home: Path, root: Path, profile: Profile):
    from app.core.config import get_settings

    # Keep credentials separate from editable model preferences and MCP child environments.
    os.environ["DATABASE_URL"] = profile.url
    os.environ["PLUGIN_DIR"] = str(root / "plugins")
    mcp = home / "mcp.servers.json"
    if not mcp.exists():
        runtime = root / "runtime"
        mcp = home / ".local" / "fetch.json"
        fetch = {
            "transport": "stdio",
            "protocol_mode": "legacy",
            "command": str(runtime / "python" / "python.exe"),
            "args": ["-I", "-S", "-B", "-X", "utf8", str(runtime / "fetch_entry.py")],
        }
        write_atomic(mcp, json.dumps({"servers": {"fetch": fetch}}))
    os.environ["MCP_CONFIG_PATH"] = str(mcp)
    get_settings.cache_clear()
    try:
        get_settings()
    finally:
        os.environ.pop("DATABASE_URL", None)


async def private_schema(profile: Profile) -> str:
    db = await asyncpg.connect(
        host="127.0.0.1", port=profile.port, user="agent", password=profile.password,
        database="agent_demo", timeout=6, command_timeout=15,
    )
    try:
        rows = await db.fetch("SELECT version_num FROM alembic_version")
        if len(rows) != 1:
            raise StartupError("SCHEMA")
        return rows[0][0]
    finally:
        await db.close()


def upgrade_private(root: Path, current: Profile):
    """Only advance the known private desktop database, never a linked checkout."""
    from app.api.routes.health import REQUIRED_SCHEMA

    try:
        revision = asyncio.run(private_schema(current))
        if revision == REQUIRED_SCHEMA:
            return
        if REQUIRED_SCHEMA != "0016_body_atlas" or revision not in (
            "0014_episode_ranges", "0015_workspace_memory",
        ):
            raise StartupError("SCHEMA")
        # PostgreSQL runs the additive migrations in a transaction. A failure
        # keeps the previous schema, profile, and credentials intact on disk.
        report("MIGRATIONS")
        migrate(root)
    except Exception as exc:
        raise StartupError("SCHEMA") from exc


def migrate(root: Path):
    from alembic import command
    from alembic.config import Config

    config = Config()
    config.set_main_option("script_location", str(root / "backend/migrations").replace("%", "%%"))
    command.upgrade(config, "head")


@contextmanager
def personal_database(home: Path, root: Path, reserved: tuple[int, ...] = ()):
    pg = root / "runtime/postgres/bin"
    cluster = home / ".local/postgres"
    if not (pg / "initdb.exe").is_file() or not (pg / "pg_ctl.exe").is_file():
        raise StartupError("MISSING")
    if (home / "personal-v1").exists() and not (cluster / "connection.json").is_file():
        raise StartupError("PROFILE")
    cluster.mkdir(parents=True, exist_ok=True)
    profile = load_profile(cluster)
    init_cluster(pg, cluster, profile)
    metadata = cluster / "desktop-port"
    if not metadata.exists():
        write_atomic(metadata, str(profile.port))
    elif metadata.read_bytes().strip() != str(profile.port).encode("ascii"):
        raise StartupError("PROFILE")
    report("POSTGRES")
    owned, port = start_private_cluster(pg, cluster, profile.port, reserved)
    try:
        # A temporary port applies only to this process. Keep the preferred port and secrets intact.
        current = replace(profile, port=port)
        configure(home, root, current)
        if not profile.initialized:
            report("MIGRATIONS")
            try:
                asyncio.run(create_database(current))
                migrate(root)
            except Exception as exc:
                raise StartupError("SCHEMA") from exc
            write_atomic(home / "personal-v1", "AgentDemo\n")
            write_atomic(cluster / "connection.json", json.dumps({
                **asdict(profile), "initialized": True,
            }))
        else:
            upgrade_private(root, current)
        yield
    finally:
        if owned:
            result = pg_control(pg, cluster / "data", "stop", "-m", "fast", "-w", "-t", "20")
            if result != 0:
                report("STOP_PENDING")
