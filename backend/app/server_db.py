"""Preflight and operator-only account management for an isolated server database."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.core.security import hash_password, password_work
from app.models.user import User, UserSession
from app.schemas import RegisterCredentials


class OperatorError(RuntimeError):
    """Deliberately safe for an operator terminal."""


def _upgrade() -> None:
    root = Path(__file__).resolve().parents[1]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations").replace("%", "%%"))
    command.upgrade(config, "head")


async def inspect_database(conn: AsyncConnection) -> str | None:
    """Do not run migrations as the cluster administrator or adopt an existing desktop."""
    flags = (
        await conn.execute(
            text("""
        SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls
                    OR has_database_privilege(current_database(), 'CREATE') AS elevated,
               EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') AS vector,
               to_regclass('public.alembic_version') IS NOT NULL AS versioned,
               to_regclass('public.users') IS NOT NULL AS users,
               EXISTS (SELECT 1 FROM pg_tables WHERE schemaname = 'public') AS populated
        FROM pg_roles WHERE rolname = current_user
    """)
        )
    ).one()
    if flags.elevated:
        raise OperatorError(
            "Use an application login without administrative or database CREATE rights."
        )
    if not flags.vector:
        raise OperatorError("Ask the database administrator to enable the vector extension.")
    if not flags.versioned:
        if flags.populated:
            raise OperatorError("Refusing to initialize a nonempty database without a revision.")
        return None
    if flags.users and await conn.scalar(
        text("SELECT EXISTS (SELECT 1 FROM public.users WHERE username LIKE '@local-%')")
    ):
        raise OperatorError("Desktop identities detected. Use a separate server database.")
    revision = (
        await conn.execute(text("SELECT version_num FROM public.alembic_version"))
    ).scalar_one_or_none()
    if not revision:
        raise OperatorError("Missing database revision. Check the backup before recovery.")
    return revision


async def prepare_database(action: str) -> None:
    from app.api.routes.health import REQUIRED_SCHEMA, readiness
    from app.db.database import SessionLocal, engine

    async with engine.begin() as conn:
        # Serialize first boot and explicit upgrades, including separate CLI processes.
        if not await conn.scalar(
            text("SELECT pg_try_advisory_xact_lock(hashtext('agentdemo-server-bootstrap'))")
        ):
            raise OperatorError("Another server process is preparing the database.")
        # Release read locks on users and alembic_version before Alembic takes DDL locks.
        async with engine.connect() as reader:
            revision = await inspect_database(reader)
        if revision != REQUIRED_SCHEMA:
            if action == "migrate" or (action == "serve" and revision is None):
                # Alembic runs its own event loop and uses a separate connection.
                await asyncio.to_thread(_upgrade)
            else:
                raise OperatorError(
                    "Database not current. Back up first and run the migrate command."
                )
    async with SessionLocal() as session:
        status = await readiness(session)
        if not isinstance(status, dict) or status.get("status") != "ready":
            raise OperatorError("Database did not pass its readiness check.")


async def set_password(
    session: AsyncSession, username: str, password: str, *, create: bool
) -> None:
    try:
        new = RegisterCredentials(username=username, password=password)
    except ValidationError:
        raise OperatorError(
            "Use a valid 3–40 character username and a 15–128 character passphrase."
        ) from None
    encoded = await password_work(hash_password, new.password)
    normalized = new.username.casefold()
    if create:
        session.add(
            User(username=new.username, username_normalized=normalized, password_hash=encoded)
        )
    else:
        user = await session.scalar(
            select(User).where(User.username_normalized == normalized).with_for_update()
        )
        if user is None:
            raise OperatorError("No such server account.")
        user.password_hash = encoded
        await session.execute(
            update(UserSession)
            .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise OperatorError("Could not save the account. Check for a duplicate username.") from None
