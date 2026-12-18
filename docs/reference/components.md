# Components and protocols

[Documentation](../README.md) · [Local setup](../development/getting-started.md) · [Remote access](../desktop/remote-access.md)

## Repository Layout

- `Start-AgentDemo.ps1` and `backend/app/local_server.py` run the built local workspace.
- `backend/app/services/workspace_turn.py` resolves memory and model selections.
- `backend/app/services/library.py` handles membership and document versions.
- `frontend/src/features/workspace` contains the Chinese workspace views.
- `backend/app/main.py`: FastAPI application startup, route mounting, scheduler
  startup, and plugin registry loading.
- `backend/app/agent/graph.py` compiles one graph. `runtime.py` binds it to a single request.
- `backend/app/agent/routes.py` and `hub_routes.py` resolve explicit requests.
- `backend/app/agent/planner.py` offers a limited tool set to the selected model.
- `backend/app/agent/dispatch.py` sends actions through the audited executor.
- `backend/app/agent/web_evidence.py` ranks follow-up pages and builds source records.
- `backend/app/agent/response_policy.py`: user-visible response sanitization,
  tool inventory, and search/tool fallback policies.
- `backend/app/api/routes`: authenticated API routes for auth, conversations,
  tools, tasks, knowledge, and memory summaries.
- `backend/app/services/model_gateway.py`: OpenAI-compatible embedding and chat
  model routing.
- `backend/app/services/rag.py`: text indexing, vector retrieval, keyword
  fallback, and citation formatting.
- `backend/app/services/plugin_registry.py`: local plugin manifest loader.
- `backend/app/services/tool_executor.py`: argument validation, confirmation
  gate, timeout handling, output limiting, and tool-call audit logging.
- `backend/app/services/agent_task_runner.py`: durable background agent worker
  with persisted progress, leases, heartbeats, bounded retries, cancellation,
  and tool audit binding.
- `backend/app/services/task_scheduler.py`: bounded-concurrency job scheduling,
  due-schedule dispatch, queued-job resume, cancellation, and lease recovery.
- `backend/app/services/task_schedules.py`: timezone-aware one-time, interval,
  and daily schedule calculation with deterministic occurrence idempotency.
- `backend/migrations`: Alembic schema, including `pgvector`, task ownership,
  tool-call audit fields, knowledge documents, and memory summaries.
- `frontend/src/features`: extracted runtime-trace and background-task UI logic.
- `frontend/src`: chat workspace, SSE client, tool panels, citations, auth flow,
  and knowledge upload UI.
- `plugins/read_file`: sample local plugin.
- `docs`: implementation notes, plugin authoring, testing strategy, and final
  regression checklist.

## Executable Agent Architecture

The chat entrypoint is `POST /api/conversations/chat/stream`. The route verifies
the access token, checks conversation ownership, constructs `AgentRuntime`, and
returns an `EventSourceResponse`.

At a high level the runtime does this for each user message:

1. Ensure or create an owned conversation.
2. Load recent user and assistant messages as short-term memory.
3. Auto-title a new conversation from the first user message.
4. Persist the new user message.
5. Surface direct-URL/tool confirmation early, or retrieve supplemental knowledge with RAG.
6. Plan whether a tool is needed.
7. Execute up to the configured tool round limit.
8. Stream the model response token by token.
9. Persist the assistant response with citations, tool calls, memory summaries,
   trace id, and model route metadata.
10. Refresh the active long-term memory summary when the conversation has grown
    past the configured recent-history window.

LangGraph shares a compiled topology. Each request has its own database session,
workspace, tool state and user context. A saved approval restores the original
scope and observations without replaying completed actions. The next decision
uses the same graph as a new chat. There is no second copy of the user's chat
in a separate graph checkpoint store.

Direct URLs, GitHub, Hugging Face, search and local file requests have explicit
routes. Ordinary chat does not make an extra model call to select tools.
Set `workspace.agent_mode=true`, `workspace.tools_enabled=true` and choose one
tool-capable chat model for guided execution. `workspace.agent_steps` defaults
to 4. The server caps it at `AGENT_MAX_STEPS` (default 6, maximum 12).
The planner offers at most `AGENT_PLANNER_MAX_TOOLS` functions (default 8)
and limits each decision to `AGENT_PLANNER_TIMEOUT_SECONDS` (default 20).
It receives the current question, selected tool definitions and bounded
observations. It cannot execute calls. Each action requires user review.
Parallel model comparison, extract-only mode, no-memory turns, automatic routing
and background tasks do not enable this interactive workflow.

## Tool Call Flow

Tools are discovered from local plugin manifests under `plugins/*/manifest.json`
when the backend starts. A planned tool call flows through these layers:

1. `AgentRuntime` emits a `plan` event.
2. If a tool is selected, the runtime emits `tool_call`.
3. `ToolExecutor` validates arguments against JSON Schema 2020-12, including
   nested constraints and local references. External schema retrieval is disabled.
