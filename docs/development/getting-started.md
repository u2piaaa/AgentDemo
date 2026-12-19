# Build and run AgentDemo

[Documentation](../README.md) · [Components](../reference/components.md) · [Windows installer](../desktop/architecture.md) · [Remote access](../desktop/remote-access.md)

For persistent accounts on an independently hosted Linux machine, follow
the [server guide](../../deploy/server/README.md). That deployment reads
its own private `server.json` and uses its own database. The following
instructions cover the development checkout and its `backend/.env`.

## Local Setup

**On Windows, use CPython 3.14.11** for development and Chrome checks.
This is the version verified in the installer. It includes the
[Windows socket cleanup fix](https://github.com/python/cpython/pull/161392)
for a connection reset we saw on 3.12.8. See the
[browser checks](testing-strategy.md#built-workspace-in-chrome) for details.

The commands below use PowerShell, [uv](https://docs.astral.sh/uv/getting-started/installation/),
Node 24 LTS (24.15.0 or later in that line) and PostgreSQL 16 with pgvector.
Run them from the checkout root unless noted. The [backend](../../backend/pyproject.toml)
requires Python 3.11 or later. Linux CI tests 3.11, 3.12 and 3.14.
The optional [Fetch server](../../mcp/fetch/pyproject.toml) uses its own
environment and requires Python 3.11.5 or later.

**Updating an existing installation** requires a verified database and
configuration backup before migration. Follow [release operations](../development/release-operations.md).
Never reinitialize the existing cluster or overwrite an existing `.env`.

### First installation

1. Use a local PostgreSQL database named `agent_demo` with a dedicated login.
   Have a database administrator enable `CREATE EXTENSION IF NOT EXISTS vector`
   inside that database. Keep the connection limited to the local host.
2. For a self-contained Windows source installation, place a full PostgreSQL 16
   distribution with pgvector under `.local\postgres\pgsql`. The commands use
   `createuser` and `createdb`, which are absent from the slim client runtime
   in the desktop installer. Only when creating a **new** empty cluster, run the
   following. Choose a strong password at the prompt.
   Skip this block when using an existing database service.

```powershell
$bin = '.\.local\postgres\pgsql\bin'
& "$bin\initdb.exe" -D .local\postgres\data -U cluster_admin -A scram-sha-256 -W --encoding=UTF8 --locale=C
& "$bin\pg_ctl.exe" -D .local\postgres\data -l .local\postgres\postgres.log -w start
& "$bin\createuser.exe" -h 127.0.0.1 -U cluster_admin -P agent
& "$bin\createdb.exe" -h 127.0.0.1 -U cluster_admin --owner=agent agent_demo
& "$bin\psql.exe" -h 127.0.0.1 -U cluster_admin -d agent_demo -c "CREATE EXTENSION IF NOT EXISTS vector"
```

3. Install the locked backend dependencies and create the local settings file
   once. The Windows launcher uses the interpreter in `backend/.venv`. Check
   its version before starting the workspace.

```powershell
cd backend
uv sync --locked --extra dev --python 3.14.11
.\.venv\Scripts\python.exe --version
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
cd ..
```

4. Edit `backend/.env`. Set `DATABASE_URL` to a PostgreSQL asyncpg URL for
   the dedicated application login. Percent-encode reserved characters in
   credentials. Leave model keys empty for local text retrieval. If you are
   skipping MCP, set `MCP_CLIENT_ENABLED=false` to skip discovery of the optional
   Fetch server. To use it on Windows, run
   `uv sync --project mcp/fetch --locked --python 3.14.11` from the root,
   set `MCP_CLIENT_ENABLED=true` and follow [MCP connections](../reference/components.md#mcp-connections).
   Restart the workspace if it was already running.

5. Migrate, build and start from the checkout root.

```powershell
cd backend
uv run --locked --extra dev alembic upgrade head
cd ../frontend
npm ci
npm run build
cd ..
.\Start-AgentDemo.ps1 -Check
.\Start-AgentDemo.ps1
```

For optional local vector search, include `--extra local-memory` alongside
`--extra dev` when syncing the backend and follow the
[encoder setup](../reference/components.md#rag-and-memory). The standard
source setup supports keyword search without the encoder.

### Daily use

When running from source, open [the local workspace](http://127.0.0.1:5173/) and register a local account.
The installed Windows client opens a dedicated workspace automatically for
the current Windows user. Its browser shortcut shares that identity. See
[Desktop access and recovery](../desktop/architecture.md) for details.
The launcher runs one process with two loopback listeners and one scheduler.
Use Ctrl+C to stop the application. Optional `-StartDatabase` starts an existing
cluster in this checkout. `-UseGitHubCli` makes the signed-in CLI credential
available to the current backend process for an explicitly configured GitHub MCP.
On other platforms, run `uv run --locked --extra dev python -m app.local_server`
from `backend` with the built frontend and database ready.

`GET /api/health` checks the process. `GET /api/health/ready` verifies database
access and the expected schema. Neither probe tests a user login or model call.
See [authentication](../reference/authentication.md) for Argon2id, sessions and access
tokens.

### Development

For hot reload, stop the built workspace first. Use two terminals, running
`uv run --locked --extra dev uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`
from `backend` and `npm run dev` from `frontend`. The Vite API proxy defaults to
`http://127.0.0.1:8000`. Set `VITE_API_TARGET` in the ignored `frontend/.env.local`
for an isolated backend. Use separate ports and a separate database per test
worktree. Bind the development service to loopback. Do not expose it publicly.

## Model Configuration

No remote model, hosted endpoint or API key is enabled by default. The Windows
installer includes a local Chinese retrieval encoder. Text import, source search,
extractive replies and the knowledge map work without a generation service.

On Windows, open **模型设置** from the chat model menu, the local browser or the
tray. Each role can inherit the workspace settings, use its own encrypted override
or be disabled. The optional connection check sends a fixed sample only to the
chosen service. Changes take effect on the next start or an explicit reconnect.

For a source or server deployment, start with [backend/.env.example](../../backend/.env.example)
and set just the services you need in the ignored `backend/.env`. Restart the
backend. Keep all credentials on the backend, outside the frontend and Git.
The service sections in the settings page provide blank, copyable templates.

| Role | Address | Model | Key |
| --- | --- | --- | --- |
| Primary chat and summaries | `LLM_BASE_URL` | `LLM_CHAT_MODEL` and optionally `LLM_EXTRA_MODELS` | `LLM_API_KEY` |
| Independent second chat service | `SECONDARY_LLM_BASE_URL` | `SECONDARY_LLM_CHAT_MODEL` and `SECONDARY_LLM_EXTRA_MODELS` | `SECONDARY_LLM_API_KEY` |
| Local inference only | `LOCAL_LLM_BASE_URL` | `LOCAL_LLM_MODELS` | Never sent |
| Optional vectors (1–1536 dimensions) | `EMBEDDING_BASE_URL` | `EMBEDDING_MODEL` | `EMBEDDING_API_KEY` |
| Optional reranking | `RAG_RERANK_URL` | `RAG_RERANK_MODEL` | `RAG_RERANK_API_KEY` |
| Search | `WEB_SEARCH_BASE_URL` | `WEB_SEARCH_PROVIDER` | `WEB_SEARCH_API_KEY` |

Use HTTPS for remote services. Keep any required version path in the base URL.
Choose Chat Completions, Responses or Messages with the matching role's options.
The gateway appends the protocol path unless you choose a full endpoint.
See [connection settings and data flows](../desktop/model-services.md) for
`CHAT_SERVICES`, authentication, vector dimensions and MCP. Reranking requires
`RAG_RERANK_MODE=api` and the complete POST URL. Use JSON arrays of model IDs
for model lists. A keyless primary loopback service requires explicit
`LLM_API_KEY_REQUIRED=false`. The dedicated local route is always keyless.

`GET /api/workspace/models` shows available choices and incomplete roles. Older
`OPENAI_*` settings continue to work when no dedicated fields are defined for
the corresponding role. Any dedicated value, even a blank one, suppresses
legacy inheritance for that role. See [配置说明与迁移](../desktop/model-services.md).

`LLM_REQUEST_TIMEOUT_SECONDS` is the total request deadline, including retries
and backoff. Connections have a separate `LLM_CONNECT_TIMEOUT_SECONDS` bound.
Transient network failures and HTTP 408/429/500/502/503/504 are retried at most
`LLM_MAX_RETRIES` times, honoring bounded `Retry-After` delays. Once response
text has been yielded, the gateway never replays a request. Broken, incomplete,
or provider-error streams fail instead of being saved as complete answers.

Generation is bounded by `LLM_MAX_OUTPUT_TOKENS`. Use
`LLM_OUTPUT_TOKEN_PARAMETER` to select the token-limit field supported by your
compatible provider. `LLM_REASONING_EFFORT` is optional and only sent when set;
when present it replaces the default temperature setting. Configure a value
supported by your chosen model. Token-limit exhaustion is reported as an error.
Embedding requests use bounded batches, retain input order, and validate vector
count, indices, finite values and configured dimensions before database writes.

Default development settings are in `backend/.env.example`. Automated tests and
offline agent evaluations use fakes and do not need real API keys. Paid live
checks are excluded by default even when a local `.env` contains credentials;
run `python -m pytest -m live` explicitly when validating a configured provider.

## Plugin Authoring

Local plugins live under `plugins/<plugin_name>` with a `manifest.json` and a
Python entrypoint. See [Plugin Authoring](../development/plugin-authoring.md) for manifest
fields, supported JSON Schema validation, permissions, confirmation behavior,
safe path rules, output summaries, and plugin test patterns.

AgentDemo v2 also maps local plugins to MCP-compatible schemas and can register
configured external MCP tools through the same executor path.

## MCP Compatibility

AgentDemo can act as an MCP-compatible server for local tools and as an MCP
client for configured external servers. Server mode exposes local tools through
`backend/app/mcp/server.py`; client mode loads configured servers through
`backend/app/mcp/config.py` and `backend/app/mcp/client.py`.

MCP calls never bypass the local tool executor. Tool calls still use argument
validation, confirmation, audit rows, trace IDs, user/task binding, and frontend
timeline events. The default policy is local-only; remote MCP exposure requires
explicit configuration.

MCP resources can be used as runtime context or imported as RAG documents with
`source_type=mcp_resource` and `source_uri` set to the MCP URI. MCP prompts can
be selected by name as runtime context. The frontend shows MCP servers, tools,
resources, prompts, provider labels, and task events.

See [MCP Compatibility](../reference/mcp-compatibility.md) for the full mapping and
security model.

## Tests

Backend:

```powershell
# From the repository root
Set-Location -LiteralPath .\backend
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m pytest --cov=app --cov-fail-under=80
.\.venv\Scripts\python.exe -m ruff check app tests scripts
.\.venv\Scripts\python.exe -m app.evals
.\.venv\Scripts\python.exe -m pip_audit --local --skip-editable
```

The deterministic evaluation suite scores tool routing, confirmation policy,
user-visible protocol safety, citation attribution, and multilingual retrieval.
Its current release gate is 100%; scenarios live in
`backend/app/evals/scenarios.json`.

Frontend:

```powershell
# From the repository root
Set-Location -LiteralPath .\frontend
npm ci
npm test
npm run build
npm audit --audit-level=high
```

After building, follow the [Chrome setup](testing-strategy.md#built-workspace-in-chrome)
to configure a dedicated loopback `TEST_DATABASE_URL` with permission to create
a disposable test database. On Windows, run
`uv run --python 3.14.11 --locked --extra dev python scripts/check_workspace.py`
from `backend`. This requires Chrome and Node 24. See
[verification](../memory-workspace/verification.md).

Lightweight documentation check:

```powershell
# From the repository root
git diff --check
```

See [Testing Strategy](../development/testing-strategy.md) and
[Final Regression Checklist](../development/final-regression-checklist.md) for the full QA
handoff checklist.

See the [2.0 implementation log](../agent/modernization.md),
[Windows acceptance results](../desktop/verification.md) and the earlier
[memory workspace log](../memory-workspace/progress.md).
