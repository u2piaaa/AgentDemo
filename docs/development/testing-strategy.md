# Testing Strategy

This project should stay testable without real model API keys. Prefer fakes for
runtime, RAG, tool execution, and route-level ownership checks, then reserve live
model checks for explicitly skipped opt-in tests.

## Backend Tests

Default pytest runs ignore the contributor's `backend/.env` and inherited app
settings. Use a dedicated `TEST_DATABASE_URL` for integration. Without it,
the default app connection points to an unused loopback port. Tests with
explicit template files and the separately selected `-m live` suite keep their
own configuration. No live model or tunnel is part of CI.

Run all backend tests from the backend directory:

```powershell
# From the repository root
Set-Location -LiteralPath .\backend
uv sync --locked --extra dev --python 3.12
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m pytest --cov=app --cov-report=term-missing --cov-fail-under=80
.\.venv\Scripts\python.exe -m ruff check app tests scripts
.\.venv\Scripts\python.exe -m app.evals
.\.venv\Scripts\python.exe -m pip_audit --local --skip-editable
```

Coverage monitors threads and greenlets so SQLAlchemy async queries remain
visible after switching execution contexts. Use the project configuration in
`backend/pyproject.toml`. Do not compare those figures directly with earlier
thread-only measurements. The minimum coverage gate remains 80%.

CI installs from `backend/uv.lock` with `--locked` and checks Python 3.11,
3.12 and 3.14. The lockfile includes the development extra; CI audits installed
third-party packages and excludes only this editable local project. Audit
network errors fail the gate rather than reporting a clean result.

Useful targeted suites:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_access_token_middleware.py tests/test_tool_routes.py tests/test_task_routes.py
.\.venv\Scripts\python.exe -m pytest tests/test_plugin_registry.py tests/test_tool_executor.py tests/test_read_file_plugin.py
.\.venv\Scripts\python.exe -m pytest tests/test_agent_runtime.py tests/test_model_gateway.py tests/test_model_transport.py
.\.venv\Scripts\python.exe -m pytest tests/test_rag.py tests/test_memory_routes.py
.\.venv\Scripts\python.exe -m pytest tests/test_task_scheduler.py tests/test_agent_task_runner.py tests/test_task_routes.py tests/test_task_schedules.py tests/test_task_schedule_routes.py
```

Backend coverage priorities:

- Auth middleware accepts configured bearer tokens and rejects missing or bad
  tokens.
- User-owned routes reject cross-user conversations, tasks, and memory
  summaries.
- Task status transitions reject invalid moves and terminal-state changes.
- Startup recovery preserves live leases, re-queues abandoned work with attempts
  remaining, and marks exhausted work as `stale`.
- Background agent tasks persist progress/results, renew leases and heartbeats,
  apply bounded retry backoff, bind tool audits to task ids,
  cancel cleanly, and fail safely when interactive confirmation is required.
- Plugin manifests load, disabled tools stay unavailable, and invalid manifests
  do not break registry loading.
- Tool executor validates arguments, enforces confirmation, caps output, records
  audit summaries, and returns stable error shapes.
- Agent runtime emits SSE events in order, persists trace metadata, uses recent
  history, confirms blocked tools through the continuation stream, generates
  memory summaries for long conversations, and includes memory summaries, tool
  observations, and RAG citations in model context.
- RAG search works with vector results, keyword fallback, and conversation
  document prioritization.

## Frontend Tests And Build

Run the production build from the frontend directory:

```powershell
# From the repository root
Set-Location -LiteralPath .\frontend
npm ci
npm test
npm run build
npm audit --audit-level=high
```

Use Node 24 LTS (24.15.0 or later in that line). Vitest covers SSE parsing and premature EOF,
persisted runtime traces, stale stream cancellation, reading position, responsive
modal controls, Markdown safety, clipboard recovery, task helpers and schedules.
The build runs `tsc` and `vite build`; the audit blocks high-severity dependency
findings.

For local manual checks:

```powershell
# From the repository root
Set-Location -LiteralPath .\frontend
npm run dev
```

Open `http://127.0.0.1:5173` while the backend is running on port 8000.
Confirm the owning processes and worktrees, since a branch update does not
replace an already-running server. See [Release operations](release-operations.md).

## Built workspace in Chrome

