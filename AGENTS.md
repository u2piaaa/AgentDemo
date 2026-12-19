# Project Workflow

- Use Git to manage this project.
- Use `test` as the development branch for any requested code changes.
- Use `run` as the running/stable branch.
- Run the relevant local checks, commit and push `test` to the user's GitHub repository, then follow the [GitHub Actions checks](#github-actions-on-every-iteration) before merging into `run`. Push and verify `run` as well.
- The GitHub repository for this project should be public.
- Do not commit local runtime data, downloaded binaries, secrets, virtual environments, dependency folders, logs, or build outputs.

# Coordinating Continuous Improvements

- For continuous testing and improvement, use multiple subagents. Give each a distinct product area, regression cases, and clear file ownership. Keep isolated test data and logs for each workstream. Coordinate any edits to shared code.
- The lead coordinates the work, reviews the changes together, verifies interactions in the built product, and owns Git, CI, release checks, and the delivery record. Record what each workstream found, what was fixed and which limitations remain.

# GitHub Actions On Every Iteration

- At the start of every iteration, including documentation-only changes, check the latest GitHub Actions results on `test` and `run`. Investigate any unresolved failures.
- After each push to `test` or `run`, track [Quality](.github/workflows/quality.yml) and any other required checks for the exact branch and commit SHA. Wait for `test` to pass before merging into `run`. After pushing `run`, verify its own checks before declaring delivery complete, even if both branches point to the same commit.
- For a failure on either branch, inspect the failed job, step and logs. Reproduce the issue where feasible. Fix it on `test`, add a regression test when appropriate, rerun local checks and push the fix through the same workflow. Retry a job only after diagnosing a transient failure. Never weaken checks to get a pass.
- Include commit SHAs, run links, results and any failure causes and fixes in the handoff. Missing, cancelled or pending checks do not count as passes. If an external blocker prevents verification, report it and identify the remaining check.

# Disposable Files

