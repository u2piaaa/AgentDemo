# Local release operations

Use `test` for development, then merge checked commits into `run` and push both
branches. The normal checkout serves 8000/5173; acceptance worktrees use other
ports and a separate database. Git state and a live process are separate facts.

For the Windows client, follow the [desktop release and recovery guide](../desktop/architecture.md).
An installed application serves its bundled frontend and backend. Updating a Git branch alone
does not update that copy. Exit via the tray, rebuild the setup program after verification,
install the checked update, and verify the live executable and assets.

The [account server](../../deploy/server/README.md) has its own versioned image,
private configuration and volume. Use the [server backup and recovery steps](../../deploy/server/README.md#备份升级与恢复)
before changing it. Verify the Linux [server checks](server-verification.md) for
both branches. The 2.3.0 release keeps schema `0016_body_atlas` and extraction
version 6. It does not migrate a desktop workspace into a server.

## Before updating the running app

1. Check `git worktree list`, `git branch --show-current` and
   `git status --short --branch` in each intended checkout. Do not reset another
   worktree to make its branch match.
2. Inspect `Get-NetTCPConnection -State Listen -LocalPort 8000,5173` and the owning
   process command lines. Stop the identified backend and its workers before
   applying task/session migrations. Do not terminate unrelated processes.
3. Back up the configured PostgreSQL database with `pg_dump -Fc`. Keep that dump
   and local configuration backups under ignored `.local/backups`, verify the
   archive with `pg_restore --list`, and record its checksum. Never commit them.
4. Note schema revision and row counts for users, conversations/messages,
   documents/chunks, memories, tasks/schedules and tool audits. Compare them after
   migration before adding any acceptance data.

## Install and migrate

On Windows use CPython 3.14.11 for the application and Chrome checks. It includes the
[Windows socket cleanup fix](https://github.com/python/cpython/pull/161392). Use Node 24 LTS
(24.15.0 or later in that line). Run the full gate first in the test checkout
with an isolated database. Do not set test database variables in the stable
terminal. Verify the target and ensure the backup restores into a separate
database before modifying stable data. Keep the baseline counts locally.

```powershell
# Stable checkout root
uv sync --project mcp/fetch --locked --python 3.14.11
cd frontend
npm ci
npm test
npm run build
npm audit --audit-level=high
cd ../backend
uv sync --locked --extra dev --python 3.14.11
uv pip check
uv run --locked --extra dev alembic current
uv run --locked --extra dev alembic upgrade head
uv run --locked --extra dev alembic check
uv run --locked --extra dev alembic current
cd ..
```

The required migration is `0016_body_atlas`. The 2.2.0 through 2.2.5
clients use extraction versions 1 through 6 respectively. Version 6
distinguishes a period-specific office from a past one. The account server in
2.3.0 uses version 6 as well. Release 2.3.1 uses version 7 for [house names,
counts and sourced relations](../memory-workspace/family-links.md). Release 2.3.2
uses version 8 for [house clues](../memory-workspace/house-clues.md) on both the
desktop and account server. Release 2.3.3 uses version 10 for
[people, artifacts and local history](../memory-workspace/field-notes.md)
and [graph-assisted context retrieval](../memory-workspace/graph-context.md).
The earlier 2.3.3 checkpoint used version 9. Before downgrading, finish queued
tasks and remove any new `context_max_chars` values from provider options.
These releases change no table or model file. A single-document
link needs its exact current revision and index. Let the ordinary, unpinned map
finish indexing first. Use the same backend and web build. Clients older than
2.2.4 cannot interpret single-document links. Close the previous
process and install the verified client. On first visit to each scope, old
derived rows stay hidden while the app rebuilds them in batches. Rolling
back to 2.3.1, 2.3.0 or an earlier 2.2.x release also triggers this rebuild without changing the
database schema. Never point two versions at the same
database at once. For earlier clients follow the downgrade notes below.

Upgrading from `0010_auth_sessions` adds the library and spaces, schedule settings, preferences and excerpt
ranges, scoped memory facts, local chunk embeddings, a preference switch and the
three derived tables for [in-document evidence](../memory-workspace/body-atlas.md).
Back up the database and the local identity together. For linked workspaces
migrate with Alembic before opening the updated client. A client-managed
private database can advance from `0014_episode_ranges` or `0015_workspace_memory` at startup.
Rehearse with a restored copy. When rolling back to 2.1.6, close both listeners,
keep a new dump, then use the 2.2.0 migration scripts to downgrade that copy
to `0015_workspace_memory` and verify every original table count. The reverse
step drops the three derived tables. A verified pre-upgrade database and its
matching local identity are an alternative when no later changes need preserving.
Check every prior table's count before starting the scheduler. Keep
the dump, checksum, restore listing, original settings and verification counts
off Git. See the [schema notes](../memory-workspace/architecture.md) for revision
semantics. Existing sessions still expire under the previous policy.

Keep existing model, embedding and search credentials in the ignored local
environment. The default reranker is local MMR; optional API reranking requires
its own configuration. Do not copy a test fixture URL or mock search provider
into the stable environment. Remote origins must be explicitly configured;
the standard loopback CORS expression is in `backend/.env.example`.

Check the [private MCP configuration](../reference/mcp-compatibility.md#client-mode)
and the path to each local command before restarting. Existing files can stay in
the repository root when `MCP_CONFIG_PATH=../mcp.servers.json` is set explicitly.
Fetch MCP has its own locked environment under `mcp/fetch`. GitHub MCP uses the
configured official binary and read-only tool selection. Its environment
reference must resolve when the backend starts. If intentionally reusing the
already-authenticated GitHub CLI, inject `gh auth token --hostname github.com`
into `GITHUB_PERSONAL_ACCESS_TOKEN` in that backend process only; do not print or
save the token. Missing credentials should remain visible as a server error.

## Start and verify

Start the built workspace from the root in one PowerShell terminal.

```powershell
.\Start-AgentDemo.ps1 -Check
.\Start-AgentDemo.ps1
```

If necessary add `-StartDatabase` to start this checkout's initialized local
PostgreSQL installation. Add `-UseGitHubCli` only for an intended GitHub MCP
configuration with a signed-in CLI. The script never changes the schema or
downloads a model. Only one process owns the loopback UI and API listeners
on 5173 and 8000. A running process will cause a second preflight to reject
the occupied port. Ctrl+C stops the app. Close active tasks first when possible.
The local server waits up to 30 seconds for connections and in-flight requests
before cancelling outstanding request tasks during shutdown. The database runs
independently.
For development only, use the [two-terminal setup](getting-started.md#development).

After startup verify all of the following.

- `/api/health/ready` reports database and schema ready, including through the
  frontend address. Readiness alone does not verify authentication or a model.
- Real registration/login and conversation writes work. Use a separate synthetic
  acceptance account, and never inspect another account's message contents.
- The real browser renders a streamed answer and preserves it after reload.
  Check tool approval, history, final answer, sources and the task inspector.
- MCP reports the actual negotiated protocol and registered tool count for each
  server. A running process is not proof of successful capability discovery.
- No raw tool protocol appears in assistant text. Test optional provider failures
  with labelled fixtures, and distinguish those checks from a real provider call.
- Both pushed branch SHAs match the intended release, CI is successful, and the
  port owners use the stable checkout. Record only nonsensitive release evidence.

Use [Final regression checklist](final-regression-checklist.md) for full acceptance.
CI runs Python 3.11/3.12/3.14, real PostgreSQL integration tests, dependency audits,
the 80% backend coverage gate, Node 24 frontend checks and a built Chrome test.

## Recovery

Preserve the backup and upgraded database if startup fails. Keep old workers
stopped while diagnosing. Prefer a forward fix; do not blindly downgrade the
schema or restore over a database that has accepted new user writes. Rehearse
restore into a separate database first, then pair the intended schema snapshot
with its compatible code revision. Configuration rollback must preserve current
credentials and explicit origin policies. Do not downgrade the excerpt index in
place after creating overlapping excerpts. Restore the paired code and database
to an isolated instance first, compare counts and preserve new user changes.
