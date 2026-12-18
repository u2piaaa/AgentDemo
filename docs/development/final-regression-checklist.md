# Final Regression Checklist

Use this checklist before merging tested work into `run` and pushing release
branches. Record command results in the handoff notes.

## Branch And Status

- Confirm development happened on the intended feature branch or worktree.
- Confirm `test` contains the integrated feature set being released.
- Confirm `run` is not modified until final merge verification is complete.
- Run:

```powershell
git status --short --branch
git log -1 --oneline
```

Expected: clean or intentionally documented local changes only.

## Backend

Stop workers that use the database, back it up, and verify its current migration
before upgrading. Use a separate disposable database for integration tests; never
point `TEST_DATABASE_URL` at the user's normal database. See
[Release operations](release-operations.md) for the safe upgrade sequence.

```powershell
# From the repository root
Set-Location -LiteralPath .\backend
.\.venv\Scripts\alembic.exe upgrade head
```

Run backend tests:

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m pytest --cov=app --cov-report=term-missing --cov-fail-under=80
.\.venv\Scripts\python.exe -m ruff check app tests scripts
.\.venv\Scripts\python.exe -m app.evals
```

Minimum targeted fallback if time is tight:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_access_token_middleware.py tests/test_tool_routes.py tests/test_task_routes.py tests/test_plugin_registry.py tests/test_tool_executor.py tests/test_agent_runtime.py tests/test_rag.py tests/test_memory_routes.py tests/test_mcp_security.py tests/test_mcp_tooling.py
```

Expected: tests pass and the offline agent evaluation score is 100%. Live model
tests are excluded by default; run `python -m pytest -m live` only when an
explicit check against a configured model is needed. A loopback model works too.

## Frontend

With Node 24 LTS (24.15.0 or later in that line), install from lockfile and build:

```powershell
# From the repository root
Set-Location -LiteralPath .\frontend
npm ci
npm test
npm run build
```

Run audit and record the current result:

```powershell
npm audit --audit-level=high
```

Expected: unit tests and build pass, and the audit has no high-severity findings.

## Git Hygiene

Run from repository root:

```powershell
# From the repository root
git diff --check
git status --short
git status --ignored --short
```

Review `.gitignore` still excludes:

- `.env`
- `.venv/`
- `.local/`
- `downloads/`
- `node_modules/`
- `dist/`
- logs and Python cache/build outputs

## Sensitive File Check

Before pushing, inspect tracked files and pending changes for obvious secrets or
runtime data:

```powershell
git ls-files | Select-String -Pattern '\.env$|\.local|downloads|node_modules|dist|\.venv|\.log$'
git diff --cached --name-only
git diff --cached --check
git diff --cached | Select-String -Pattern 'api[_-]?key|secret|token|password|BEGIN (RSA|OPENSSH|PRIVATE) KEY' -CaseSensitive:$false
```

Expected: no tracked runtime data, downloaded binaries, dependency folders,
logs, build outputs, private keys, or real credentials. Example env files may
contain empty placeholders only.

## Manual Acceptance

With backend and frontend running:

1. Open `http://127.0.0.1:5173`.
2. Register or log in with a local account and access token as configured.
3. Start a new chat and verify streaming tokens appear.
4. Ask a normal question and verify no tool is required.
5. Ask to read or summarize `README.md` and verify `plan`, `tool_call`,
   `tool_result`, and final answer are shown.
6. Upload a TXT or Markdown document and verify citations appear when asking
   about its content. Temporarily disable embeddings and verify a Chinese query
   can still retrieve a matching Chinese document through keyword fallback.
7. Launch a background agent task from the composer and verify queued/running
   progress, persisted events, result text, and task-bound tool audit data.
8. Cancel a running background task and verify it becomes `cancelled` with a
   completion timestamp.
9. In the isolated test database, verify worker recovery preserves live leases,
   fences stale completions and blocks replay after uncertain tool side effects.
   Only tasks that are safe to retry may be requeued within their attempt budget.