- Keep disposable project downloads, intermediate Windows runtimes, temporary checks and development caches under the primary checkout's ignored `.local/cleanup/`. Run `python -B desktop/cache_paths.py` from the project root to find this worktree's directory. Use `--root` for the shared folder or `--summary` for read-only counts across worktrees. Use process-scoped cache and temporary-directory settings for ad hoc checks.
- On Windows, pass `-o "cache_dir=$testCache"` directly to pytest. A path in `PYTEST_ADDOPTS` must preserve spaces and path separators. See the [PowerShell example](docs/desktop/cache.md#windows-临时测试).
- At handoff, put verified disposable leftovers from this project under that single cleanup root. Preserve their worktree and relative paths when moving existing files. Do not delete a user's accumulated caches or schedule a cleanup. Leave manual deletion to the user. Keep a local inventory outside the cleanup folder, listing any checks still using it. Never move active files, tracked files, unverified contents, or links to other locations.
- Keep real profiles, personal data, credentials, backups, installed models, working environments, retained evidence and release packages outside this folder. Do not move shared toolchains or system-wide caches. Do not clear caches during builds or tests. See [cache maintenance](docs/desktop/cache.md).

# Process And Delivery Documentation

- With each product change, update versioned project documentation in the same development branch. Record the starting behavior, user goal, evidence, major decisions and tradeoffs, implementation milestones, and any changes of direction.
- Document the delivered user workflow, changed configuration and defaults, third-party data flows, migration or rollback steps, and remaining limitations. Link the relevant process and verification notes from the project introduction HTML.
- Keep a reproducible verification record. Distinguish automated checks, local mock services, real browser or desktop observations, and external services actually used. Record tested versions, results, failures and fixes. Do not claim untested capabilities or unpublished provider internals.
- Before handoff, make the user-facing report and entry points easy to find. Keep private data, credentials, raw logs, runtime screenshots, and installation packages out of Git. Use synthetic examples for demonstrations.

# Worktree And Release Rules

- Confirm `git worktree list`, the current branch, and `git status --short --branch` before changing files. This repo commonly has separate worktrees for `test`, `run`, integration, and feature branches.
- Make normal fixes in the `test` worktree and follow the GitHub Actions checks above when promoting them to `run`.
- For large refactors or handoff prompts, create or use an isolated feature branch from the latest verified baseline and do not merge into `run` until the user asks or acceptance checks pass.
- Branch state and live serving state can diverge. When the user says a bug still exists, verify which worktree and process are actually serving ports `8000` and `5173` before assuming the code change failed.

# Remote Access Checks

- Keep personal API, development and database ports on loopback. Sharing is disabled on startup. Publish only the dedicated visitor listener through a confirmed tunnel, never the personal workspace.
- Test remote changes with `backend/scripts/check_remote.py` and the [isolated installer](docs/desktop/architecture.md#验证与恢复). Exercise the visitor and owner separately, including stale tabs, rotation, expiry, locking and shutdown. Use synthetic data and loopback relays for routine tests. Obtain explicit approval for any live Internet tunnel and close it after testing.
- For repository moves, check `python -B scripts/check_docs.py`, the example configuration and compatibility entry points. A clean source checkout should not need personal service credentials.

# Account Server Checks

- Keep the [account server](deploy/server/README.md) independent of the desktop and temporary visitor services. Use a fresh test database and synthetic accounts. Never point a deployment or acceptance script at a personal profile.
- For server changes exercise `backend/scripts/check_server.py` with the built frontend and a disposable PostgreSQL cluster. Include sign-in, writes, cross-account isolation, restart and revocation. Check the Linux `server` job on each branch for the real Compose rebuild and backup restore. See [server verification](docs/development/server-verification.md).

# Architecture Notes

- AgentDemo is a local-first personal AI agent app, not just a chat UI. It combines FastAPI, React/Vite, PostgreSQL/pgvector, conversation persistence, RAG, tool execution, MCP integration, task tracking, and memory summaries.
- The main chat API is `POST /api/conversations/chat/stream`; confirmed tool continuation is `POST /api/conversations/chat/confirm/stream`.
- Runtime orchestration is LangGraph-based. Preserve the graph flow and the public SSE event contract: `status`, `plan`, `tool_call`, `tool_result`, `token`, `done`, and `error`.
- Keep `ToolExecutor` as the safety and audit boundary for tools, including schema validation, confirmation gating, timeout handling, output limiting, MCP policy, and `ToolCall` persistence.
- Do not bypass `ToolExecutor` for MCP, Fetch MCP, GitHub MCP, or search-derived fetch calls.

# Search, Fetch, And MCP

- Keep direct URL fetch, GitHub URL handling, Hugging Face URL handling, and generic `web_search` as distinct planning routes.
- Generic webpage fetch and summarization should use Fetch MCP, normally exposed as `mcp.fetch.fetch`.
- GitHub repository/code links should prefer GitHub MCP repository-aware tools instead of generic fetch when those tools are configured.
- `web_search` results may be enriched by fetching selected result URLs, but the follow-up fetch must still go through `ToolExecutor` with confirmation, policy, timeout, and audit behavior intact.
- Normalize MCP error payloads such as `isError` into failed tool results so UI state, audit records, and model context agree.
- Freshness/news queries such as "today AI news", "latest", "news", "sources", or Chinese equivalents should trigger `web_search`; persona/style prompts and ordinary project-introduction prompts should not trigger search just because they contain a freshness-like word.

# Runtime And UX Pitfalls

- Raw model tool protocol text such as DSML `tool_calls`, `invoke`, or similar tool-call markup must never appear in user-visible assistant tokens, final answers, or saved assistant messages.
- Direct URL summarization should surface confirmation quickly instead of spending a long time in `retrieving_context` before showing `Confirm`.
- Waiting states should tell the user the system is still working, especially around `retrieving_context`, search, fetch, and confirmed-tool continuation.
- The frontend must keep pending tool confirmation UI stable across streaming state changes and conversation refreshes.
- Mobile checks should include the chat input and Runtime inspector so dense tool/runtime panels do not overlap or become unusable.

# Verification Expectations

- For backend/runtime changes, run focused pytest suites around `tests/test_agent_runtime.py`, `tests/test_web_search_plugin.py`, `tests/test_mcp_tooling.py`, `tests/test_mcp_security.py`, `tests/test_tool_executor.py`, or route tests as relevant.
- For frontend changes, run the existing frontend build or test command before merging.
- For user-visible behavior, automated tests are not enough. Use the real browser UI when feasible and verify the actual chat flow, tool history, confirmation UI, and final answer.
- Auth health requires more than `/api/auth/status`; if login or register fails, verify PostgreSQL, then test real register/login write paths.
- Local runtime services usually use backend `8000`, frontend `5173`, and local PostgreSQL under `.local/postgres`. Keep logs, local config, tokens, tunnels, screenshots, and generated runtime files out of commits.
