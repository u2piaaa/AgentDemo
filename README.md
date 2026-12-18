# AgentDemo · 个人记忆工作区

**2.0.1**　[本次改进与复测](docs/desktop/reliability.md) · [2.0 功能回放](docs/AgentDemo-2.0-交付报告.html) · [使用指南](docs/desktop/guide.md) · [配置自己的服务](docs/desktop/model-services.md) · [安装和升级验收](docs/desktop/verification.md) · [开发缓存清理](docs/desktop/cache.md)

在检出目录中双击 `docs/AgentDemo-2.0-交付报告.html`，可离线回放分步执行、搜索核对和知识图谱三个场景。报告还可切换中文检索指标、查看各项服务的数据去向。公开版没有个人资料或截图，带图版本在本机生成。[复现交付检查](docs/testing-strategy.md#offline-delivery-report)

2.0.1 支持在当前窗口恢复多份未发送草稿。核对相近工单号时，「本地摘录」会标出本轮引文缺少的编号。更正项目负责人后，图谱和新对话使用更正后的归属。网页只拿到摘要时会标明，本机直接返回的失败提示只保留在聊天与执行记录里。

把项目资料、聊天记录和模型回答放在一起。按空间或指定文件提问，回到引用原文核对，从选中的回答继续。没有模型密钥也能导入资料、查找原文、管理版本和接续旧对话。默认服务仅在本机开放。

**Windows 用户**可双击 `AgentDemo-Setup.exe` 安装。双击桌面「AgentDemo」使用客户端，或双击「AgentDemo 网页版」使用本机浏览器。第一次打开就能使用本地工作区，不用注册。两个入口共用对话、资料和记忆。升级前的账号可在「工作区设置 → 账号与启动」验证一次后关联，也可按需设置启动密码。关窗后可在托盘恢复或退出。仓库仅跟踪源码与文档。使用带 `-CheckBrowser` 的 Windows 构建命令，可在 `.local/releases` 生成安装包、校验值和带图的离线使用指南。

**模型服务由使用者配置**。公开版本默认不接入外部模型。点击输入框旁的模型名称 →「打开模型设置」，可分别设置多个对话服务、本机模型、向量化、重排、联网搜索和 MCP。使用本机网页时也能打开同一个 Windows 设置窗口。自行部署请按[配置说明](docs/desktop/model-services.md)填写后端私有配置。

**分步执行**适合先核查再回答的任务。选择一个支持工具的模型，打开输入框旁的「分步」，设置步数上限。每步先核对工具和参数，可以中途停止。搜到网页后，点击 [W1] 等编号核对摘要和实际读取的正文。若不再需要读更多网页，点「用已有内容回答」。详见[分步执行、搜索和资料核对](docs/desktop/guide.md#让助手分步完成任务)、[外部 API 清单](docs/desktop/api-review.md)及[运行时改造记录](docs/agent/modernization.md)。

**知识图谱**从侧栏打开。第一次使用可点「试画图谱」，编辑示例后就能看到关系，退出即清空。点选项目、人物、金额或日期查看来源，切换到「主题词云」按话题浏览。可以从两条原始记录核对同一项目下的人物与预算。用「长期记忆」查看变更、纠错、暂停或忘记。安装版附带离线中文检索模型，未接入对话模型时仍能跨会话查找证据。

[知识图谱实机分析](docs/memory-workspace/knowledge-map.md) · [自动记忆与检索实测](docs/memory-workspace/automatic-memory.md) · [Windows 使用指南](docs/desktop/guide.md) · [Windows 打包与恢复](docs/desktop/architecture.md) · [桌面开发记录](docs/desktop/progress.md) · [Windows 交付与验收](docs/desktop/verification.md) · [中文使用指南](docs/memory-workspace/guide.md) · [从源码安装](#local-setup) · [参考产品分析](docs/memory-workspace/research.md) · [实现与接口](docs/memory-workspace/architecture.md) · [实施记录](docs/memory-workspace/progress.md) · [验收](docs/memory-workspace/verification.md)

AgentDemo is a local-first workspace built with FastAPI, React, PostgreSQL,
pgvector and LangGraph. The library holds versioned documents, notes and
attributed conversation excerpts. Add folders or selected chat exports, compare
up to three configured models, inspect sources, and continue a chosen answer.
Tool execution and background work remain auditable. The product has no paid
tiers, credits, subscriptions or account entitlements.

Data is persisted on the configured database host. Explicitly configured remote
models, embeddings, rerankers and tools may receive parts of your input. Review
the destination and memory scope before sending. Choose **本地摘录** to search
local evidence without contacting a model service. **无记忆** omits prior context from the model input.
The current exchange is still saved locally.

The earlier [illustrated project guide](docs/AgentDemo-项目介绍.html) explains
the underlying agent, and the [October ledger](docs/upgrade-2026-10.md) covers
the earlier upgrades. Use the guides above for the current interface.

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
configuration](docs/desktop/model-services.md#搜索和-mcp) before connecting a service.

## MCP Connections

The client uses the official MCP Python SDK 2.3 and negotiates the stable
`2026-07-28` protocol, with automatic fallback to legacy initialization through
`2025-11-25`. Standard JSONL, Streamable HTTP and legacy HTTP+SSE use the SDK.
Existing nonstandard `content-length` subprocess configs retain a compatibility
adapter. Remote tools still run through `ToolExecutor`; protocol migration does
not grant additional execution permissions.

Copy `mcp.servers.example.json` to the ignored `mcp.servers.json` and configure
only the services you use. Header credentials must use `${ENVIRONMENT_VARIABLE}`
references. Subprocesses inherit OS essentials plus explicitly mapped variables.

Fetch MCP currently depends on SDK 1.x and needs a separate environment:

```powershell
uv sync --project mcp/fetch --locked
```

The Windows example points to `mcp\\fetch\\.venv\\Scripts\\python.exe`.
On Linux/macOS use `mcp/fetch/.venv/bin/python`. When upgrading an existing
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
controls in the Runtime inspector. See [Task execution and schedules](docs/task-execution.md)
for migration instructions, delivery limits and recovery behavior.

See [Agent Architecture and Roadmap](docs/agent-architecture-roadmap.md) for the
implemented capability map and next-stage priorities.

## RAG And Memory

The current [workspace API](docs/memory-workspace/architecture.md) handles spaces,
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
  timeout or malformed output preserves local ranking. See [RAG configuration](docs/rag-memory.md).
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

## Local Setup

On Windows use PowerShell, [uv](https://docs.astral.sh/uv/getting-started/installation/),
Python 3.12, Node 24 LTS, and PostgreSQL 16 with pgvector. CI also checks the
backend on Python 3.11 and 3.14. The separate Fetch environment requires at
least Python 3.11.5. Run commands from the checkout root unless noted.

**Updating an existing installation** requires a verified database and
configuration backup before migration. Follow [release operations](docs/release-operations.md).
Never reinitialize the existing cluster or overwrite an existing `.env`.

### First installation

1. Use a local PostgreSQL database named `agent_demo` with a dedicated login.
   Have a database administrator enable `CREATE EXTENSION IF NOT EXISTS vector`
   inside that database. Keep the connection limited to the local host.
2. For a self-contained Windows installation, place PostgreSQL binaries under
   `.local\postgres\pgsql` with pgvector installed. Only when creating a **new**
   empty cluster, run the following. Choose a strong password at the prompt.
   Skip this block when using an existing database service.

```powershell
$bin = '.\.local\postgres\pgsql\bin'
& "$bin\initdb.exe" -D .local\postgres\data -U cluster_admin -A scram-sha-256 -W --encoding=UTF8 --locale=C
& "$bin\pg_ctl.exe" -D .local\postgres\data -l .local\postgres\postgres.log -w start
& "$bin\createuser.exe" -h 127.0.0.1 -U cluster_admin -P agent
& "$bin\createdb.exe" -h 127.0.0.1 -U cluster_admin --owner=agent agent_demo
& "$bin\psql.exe" -h 127.0.0.1 -U cluster_admin -d agent_demo -c "CREATE EXTENSION IF NOT EXISTS vector"
```

3. Install locked dependencies and create the local settings file once.

```powershell
cd backend
uv sync --locked --extra dev --python 3.12
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
cd ..
```

4. Edit `backend/.env`. Set `DATABASE_URL` to a PostgreSQL asyncpg URL for
   the dedicated application login. Percent-encode reserved characters in
   credentials. Leave model keys empty for local text retrieval. If using the
   bundled Fetch MCP environment, install `uv sync --project mcp/fetch --locked --python 3.12`
   and follow [MCP connections](#mcp-connections).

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

### Daily use

When running from source, open [the local workspace](http://127.0.0.1:5173/) and register a local account.
The installed Windows client opens a dedicated workspace automatically for
the current Windows user. Its browser shortcut shares that identity. See
[Desktop access and recovery](docs/desktop/architecture.md) for details.
The launcher runs one process with two loopback listeners and one scheduler.
Use Ctrl+C to stop the application. Optional `-StartDatabase` starts an existing
cluster in this checkout. `-UseGitHubCli` makes the signed-in CLI credential
available to the current backend process for an explicitly configured GitHub MCP.
On other platforms, run `uv run --locked --extra dev python -m app.local_server`
from `backend` with the built frontend and database ready.

`GET /api/health` checks the process. `GET /api/health/ready` verifies database
access and the expected schema. Neither probe tests a user login or model call.
See [authentication](docs/authentication.md) for Argon2id, sessions and access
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

For a source or server deployment, start with [backend/.env.example](backend/.env.example)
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
See [connection settings and data flows](docs/desktop/model-services.md) for
`CHAT_SERVICES`, authentication, vector dimensions and MCP. Reranking requires
`RAG_RERANK_MODE=api` and the complete POST URL. Use JSON arrays of model IDs
for model lists. A keyless primary loopback service requires explicit
`LLM_API_KEY_REQUIRED=false`. The dedicated local route is always keyless.

`GET /api/workspace/models` shows available choices and incomplete roles. Older
`OPENAI_*` settings continue to work when no dedicated fields are defined for
the corresponding role. Any dedicated value, even a blank one, suppresses
legacy inheritance for that role. See [配置说明与迁移](docs/desktop/model-services.md).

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
Python entrypoint. See [Plugin Authoring](docs/plugin-authoring.md) for manifest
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

See [MCP Compatibility](docs/mcp-compatibility.md) for the full mapping and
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

After building, set `TEST_DATABASE_URL` to a dedicated loopback test database
with permission to create a disposable test database, then run
`uv run --locked --extra dev python scripts/check_workspace.py` from `backend`.
This requires Chrome and Node 24. See [verification](docs/memory-workspace/verification.md).

Lightweight documentation check:

```powershell
# From the repository root
git diff --check
```

See [Testing Strategy](docs/testing-strategy.md) and
[Final Regression Checklist](docs/final-regression-checklist.md) for the full QA
handoff checklist.

See the [2.0 implementation log](docs/agent/modernization.md),
[Windows acceptance results](docs/desktop/verification.md) and the earlier
[memory workspace log](docs/memory-workspace/progress.md).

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