10. Create one-time, interval, and daily schedules; verify timezone-aware next
    runs, pause/resume, immediate run, deterministic occurrence idempotency, and
    skipped catch-up bursts.
11. Force a transient provider failure and verify the task shows attempt count
    and next retry while another task can use the released concurrency slot.
12. Confirm a tool requiring confirmation is shown as blocked, then approve it
    and verify a continuation stream runs the tool and writes a follow-up
    assistant response.
13. Continue a long conversation past the configured memory window and verify an
    active memory summary is generated or updated when model credentials are
    configured. Without credentials, verify chat still succeeds and memory
    refresh is skipped.
14. Verify no MCP config still leaves normal chat, RAG, tasks, and local tools
    working.
15. Verify the MCP server adapter lists `read_file`, `list_dir`, and
    `search_files`.
16. Verify MCP `read_file` cannot read outside the workspace.
17. Verify a fake MCP tool appears in the tool list, can be planned by runtime,
    writes a tool-call audit, and writes task metadata events.
18. Verify MCP resource import creates a `mcp_resource` knowledge document and
    citations show the MCP `source_uri`.
19. Verify the frontend MCP panel handles empty, connected, and error states
    without breaking chat.
20. Stop generation, switch conversations during streaming and verify late output
    cannot overwrite the selected conversation. Scroll up during a long answer
    and check **回到底部**; refresh a pending confirmation before resolving it.
21. Check both themes and desktop, phone and landscape layouts. Open **运行详情** and
    the sidebar with a keyboard, cycle focus, dismiss with Escape and verify the
    composer and schedule controls remain reachable.
22. Verify real register/login/logout writes and session-expiry recovery, readiness
    with the required schema, and preservation of sign-in during a temporary outage.

## Personal memory workspace

- [ ] Verify `0015_workspace_memory` with `alembic current` and `alembic check`.
      Restore the backup into a separate database and compare original counts.
- [ ] Run the [built Chrome check](testing-strategy.md#built-workspace-in-chrome)
      with a dedicated test login. Inspect the actual payloads using only
      synthetic input and local model fixtures.
- [ ] Check one space, multiple spaces, explicitly selected items and no memory.
      Test manual exclusions, duplicate imports, initial/current editions and a
      stale edit. Check that citations reopen the correct edition.
- [ ] Confirm that a pending tool request survives backend restart. Resolve it
      once, inspect the audit record and final answer, then cancel a different
      request and reload. Repeat in dark mode on a narrow viewport.
- [ ] Review a transcript locally, preview and import selected archives,
      continue from a non-primary answer and verify the original is unchanged.
- [ ] Edit a preference and a summary, remove an attachment, and exercise
      JSON export, preview, import and duplicate detection in another account.
- [ ] Check the explicit limits and evidence in [the workspace acceptance
      record](../memory-workspace/verification.md) before releasing.

## Interactive tools and service settings

- [ ] Test the native settings window in a temporary profile. Change a destination,
      cancel and reopen. Check that no previous secret is shown or sent to the new service.
- [ ] Use a two-step tool request with a real intermediate value and reload
      before the second approval. Verify two distinct audited actions, the final
      answer, the step limit and rejection of duplicate approvals.
- [ ] Review original search terms, distinguish read pages from snippets,
      stop pending page reads and inspect persisted web and document citations.
- [ ] Check [upgrades from the previous installer](../desktop/architecture.md#复现跨版本安装)
      before deploying. Verify the packaged version independently of Git.
- [ ] Link the process and results from the project HTML. Check the
      [offline report](testing-strategy.md#offline-delivery-report) with synthetic data.

## Release Notes To Record

- Exact backend and frontend test counts and coverage.
- Migration head and real background-task smoke results.
- GitHub repository visibility and pushed `test` / `run` commit ids.
- Browser viewport, console, and overflow checks.
