"""Refusal paths that must run before any mutation of an unfamiliar database."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app.server_db import OperatorError, inspect_database, set_password


def inventory(*, desktop=False, revision="0016", **flags):
    values = dict(elevated=False, vector=True, versioned=True, users=True, populated=True)
    values.update(flags)
    first = Mock()
    first.one.return_value = SimpleNamespace(**values)
    second = Mock()
    second.scalar_one_or_none.return_value = revision
    conn = AsyncMock()
    conn.execute.side_effect = [first, second]
    conn.scalar.return_value = desktop
    return conn


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case,reason",
    [
        ({"elevated": True}, "administrative"),
        ({"vector": False}, "vector extension"),
        ({"versioned": False}, "nonempty database"),
        ({"desktop": True}, "Desktop identities"),
        ({"revision": None}, "Missing database revision"),
    ],
)
async def test_refuse_incompatible_database(case, reason):
    db = inventory(**case)
    with pytest.raises(OperatorError, match=reason):
        await inspect_database(db)
    for call in db.execute.await_args_list + db.scalar.await_args_list:
        assert str(call.args[0]).strip().startswith("SELECT ")


@pytest.mark.asyncio
async def test_only_an_empty_database_permits_bootstrap():
    empty = inventory(populated=False, versioned=False, users=False)
    assert await inspect_database(empty) is None
    empty.scalar.assert_not_awaited()
    assert await inspect_database(inventory(revision="0015")) == "0015"
    assert await inspect_database(inventory()) == "0016"


@pytest.mark.asyncio
async def test_invalid_account_does_not_log_inputs_or_change_sessions():
    session = AsyncMock()
    with pytest.raises(OperatorError) as error:
        await set_password(session, "@local-private", "short-secret", create=False)
    assert "short-secret" not in str(error.value)
    assert "@local-private" not in str(error.value)
    session.scalar.assert_not_awaited()
    session.execute.assert_not_awaited()
    session.commit.assert_not_awaited()