Run `npm ci` and `npm run build` from `frontend` first. The Python 3.12 CI job
and local Windows checks use the same harness. Set `TEST_DATABASE_URL` to a
dedicated PostgreSQL test database on loopback. Its name must contain `test`,
its URL must have no query overrides, and its login must be able to create
a database and enable pgvector in it. Use a disposable development cluster,
never the regular app login for this purpose. Install Chrome and Node 24.

Browser fixtures and isolated installer profiles go under the primary
checkout's ignored `.local/cleanup/`, segregated by worktree. From the
repository root, run `python -B desktop/cache_paths.py` to locate the current
worktree's directory. See [cache maintenance](../desktop/cache.md) before clearing it.
The test cluster, personal data, retained screenshots and release packages
remain separate.

```powershell
cd backend
uv run --locked --extra dev python scripts/check_workspace.py
```

For Windows, use the same CPython 3.14.11 as the installer. We also ran
3.12.8 locally. Closing Chrome on that interpreter can interrupt socket cleanup
after all page assertions have completed. The [3.12 event loop](https://github.com/python/cpython/blob/3.12/Lib/asyncio/proactor_events.py)
does not handle connection loss at that point in the same way as the
[3.14 event loop](https://github.com/python/cpython/blob/3.14/Lib/asyncio/proactor_events.py).
The browser driver counts uncaught loop callbacks and Uvicorn server errors,
including graceful shutdown timeouts. It preserves their diagnostics and
fails even if every browser case printed PASS. Reproduce a reset independently
on Windows with `python -IB desktop/check_shutdown.py` from the repository root.

```powershell
# From backend on Windows
uv run --python 3.14.11 --locked --extra dev python scripts/check_workspace.py
```

The driver creates and migrates a fresh randomly named database, serves the
built UI and API together, then drops only that database. A local model fixture
and a stdio MCP fixture keep the input/output deterministic. Chrome verifies
the actual request sequence, cross-space exclusion, citations, comparison and
branching, archives, JSONL review, explicitly reconnecting a shared document
from two space exports, round-trip export, reload and mobile tool approval. See
[workspace verification](../memory-workspace/verification.md) for the additional
restart, directory, transfer and local inference checks.

The 2.0.1 cases delay the first history load, a conversation fork, a deletion
and delivery of a real, completed chat stream while another window asks for
approval. That last case releases the response once the second view has a
durable pending tool and checks the approval ID in both views. Each case
releases its request on failure. Keyboard dismissal
must leave the task unscheduled. No message may be sent during draft recovery.
The fixture also checks neighboring ticket IDs, a longer ticket crossing the 900-character
boundary, a comparison with one missing
ID, a memory correction across two spaces, a question about tool availability,
a failed Fetch after search, and the same empty page fetched directly. Only the
response with an actual snippet may create a searchable episode.

To repeat the browser cases with a verified local encoder, add
`--encoder-dir <path-to-bge-small-zh-v1.5-q8>` to the command above. Use
the directory containing the installed `model.onnx` and `tokenizer.json`.
The application checks both hashes and runs an embedding before Chrome starts.
The browser receives only an enabled flag. This option requires no download
or remote API. The ordinary CI job works without these assets. See the
[2.0.1 verification record](../desktop/reliability.md) for boundaries and results.

On Windows the build includes CPython 3.14.11. The build host's interpreter can
differ. CI reads the desktop pin from `desktop/prepare_runtime.py` and runs
`desktop/check_shutdown.py` on Windows with that version. The packaging command
runs it again with the actual bundled interpreter. The test injects a socket
reset at transport shutdown on a real local socket pair and checks that the
handle is closed. The same test reproduced the cleanup failure on 3.12.16.

The reload check only proceeds when the second approval has a durable ID.
After the reload it checks that same ID, tool arguments and call counts. For
MCP, the browser deliberately holds the first status GET while checking the
loading indicator and absence of refresh controls. It releases that request,
waits for an actionable button, then holds the status GET triggered by a
successful refresh POST. It opens the resource directory before the response
arrives and verifies the same entry and expanded state afterwards. Each gate
is released even on assertion failure. The application uses the real server
and the test keeps its original timeout. Separately,
`tests/test_mcp_http_contract.py` runs the official SDK over a local TCP
socket in JSON and SSE modes, with tools, resources and prompts. No provider
account or network service is required.

### Optional local model in the real browser

The same script accepts a local port and an uncredentialed Chat Completions
model ID. It runs the two-step MCP workflow with real inference. The service
must support native tool calls. This check does not change the workspace's
normal provider settings. The model receives a synthetic meeting request,
tool definitions and synthetic observations. No personal database is used.

On the test machine a separately verified
[llama.cpp CPU build](https://github.com/ggml-org/llama.cpp/releases/tag/b13304)
ran [Qwen3 1.7B Q8_0](https://huggingface.co/Qwen/Qwen3-1.7B-GGUF/tree/90862c4b9d2787eaed51d12237eafdfe7c5f6077).
The server and model are separate test prerequisites. Neither is bundled.
With these files already verified, the corresponding commands in two terminals are

```powershell
llama-server.exe --host 127.0.0.1 --port 8091 --no-webui --jinja --reasoning off --no-reasoning-preserve --threads 5 --threads-batch 6 -ngl 0 -c 8192 -np 1 --seed 42 --temp 0 -m Qwen3-1.7B-Q8_0.gguf -a Qwen3-1.7B
```

```powershell
cd backend
uv run --locked --extra dev python scripts/check_workspace.py --model-port 8091 --model-id Qwen3-1.7B
```

A successful run validates tool selection, the first approval before any data
read, the second request using the returned room name, a reload before
confirmation, exactly two distinct reads and a saved answer matching both facts.
This case is an interoperability check. It does not measure general model quality.
Stop the test model process when finished.

To check automatic local access and window reuse on a real desktop, use the
[interactive Windows check](../desktop/architecture.md#验证双击打开和退出) after
the installer or upgrade test has ended. GitHub Actions checks the optional
PowerShell and Node report scripts for syntax. The full Windows browser and
package evidence requires the corresponding local release.

## Visitor checks

First run `python -B scripts/check_docs.py` at the repository root. Build
the frontend with the locked dependencies as above. Run the following from
`backend/` with a disposable, migrated PostgreSQL test database and the same
Chrome setup as for the workspace check. The database account must be able to
create a scratch database. OpenSSL is required to issue a one-day test certificate.

```powershell
uv run --locked --extra dev pytest -q tests/test_repository_layout.py tests/remote tests/test_local_access.py tests/test_remote_tunnel.py tests/test_remote_tunnel_download.py
uv run --locked --extra dev python scripts/check_remote.py
```

On Windows, use the installer interpreter for the Chrome check. The
3.12.8 Proactor reset described above also occurred on the HTTPS visitor
flow. Page assertions passed, then the background-error guard correctly
failed the run. The same scenarios completed with no loop failures on 3.14.11.

```powershell
uv run --python 3.14.11 --locked --extra dev python scripts/check_remote.py
```

Both the owner and relay preserve the active Uvicorn error handler. Constructing
a second server with Uvicorn's default logging configuration used to remove
the handler, leaving a possible error visible on stderr but missing from the
test count. The regression creates both configurations and injects a failure
at each stage. An event-loop or server error still fails the run.

The default run starts a temporary HTTPS proxy, verifies the pinned local
certificate in Chrome, uses synthetic model responses and never starts
a public tunnel. It checks owner-only controls, refresh and closure of a second
owner window, two separate visitors, one-use grants, custom ports, text import,
citations, relationship follow-ups, revocation, locking and mobile layouts.
It also holds a sign-out request in flight, checks that the document and chat
are already hidden, returns an HTML 502 response and exercises both a successful
retry and a separate visitor reloading the same tab after a failed sign-out.
The browser targets `visit.example.test` on loopback. The owner identity store
is a fixture here. The Windows installer test checks the real Windows identity,
a dedicated visitor socket, cookie issuance and rejection of private routes
from the installed UI on the upgrade pass.

Two optional switches run the same browser flow against a trusted local Caddy
executable and a loopback Chat Completions model. They work independently.
The Caddy check validates the [example](../../examples/remote/Caddyfile.example),
substitutes a local name and ports, binds only to 127.0.0.1 and disables automatic
certificate management and the admin port. It does not change DNS or install a root
certificate. Use a separate trusted model process as shown in the preceding section.

```powershell
uv run --locked --extra dev python scripts/check_remote.py --caddy D:\tools\caddy.exe --model-port 8091 --model-id Qwen3-1.7B
```

For the source console, build the frontend and follow the [operator instructions](../desktop/remote-access.md#从源码单独运行访客入口).
For a manual off-machine check, first obtain approval and use only synthetic
data on a dedicated profile. Confirm the welcome screen, spend a new code,
check the original on another browser, close access and confirm the old URL
no longer serves guest data. Never share a personal workspace port.

## Offline delivery report

### Windows 2.1.0

Use `AGENTDEMO_QA_PICTURES` for `desktop/verify_release.py --browser` and
`AGENTDEMO_QA_REPORT_DIR` separately for `backend/scripts/check_remote.py`.
Use directories with synthetic data under the [cleanup root](../desktop/cache.md).
Keep final packages and reports in a separate ignored release directory.
From the checked-out release commit, provide the corresponding directories
as positional arguments. The examples below use PowerShell variables.

```powershell
node frontend/qa/desktop-guide.mjs $release $installerPictures $visitorPictures
node frontend/qa/reliability-report.mjs $release $visitorPictures $testRun $stableRun
```

For a local preview omit both run IDs. For delivery supply both verified
GitHub Actions run IDs in branch order. The generators check the installer
digest and release commit, embedded images, guide navigation and the
[release record](../desktop/remote-verification.md) in offline Chrome.
They verify accessibility and overflow down to a width of 320 pixels.

### Archived Windows 2.0.1

The commands below use the [2.0.1 checkout](https://github.com/u2piaaa/AgentDemo/tree/5d4b8db8a2ae992aa961a2047cd819e7f4b14bf2).

Use the verified installer and its SHA-256 sidecar in an ignored release directory.
Keep dedicated captures for the workspace, the local model and the installer.
Point `AGENTDEMO_QA_REPORT_DIR` to a separate empty directory for each browser run
above. For `desktop/verify_release.py --browser`, set `AGENTDEMO_QA_PICTURES`
instead. Use synthetic input only. The scripts read an explicit list of images.
Generate the guide first from the release commit, after building the web client.

```powershell
node frontend/qa/desktop-guide.mjs .local/releases .local/evidence/installer
node frontend/qa/reliability-report.mjs .local/releases .local/evidence/workspace .local/evidence/qwen
```

The second command accepts two further arguments, the numeric GitHub Actions
run IDs for `test` and `run` in that order. Only include them after confirming
that both runs passed on the release commit. The report reads the
[versioned verification record](../desktop/reliability.md) and checks the package
against the installation record, sidecar and illustrated guide. It opens 13 images, follows the
navigation and guide links and checks accessibility and overflow in offline
Chrome at widths of 1366, 375 and 320 pixels. The guide contains ten images and
has its own checks. Keep generated HTML, QA captures and installers out of Git.
Use the [cleanup directory](../desktop/cache.md) for throwaway runs.

### Archived Windows 2.0.0

The original report builder below requires the exact 2.0.0 installer referenced
by that report. Use the corresponding release checkout when regenerating its
illustrated copy.

Open the checked-in [2.0 report](../AgentDemo-2.0-交付报告.html) locally to replay
the anonymized examples. After `npm ci` in `frontend`, run the source check
from the repository root with Chrome and Node 24.

```powershell
node frontend/qa/delivery-report.mjs
```

For local release evidence, set `AGENTDEMO_QA_REPORT_DIR` to an empty ignored
directory before running both browser suites above, including the local Qwen
case. Use the installer suite with `-CheckBrowser` for synthetic knowledge and
settings images. Run the Windows settings test with a new empty evidence folder to render
the WPF forms with synthetic values. The four arguments to the report builder are
the verified release directory, browser evidence, installer evidence and native
settings evidence. An optional fifth directory receives three layout previews.

```powershell
.\desktop\Checks\bin\Release\net48\win-x64\AgentDemo.Checks.exe --service-ui .local/native-evidence
node frontend/qa/delivery-report.mjs .local/releases .local/browser-evidence .local/desktop-qa .local/native-evidence
```

The builder checks the installer digest against the release record and sidecar,
embeds only named QA captures and includes the implementation and verification
notes as offline appendices. Each release must have its own verified digest and
evidence. A fresh build can have a different digest. Never substitute personal
screenshots or commit the generated output. Both checks disable networking,
replay all nine steps, inspect service disclosures and metrics, and run
accessibility checks at 1366, 390 and 320 CSS pixels.

## Fake Model Strategy

Most tests should not call external models.

Use the existing patterns:

- Inject a fake gateway with `route()` and `stream_reply()` into `AgentRuntime`.
  Add `summarize_messages()` when testing memory refresh behavior.
- Inject a fake RAG service with `search()`.
- Use fake sessions that implement only the async methods the unit under test
  needs.
- Monkey-patch `_embed_or_empty()` in RAG tests to force vector or keyword paths.
- Use HTTPX `MockTransport` and fragmented byte streams for gateway retry,
  deadline, cancellation, SSE and embedding validation checks. These exercise
  the real HTTP client path without provider credentials or network access.

`tests/test_agent_runtime_live.py::test_agent_runtime_streams_live_reply` is the
opt-in live test. Pytest excludes the `live` marker by default, including on
machines whose `.env` contains credentials. Run it explicitly when needed:

```powershell
.\.venv\Scripts\python.exe -m pytest -m live
```

It skips when the primary chat service is incomplete. The public template enables no
model API. Select this live test only when you intend to contact your configured service.
To check a local model in an isolated environment, use the loopback endpoint and
name of your running server, set `LLM_API_KEY_REQUIRED=false` without an API key
and leave other providers unset. The test checks for a completed stream, a valid
conversation identifier, and agreement between the emitted tokens and the
assistant message submitted to the test session.

## Scenario-Based Agent Evaluations

`python -m app.evals` runs deterministic scenarios without a database, network,
or provider credentials. The checked-in suite covers:

- current-information versus persona-style search intent;
- local file, direct URL, and GitHub repository routing;
- confirmation policy for network fetches;
- removal of raw model tool-protocol markup;
- citation title and source URL preservation in model context;
- English and Chinese keyword extraction for embedding outages.

The command returns a non-zero exit code when its aggregate score falls below
the suite's `minimum_score`. The normal pytest suite executes the same gate, so
the release check cannot accidentally omit it.

## No Real API Key Requirement

Default CI and local QA should pass with empty model API keys:

- Runtime tests use fake gateways.
- RAG fallback tests can force empty embeddings.
- Live model tests must remain excluded unless they are intentionally selected.
- Keep mandatory tests independent of any hosted model provider or external account.

If a feature needs an external integration test, mark it clearly as live or
integration-only and skip it when the required environment variable is unset.

## Database Strategy

Route and service tests use lightweight fakes for many ownership checks. Durable
approval tests additionally use real PostgreSQL row locks, JSONB matching and
separate sessions to verify restart persistence, owner binding, expiry,
confirmation/cancellation races and rejection of replay. CI runs migrations
and these integration tests on PostgreSQL 16 with pgvector for every Python
version. Model calls remain offline.

To include database tests locally, explicitly set `TEST_DATABASE_URL` to a
dedicated migrated test database. Without it, only integration tests skip.
The fixtures create unique synthetic users and remove only their own rows.

```powershell
$env:TEST_DATABASE_URL = 'postgresql+asyncpg://agent:agent@localhost:5432/agent_test'
$env:DATABASE_URL = $env:TEST_DATABASE_URL
uv run --locked --extra dev alembic upgrade head
uv run --locked --extra dev pytest tests/test_tool_approvals.py tests/test_runtime_limits.py tests/test_context_budget.py -q
```

Browser acceptance for confirmation changes must include: wait for Confirm,
reload, restart the backend, confirm and inspect the final answer/tool history;
create a second approval, cancel, reload and verify it stays cancelled. Check
the composer and Runtime inspector at a mobile viewport as well.

Before release-style verification:

```powershell
# From the repository root
Set-Location -LiteralPath .\backend
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m pytest
```

Schema changes should include Alembic migrations and focused tests for route or
service behavior that depends on the new fields.

## Documentation Checks

For documentation-only changes, at minimum run:

```powershell
# From the repository root
git diff --check
```

When README commands or setup guidance changes, also sanity-check the relevant
command names against `backend/pyproject.toml`, `backend/.env.example`, and
`frontend/package.json`.

## Release Gate

The commands in this document form the release gate: Ruff, the complete backend
suite with at least 80% coverage, the 100% offline agent-evaluation gate,
frontend unit tests, production build, and a high-severity dependency audit must
all pass before merging `test` into `run`. Repository visibility is an external
release check and should remain public.