4. If `requires_confirmation` is true and the call is not confirmed, execution is
   blocked and audited.
5. The handler runs in a worker thread with the lower of the manifest timeout and
   global timeout.
6. Output is truncated by the manifest and global output policies.
7. A `ToolCall` audit row records input summary, output summary, status, error,
   duration, trace id, user id, conversation id, and optional task id.
8. The runtime emits `tool_result` and adds the observation to the model context.

The direct tool endpoint is `POST /api/tools/{tool_name}/run` with:

```json
{
  "arguments": {},
  "confirmed": false
}
```

The chat runtime first blocks tools that require confirmation and audits that
blocked attempt. It saves the pending plan and continuation context in an
assistant trace so confirmation survives a reload or backend restart. When the
user confirms in the frontend, it calls
`POST /api/conversations/chat/confirm/stream` with the original message, tool
name, arguments, and the server-issued `approval_id`. An owner-bound row lock
atomically consumes the approval before any tool effect; expired, mismatched,
cancelled or already-consumed approvals return HTTP 409. Legacy clients without
an ID must exactly match a pending stored plan.

The runtime restores earlier observations without replaying earlier tools,
then executes the approved tool through `ToolExecutor`, streams a new
`tool_call` / `tool_result` / `token` sequence, and persists the continuation
assistant message. `POST /api/conversations/chat/confirm/cancel` accepts
`conversation_id` and `approval_id` and persists cancellation. Interrupted
continuations remain consumed: inspect tool history before requesting the work
again, because an external effect may already have completed.

For search results, Fetch MCP goes through the same executor. A pending
follow-up page accepts `action=finish_search` in the normal confirmation
payload. This closes the queue and answers from the evidence already collected.
Ordinary cancellation ends the chain. The server rejects this action on a
standalone URL or any unrelated tool.

