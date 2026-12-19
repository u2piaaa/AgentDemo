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

On Windows, use **CPython 3.14.11** for backend tests and
[Chrome checks](#built-workspace-in-chrome) to match the installer.
Run these commands in PowerShell.

```powershell
# From the repository root
Set-Location -LiteralPath .\backend
uv sync --locked --extra dev --python 3.14.11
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

On Linux, CI uses Python 3.11, 3.12 and 3.14. In `backend` it runs
`uv sync --locked --extra dev` against [the backend lock](../../backend/uv.lock).
The Chrome jobs use Linux with Python 3.12. Fetch has a
[separate lock](../../mcp/fetch/uv.lock) and requires Python 3.11.5 or later.
CI audits installed third-party packages and excludes only the editable local
project. Audit network errors fail the gate.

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
The build runs `tsc`, then separate Vite builds for the workspace and guest.
Keep both HTML entries and their assets together. The audit blocks high-severity
dependency findings.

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

Run `npm ci` and `npm run build` from `frontend` first. Set `TEST_DATABASE_URL`
to a dedicated PostgreSQL test database on loopback. Its name must contain `test`,
its URL must have no query overrides, and its login must be able to create
a database and enable pgvector in it. Use a disposable development cluster,
never the regular app login for this purpose. Install Chrome and Node 24.

Browser fixtures and isolated installer profiles go under the primary
checkout's ignored `.local/cleanup/`, segregated by worktree. From the
repository root, run `python -B desktop/cache_paths.py` to locate the current
worktree's directory. See [cache maintenance](../desktop/cache.md) before clearing it.
The test cluster, personal data, retained screenshots and release packages
remain separate.

On Windows, run the independent socket check first, then the browser test.
Both commands use the Python version bundled with the installer.

```powershell
# From the repository root
uv run --no-project --python 3.14.11 python -IB desktop/check_shutdown.py
cd backend
uv run --python 3.14.11 --locked --extra dev python scripts/check_workspace.py
```

On Linux, run `uv run --locked --extra dev python scripts/check_workspace.py`
from `backend` with the CI browser environment.

**Why the Windows version matters.** On CPython 3.12.8, we observed
`WinError 10054` during socket cleanup even when all Chrome assertions passed.
If the peer resets a connection during `shutdown()`, the
[3.12.8 Proactor implementation](https://github.com/python/cpython/blob/v3.12.8/Lib/asyncio/proactor_events.py#L154-L172)
can skip closing the socket and detaching it from the server. This can delay
server shutdown. [CPython 3.14.11](https://github.com/python/cpython/blob/v3.14.11/Lib/asyncio/proactor_events.py#L156-L179)
includes the [upstream fix](https://github.com/python/cpython/pull/161392).
Our [earlier checks](../agent/modernization.md) also recorded successful runs
on 3.12.8, so a single browser pass cannot rule out this cleanup failure.

The browser driver preserves the diagnostics and counts unhandled event-loop
callbacks and Uvicorn errors, including graceful shutdown timeouts. Any such
error fails the run even if every page check printed PASS. The
[driver tests](../../backend/tests/test_browser_checks.py) exercise both paths.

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

To repeat the browser cases with a verified local encoder, include
`--extra local-memory` alongside `--extra dev` in the `uv run` command and pass
`--encoder-dir <path-to-bge-small-zh-v1.5-q8>` after `scripts/check_workspace.py`.
Use the directory containing the installed `model.onnx` and `tokenizer.json`.
The application checks both hashes and runs an embedding before Chrome starts.
The browser receives only an enabled flag. Once the optional packages and model
files are installed, the encoder runs offline. The ordinary CI job works
without these assets. See the
[2.0.1 verification record](../desktop/reliability.md) for boundaries and results.

Windows CI reads the desktop version from [the runtime builder](../../desktop/prepare_runtime.py)
and runs [the socket check](../../desktop/check_shutdown.py) with that version.
Packaging repeats it with the bundled interpreter, which may differ from the
build host's Python. The check injects a reset during shutdown on a real local
socket pair and verifies that the handle closes. This check reproduced the
cleanup failure on 3.12.16.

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
uv run --python 3.14.11 --locked --extra dev python scripts/check_workspace.py --model-port 8091 --model-id Qwen3-1.7B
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
# Windows
uv run --python 3.14.11 --locked --extra dev pytest -q tests/test_repository_layout.py tests/remote tests/test_local_access.py tests/test_remote_tunnel.py tests/test_remote_tunnel_download.py
uv run --python 3.14.11 --locked --extra dev python scripts/check_remote.py
```

Use the ordinary browser run as well as the slow transfer runs. Only the
ordinary local relay delays the first successful join for 10.75 seconds. It
checks that the guest clears the code, waits and submits it once. The settings
fixture simulates a Cloudflare allocation limit and the local OpenSSH state.
Check fresh consent for both SSH options. All managed relay starts stay
blocked in this fixture. Set an absolute `AGENTDEMO_QA_REPORT_DIR` to retain
`remote-tunnl-gg.png`. Keep the clean-install pictures separate from the
previous-version upgrade run.

For an explicitly authorized public check, use an isolated installation,
a new browser context, a synthetic document and the local excerpt model.
Confirm the provider warning and verify the invitation origin, entry and
script before sending a new one-time code. Check private route isolation,
code reuse, two turns, the graph, reload and revocation. Close the relay
immediately and verify the listener and SSH process have exited. Never save
live addresses, codes, cookies or raw public traffic in the report.
See the [observations and limits](../desktop/remote-verification.md#真实公网验证).

On Linux, omit `--python 3.14.11` from both commands to use the environment
prepared above. CI runs `uv run --locked --extra dev python scripts/check_remote.py`
on Linux with Python 3.12.

On Windows, the [3.12.8 socket reset](#built-workspace-in-chrome) also
occurred in the local HTTPS visitor test. All page assertions passed, but the
driver failed the run on the event-loop errors. The same scenarios completed
without those errors on 3.14.11.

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
uv run --python 3.14.11 --locked --extra dev python scripts/check_remote.py --caddy D:\tools\caddy.exe --model-port 8091 --model-id Qwen3-1.7B
```

The optional [Windows connector check](../../backend/scripts/check_connector.py) uses
the [exact pinned executable](../desktop/remote-access.md#下载故障与回退) you have
already obtained. Set `$connector` to its local path and run from `backend/`.

```powershell
uv run --python 3.14.11 --locked --extra dev python -I -B scripts/check_connector.py $connector
```

It checks the hash before launching, reserves an empty origin on loopback
and points address provisioning at a local HTTP test server. Each case
rejects the request before any tunnel can be established. Expect one POST
for each combination of auto or HTTP/2 and 429, 403 or 503. This tests
command arguments, process cleanup and error recognition. It cannot attest
to a public connection. There is no connector download in the check.

[Visitor shutdown tests](../../backend/tests/remote/test_visitor_shutdown.py) exercise
the configured HTTP protocol with an in-memory transport. They cover completed
reads delivered after close, invalid body handling and delivery of a 410 response
on a connection that is still open. Run the Chrome checks separately to exercise
real sockets, relay shutdown and page behavior.

### Slow visitor reload

Use the same isolated database, build and Chrome prerequisites. In `backend/`
run `uv run --python 3.14.11 --locked --extra dev python scripts/check_remote.py --slow-reload`.
The built-in loopback HTTPS relay sends large state replies in 450-byte pieces
at up to 1,800 bytes per second. It serves a real 12,000-character document
and eight long answers. The browser checks the progress bar at 320 px,
absence of private text before completion, authenticated checks, exact restored
content, empty Web Storage, logout and revocation. Run the Caddy command
separately. The throttle belongs to the test relay and is absent from the app.

For the source console, build the frontend and follow the [operator instructions](../desktop/remote-access.md#从源码单独运行访客入口).
For a manual off-machine check, first obtain approval and use only synthetic
data on a dedicated profile. Confirm the welcome screen, spend a new code,
check the original on another browser, close access and confirm the old URL
no longer serves guest data. Never share a personal workspace port.

## Offline delivery report

### Visitor startup on a slow link

Use the [Chrome visitor check](#visitor-checks) prerequisites. After building
both pages with `npm run build`, use the backend directory.

```powershell
python -B scripts/check_remote.py --slow-start
python -B scripts/check_remote.py --slow-start --slow-upload --slow-reload
```

The local HTTPS relay shares one 1,800 byte/s link across the marked page's
GETs for HTML, JavaScript, styles and icon. It sends the actual encoded bytes in
chunks of up to 450 bytes. POST responses and the other visitors stay unthrottled
unless their own checks request a delay. The Caddy example runs separately.
No tunnel, external account or provider key is needed.

The first visitor starts in an empty 320 × 680 Chrome context. The marker
`PASS limited visitor startup` reports cumulative milliseconds from navigation,
including the first paint when available, the time to enter a valid code, local
file import, first answer, citation, graph, follow-up and exit. The code is
replaced before subsequent checks. Repeated icon requests and HTTP framing
may change the browser byte totals. Compare the same browser and network
settings. Never use a single wall-clock sample as a pass condition.

Each ordinary Chrome run also sums gzip level 6 sizes of every JavaScript
resource referenced by the visitor HTML, once per path. The 40 KiB regression
check leaves room above the 22.6 kB reference while catching an accidental
return of the full shared renderer. This check only runs in the verification
script. The app does not reject a visitor based on download speed or bundle size.

The owner UI, development server and unit tests still use React. Exercise the
actual built guest entry for composition, repeated overflowing edits, keyboard
citation focus, code erasure, browser storage, response types and `no-store`.
Inspect both light and dark narrow layouts. See [the comparison](../desktop/remote-verification.md#验证范围和限制).

### Slow visitor uploads

With the same prerequisites as the [visitor checks](#visitor-checks), run
`python -B scripts/check_remote.py --slow-upload` in the backend directory.
This also works with `--slow-reload` or with `--caddy`. The standard run checks
that a repetitive 12,000-character document travels in a gzip request and
restores exactly. The optional check pauses delivery of an acknowledgement to
the UI after the actual HTTP write. It exercises a late reply and a dropped
reply separately. Verify the independent session check, draft, narrow view,
single write and final saved text. The dropped reply is simulated in Chrome.
No real external tunnel is opened. A live relay test must be recorded separately.

The built-in HTTPS test relay also exercises a delayed logout. The host revokes
the session before the relay releases its cookie deletion header. A second tab in
the same Chrome context must receive 401 on restore, display the busy message
without spending a code, then join once after the first tab finishes. Reload the
new session and check that explicit logout removes the cookie. This delay uses
a test-only header intercepted by the local relay. Caddy runs exercise ordinary
logout, retry and cleanup without that simulation.

### Connector download and cancellation

The [visitor check](#visitor-checks) runs in Chrome on the built frontend.
Two local owner windows use the actual API, session checks and service tasks.
The test substitutes a missing connector and an in-memory byte source. The
first transfer reports 25%. Hold its cancellation request in one window,
cancel from the other window and start the second transfer. On releasing the
first request, verify the second identifier, progress at 50%, status notice,
keyboard cancellation and both windows' final state. A 320 px view and the
accessible progress text are checked. The test does not use GitHub or create
an external tunnel. Managed relay starts remain blocked on the Python side.

Run these focused checks from a prepared backend with an isolated PostgreSQL
test database and the environment above.

```powershell
python -B -m pytest -q tests/test_remote_tunnel_download.py tests/test_remote_tunnel.py tests/remote/test_sharing.py tests/test_local_access.py tests/test_project_cache.py
```

Download tests use simulated time, local responses and temporary files. They
cover the initial wait, intermittent writes, data after cancellation, SHA-256
verification, the one-hour cap, short build downloads and unmodified corrupt
cache entries. A live download is a separate, explicit action in the Windows
client. Record only its duration, transfer count, pinned size and digest. Do not
include signed asset URLs or private configuration. Public testing requires an
independent synthetic workspace and separate authorization.

### Windows 2.1.6

Use `AGENTDEMO_QA_PICTURES` for `desktop/verify_release.py --browser` and
`AGENTDEMO_QA_REPORT_DIR` separately for `backend/scripts/check_remote.py`.
The browser fixture intercepts the managed connectors' local commands. It
selects HTTP/2, simulates a 429, requires fresh consent for each SSH provider,
then models a missing and restored OpenSSH feature. The Python test server
supplies the synthetic download and rejects every start except its own loopback relay.
Chrome checks the 320 px welcome screen in both themes while scripts are
delayed, verifies gzip on scripts and checks the 12,000-character document
through submission, a compact update and a complete reload. A second tab
changes the document while a question is in flight. The test checks for a
409 response, the preserved draft and no automatic resubmission. A second
answer reuses the first completed turn, and reloading recovers both.
Keep the screenshots from the optional slow run separate. To include the
progress bar in the offline report, point `AGENTDEMO_QA_PACED_DIR` at its
screenshot directory when running `frontend/qa/reliability-report.mjs`.
No public tunnel is started. For previous galleries use the [2.1.3 checkout](https://github.com/u2piaaa/AgentDemo/tree/4492c61075bbd6404aa869f437430acb4a609017) or the [2.1.2 checkout](https://github.com/u2piaaa/AgentDemo/tree/b61cd33982198d4b69ad0f32baaffbbf193b6cd8).

To reproduce the long conversation case, run
`python -m pytest -q tests/remote/test_guest.py -k 'large_history or history_hints'`
from the backend directory. The fixture keeps the conversation within the
last 12 turns, uses three long Chinese passages with the same ticket, and
compares the body sizes with and without history hints. It also checks
rollover, a full reload, malformed headers and clearing before reusing a
request id. The fake clock window is reset after ten questions in this test
only. Real rate limits stay enabled.

The optional [public check](../desktop/remote-verification.md#真实公网验证) is
separate. Only after permission from the owner, use synthetic data in a fresh
isolated directory, a new browser profile and local excerpts. Do not forward
the personal UI, API or database. Test one provider at a time and stop it
afterwards. Check the owned process, listener, permissions and revoked browser
session. Never save live addresses, codes, cookies, credentials or request logs
in Git. The [localhost.run tests](../../backend/tests/remote/test_localhost_run.py) and [tunnl.gg tests](../../backend/tests/remote/test_tunnl_gg.py)
use test processes, synthetic events and local system checks without a relay.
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