The provider receives the query before local result filtering. Allow and
block lists include subdomains, with block rules taking priority. These
settings apply to search results only. Read [search controls and MCP
configuration](../desktop/model-services.md#搜索和-mcp) before connecting a service.

## MCP Connections

The client uses the official MCP Python SDK 2.3 and negotiates the stable
`2026-07-28` protocol, with automatic fallback to legacy initialization through
`2025-11-25`. Standard JSONL, Streamable HTTP and legacy HTTP+SSE use the SDK.
Existing nonstandard `content-length` subprocess configs retain a compatibility
adapter. Remote tools still run through `ToolExecutor`; protocol migration does
not grant additional execution permissions.

Copy `config/mcp.servers.example.json` to the ignored `config/mcp.servers.json` and configure
only the services you use. Set `MCP_CONFIG_PATH=../config/mcp.servers.json` in
`backend/.env`. An explicitly configured `../mcp.servers.json` still works for
private files at the checkout root. Header credentials must use `${ENVIRONMENT_VARIABLE}`
references. Subprocesses inherit OS essentials plus explicitly mapped variables.

Fetch MCP currently depends on SDK 1.x and needs a separate environment:

```powershell
uv sync --project mcp/fetch --locked
```

The Windows example points to `../mcp/fetch/.venv/Scripts/python.exe`.
On Linux/macOS use `../mcp/fetch/.venv/bin/python`. These paths are relative to the JSON
inside `config/`. For a JSON file kept at the checkout root, use `mcp/fetch/...`
without the leading `../`. When upgrading an existing
installation, update only the Fetch server's `command` to this interpreter
before upgrading the backend environment. Keep the existing arguments and
environment mappings. `mcp/fetch/uv.lock` pins the independent dependency set;
do not install `mcp-server-fetch` in `backend/.venv`.

GitHub MCP [2.3.0](https://github.com/github/github-mcp-server/releases/tag/v2.3.0)
and [2.0.2](https://github.com/github/github-mcp-server/releases/tag/v2.0.2)
were checked against a loopback API fixture using the upstream executables and
protocol `2026-07-28`. The example enables only four read-only capabilities for
files, commits, issues and pull requests. Toolsets can add many more capabilities.
For a native install, verify the published checksum, set the ignored config's
`command` path to the executable and use `["stdio"]` as its arguments.
Keep downloaded service binaries under `.local`, outside Git.

Per-server config supports `protocol_mode` (`auto`, `legacy`, `2026-07-28`),
`request_timeout_seconds` (30), `discovery_timeout_seconds` (15),
`discovery_cache_seconds` (60), `discovery_max_pages` (20),
`discovery_max_items` (1,000), and `max_response_bytes` (2 MiB). The root
`discovery_concurrency` defaults to 4. HTTP bodies are bounded before parsing;
stdio results are bounded after SDK parsing (legacy framed messages before
parsing). Only catalog metadata is cached, never tool execution results.

Runtime → Tools shows the last successful protocol negotiation and check time.
`ready` means the latest connection succeeded; it is not a persistent socket or
a continuous health guarantee. `configured` only describes static config,
`mock` identifies explicit fixtures, and `error` reports a failed check.
**Refresh MCP** calls authenticated `POST /api/mcp/refresh`, invalidates catalog
caches, and atomically replaces registered remote tools. One failed server does
not hide tools from healthy servers.

Structured MCP content and resource links are retained, output schemas are
validated, binary media is omitted from text context, and nested output is
bounded. `isError` remains a failed result in the UI, model context and audit.
Interrupted execution is audited as `interrupted`; its external outcome can be
unknown, so the app does not automatically replay it.

Runtime budgets are configurable in `backend/.env`: `AGENT_RUN_TIMEOUT_SECONDS`
(180), `AGENT_RETRIEVAL_TIMEOUT_SECONDS` (12), `AGENT_CONTEXT_MAX_CHARS` (48,000)
and `AGENT_APPROVAL_TTL_SECONDS` (86,400). The character budget includes the
current request, recent history and supplemental model context; it is not a
model-specific token estimate. Trimming keeps recent history and tool results,
records budget diagnostics in message metadata, and never silently truncates
the current request. A retrieval timeout reports progress and continues with
available context. A run timeout ends the stream with an error.

## SSE Events

The stream returns named Server-Sent Events. Each event has JSON in `data`.

| Event | Purpose |
| --- | --- |
| `status` | Runtime phase updates such as `ensure_conversation`, `load_history`, `retrieving_context`, `planning`, `generating`, and message persistence. Discovery and planning may emit `discovering_tools` and `selecting_tool`. Optional `comparison` provides per-model progress, preview deltas and completion. |
| `plan` | Tool planning decision with `no_tool`, optional `tool_name`, `arguments`, `reason`, and `requires_confirmation`. |
| `tool_call` | Planned tool invocation, arguments, reason, and trace id. |
| `tool_result` | Tool status, output, output summary, error, duration, and trace id. |
| `token` | One streamed model text fragment. |
| `done` | Final metadata including `conversation_id`, `citations`, `tool_calls`, `trace_id`, and `model_route`. Workspace requests may include `workspace`, `answers`, `agent_run`, `web_sources` and `resolves_approval_id`. |
| `error` | Runtime failure details and trace id when available. |

The frontend parses these events in `frontend/src/api.ts` and renders the active
answer, tool timeline, citations, and final conversation state.

## Task System

Tasks are durable records for longer-running work and UI progress tracking. The
API is mounted at `/api/tasks` and is scoped to the authenticated user.

Supported operations:

- `GET /api/tasks?conversation_id=<uuid>` lists owned tasks.
- `POST /api/tasks` creates a queued task with optional conversation id, trace
  id, and metadata.
- `POST /api/tasks/agent` creates and immediately enqueues an autonomous agent
  task from a prompt, with optional name, conversation id, idempotency key, and
  maximum-attempt policy, `timeout_seconds` (default 180) and
  `deadline_seconds` (default 900, measured from creation).
- `GET /api/tasks/{task_id}` returns an owned task.
- `PATCH /api/tasks/{task_id}` updates manual task records. Agent task state is
  worker-owned; attempts to patch it return 409.
- `POST /api/tasks/{task_id}/cancel` moves a cancellable task to `cancelled`.

Statuses are `queued`, `running`, `succeeded`, `failed`, `cancelled`, and
`stale`. Terminal states stay terminal. Workers claim execution with a renewable
lease, unique execution token and heartbeat. Every task write, saved answer and
tool dispatch checks ownership. Expired workers cannot overwrite a replacement.
Recovery retries only before any tool dispatch or saved answer, within the
attempt and total deadline budgets; uncertain work becomes `stale` for review.
Transient and unknown provider failures use jittered exponential backoff, while
authentication, validation, permission, and confirmation failures stop
immediately. The process-wide worker pool limits concurrent model runs, and retry
delays stay in PostgreSQL and do not occupy a concurrency slot or sleeping job.
Cancellation invalidates the token immediately; other processes observe it via
their heartbeat. Graceful shutdown awaits worker cleanup without resetting the
attempt budget. Reusing an idempotency key for different input returns 409.

Scheduled Agent execution is mounted at `/api/task-schedules`:

- `GET /api/task-schedules?conversation_id=<uuid>` lists owned schedules.
- `POST /api/task-schedules` creates a timezone-aware `once`, `interval`, or
  `daily` schedule.
- `PATCH /api/task-schedules/{schedule_id}` pauses or resumes a schedule.
- `POST /api/task-schedules/{schedule_id}/run` queues an immediate manual
  occurrence without changing its normal next-run time; while an earlier run
  is queued/running, this returns that existing task.

Every scheduled occurrence receives a deterministic, user-scoped idempotency
key, so concurrent scheduler ticks cannot create duplicate work. Missed runs
coalesce to the most recent occurrence and are dispatched only within
`misfire_grace_seconds` (default 300); overlapping occurrences are skipped.
Daily schedules skip nonexistent daylight-saving times and choose the first
occurrence of a repeated time, once per local day. Dispatch decisions and invalid
schedule errors are visible in the inspector. Each run persists runtime events, the final
answer, citations, model route, timestamps, progress, attempt count, next retry,
heartbeat, and lease. Tool calls retain the task id in the normal `ToolExecutor`
audit path.

Background execution uses separate database sessions for task progress and the
LangGraph runtime. Tools that require interactive confirmation fail safely with
guidance to use chat; they are never auto-approved. The frontend can launch or
schedule a prompt from the composer, pause/resume or immediately run schedules,
and renders progress, retry state, result text, failure details, and cancellation
controls in the Runtime inspector. See [Task execution and schedules](../reference/task-execution.md)
for migration instructions, delivery limits and recovery behavior.

See [Agent Architecture and Roadmap](../reference/agent-architecture-roadmap.md) for the
implemented capability map and next-stage priorities.

## RAG And Memory

The current [workspace API](../memory-workspace/architecture.md) handles spaces,
versioned library items, excerpt ranges, archives, presets and preferences.
`POST /api/conversations/chat/stream` accepts optional `workspace` settings.
Legacy requests keep their original file visibility. Direct attachment and
legacy knowledge ingestion remain at `/api/knowledge`.

- `POST /api/knowledge/documents` indexes provided text.
- `POST /api/knowledge/documents/upload` accepts UTF-8 plain text, Markdown,
  DOCX, text-based PDF and other supported text files.
- Paragraph-aware chunks preserve code indentation and normalized text offsets.
  Title and section context enrich embedding and lexical inputs while quoted
  evidence stays verbatim. Existing documents can be upgraded with the **Reindex
  document** control or `POST /api/knowledge/documents/{id}/reindex`.
- When semantic retrieval is enabled, semantic and lexical results use reciprocal
  rank fusion (RRF). SQL filters and ranks lexical matches before limiting them.
  Equal similarity scores share a rank; scope breaks relevance ties.
- Local MMR selection reduces redundant evidence. Optional Jina- or Cohere-compatible
  listwise reranking supports `jina-reranker-v3.5` and self-hosted endpoints;
  timeout or malformed output preserves local ranking. See [RAG configuration](../reference/rag-memory.md).
- All retrieval paths enforce owner and conversation/global scope. Missing or slow
  embeddings retain keyword evidence; the inspector shows indexing and retrieval modes.
- Citations include document id, title, chunk index, content, source type, score,
  retrieval method, and citation metadata.

The Windows package uses a checksum-pinned 512-dimensional BGE encoder on CPU.
Its vectors are isolated from remote embeddings. For source installations, run
`uv sync --locked --extra dev --extra local-memory` in `backend` and
`python desktop/prepare_runtime.py --model-only` from the repository root.
The second command downloads the verified encoder once. Installed clients read
their bundled assets. Missing weights or runtime libraries leave lexical search
available. **长期记忆 → 补建本机索引** processes pre-existing library chunks.

Conversation evidence includes these sources.

- Workspace facts are extracted from explicit user statements in eligible chats.
  Current and historical answers retain the source message and revision.
  **知识图谱** and **我的空间** use scoped, current evidence to build interactive
  maps. Inferred similarities never substantiate a person-to-project lookup.

- Short-term memory is the recent conversation history loaded by
  `AgentRuntime._load_recent_history`.
- Long-term memory summaries have API support under `/api/memory/summaries` for
  listing, reading, correcting, disabling, and deleting summaries owned through their
  conversation.
- Incremental compaction processes only older, unprocessed messages, up to 50
  messages / 16,000 input characters in 15 seconds by default. A durable cursor
  tracks partial large messages too. Conversation row locking prevents competing
  workers from overwriting the summary; failure/cancellation never consumes input.
- Disabling/deleting a summary preserves the processed-history boundary so those
  facts are not automatically regenerated. Previously disabled legacy summaries
  are respected. Summary generation remains best-effort after the answer is saved.

## Known Limitations

- Background workers are in-process. Queued work resumes after a clean restart,
  and database row locks plus leases prevent duplicate claims, but enforcing one
  aggregate concurrency limit across many instances still needs a shared queue.
- Confirmation-required tools remain an interactive-chat workflow; background
  tasks deliberately do not pause indefinitely for approval.
- Schedules currently expose in-app state but do not yet deliver email, desktop,
  or webhook notifications.
- LangGraph coordinates execution, but durable node-level checkpoint/resume is a
  future capability beyond the current task and tool-approval persistence.
