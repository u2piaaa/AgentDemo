# MCP Compatibility

AgentDemo's MCP layer adapts MCP concepts into the existing runtime, registry,
executor, audit, task, RAG, and frontend surfaces.

## Server Mode

`backend/app/mcp/server.py` exposes local plugin tools with MCP-compatible tool
schemas. Calls are delegated to `ToolExecutor`, preserving validation,
confirmation, permission metadata, audit rows, trace IDs, and task binding.

The default server policy is local-only. Remote exposure must be explicitly
enabled with `mcp_remote_enabled=true`.

## Client Mode

For a source checkout, the default is the [shared example](../../config/mcp.servers.example.json).
It enables Fetch. If you do not need an MCP client, set `MCP_CLIENT_ENABLED=false`
in `backend/.env` and restart the backend. This skips discovery and client config
loading. Local text retrieval still works. Without the separate Fetch environment,
leaving Fetch enabled can cause a missing executable error in the tool list.

To use Fetch, install its environment from the repository root with
`uv sync --project mcp/fetch --locked --python 3.12`, set `MCP_CLIENT_ENABLED=true`
and check the command path for your operating system before restarting. To use
other MCP servers without Fetch, disable just the `fetch` entry in the private
configuration.

Keep personal edits in `config/mcp.servers.json`. From the repository root,
copy the example only if the private file does not exist.

```powershell
if (-not (Test-Path -LiteralPath 'config/mcp.servers.json')) {
    Copy-Item -LiteralPath 'config/mcp.servers.example.json' -Destination 'config/mcp.servers.json'
}
```

Set `MCP_CONFIG_PATH=../config/mcp.servers.json` in `backend/.env` and restart
the backend from `backend/`. Copying alone leaves the example selected. An
existing root-level file still works with `MCP_CONFIG_PATH=../mcp.servers.json`.

A relative `command` containing a path separator resolves from the JSON file's
directory. For a file under `config/`, Fetch uses
`../mcp/fetch/.venv/Scripts/python.exe` on Windows or
`../mcp/fetch/.venv/bin/python` on Linux and macOS. If the JSON remains at
the checkout root, use `mcp/fetch/.venv/Scripts/python.exe` or
`mcp/fetch/.venv/bin/python` there. Check these paths when moving
a private file. The [Fetch environment](components.md#mcp-connections) has a
separate dependency lock.

`backend/app/mcp/client.py` loads configured MCP servers through
`backend/app/mcp/config.py`. The implementation supports configured
stdio/mock-style servers for local development and tests, plus remote HTTP,
SSE, and Streamable HTTP MCP servers for hosted providers such as Hugging Face.
The SDK negotiates supported operations. Legacy sessions use initialization and
capability exchange. MCP 2026-07-28 discovery is also available. See the
[transport specification](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports).

Each enabled connection has a tool snapshot. The default `discovery_mode`
is `background`. Use `"discovery_mode": "on-demand"` on a server in your
private file to defer discovery until explicitly selected. Loading ordinary
conversations does not request available resource or prompt lists. A slow
service cannot block the rest of the workspace. An unavailable connection
can be retried in **运行详情 → 工具** or **工作区设置 → MCP 工具**.

- `GET /api/mcp/servers` returns local state, tool counts, discovery time and protocol.
- `POST /api/mcp/refresh?server_name=fetch` updates one service. Omit the query
  to refresh all enabled services. A failed refresh removes stale tools.
- `GET /api/mcp/resources?server_name=notes` and
  `GET /api/mcp/prompts?server_name=notes` return catalog metadata only.
  Explicit catalog requests can contact the selected service.
- When a tool has changed or an old pending approval lacks a target fingerprint,
  verify the service and submit a new request. Stop and restart the backend after
  changing addresses, credentials or the private service file.

The `github` connection uses `get_file_contents`, `get_commit`, `issue_read`
and `pull_request_read` for repository URLs. Use a read-only token scoped to
the repositories you need. Avoid adding `GITHUB_TOOLSETS` when restricting
`GITHUB_TOOLS` to this list. [GitHub's server](https://github.com/github/github-mcp-server)
combines both. A single user-confirmed read may make several Git API requests
to resolve a branch and validate a file. Catalogs are cached, each operation
opens and closes its own transport and failed actions are never replayed. A
new connection prevents one workspace user's transport session from being
silently reused for another.

For Hugging Face, open the [MCP settings page](https://huggingface.co/settings/mcp)
and copy the generated client snippet. Use the name `huggingface` for automatic
routing. The client checks the advertised input schema of `hub_repo_details`,
`hf_doc_fetch` and the type-specific search tools. Model, dataset and Space
links resolve to repository metadata. Paper numbers become search queries.
The route does not select job execution tools from description keywords. Map
the generated server URL to this project's `url` field, the transport to
`transport`, and any generated headers to `headers`. Pass tokens through the backend
process environment. The client resolves `${HUGGINGFACE_TOKEN}` at runtime.
A custom name declared only in `backend/.env` is not exported to that process.
Use a reference in the private JSON file.

```json
{
  "servers": {
    "huggingface": {
      "enabled": false,
      "transport": "http",
      "url": "https://huggingface.co/mcp",
      "headers": {
        "Authorization": "Bearer ${HUGGINGFACE_TOKEN}"
      }
    }
  }
}
```

## Tool Mapping

Local plugin fields map to MCP as:

- `name` to `name`
- `description` to `description`
- `parameters` to `inputSchema`
- `permission` to `annotations.permission`
- `requires_confirmation` to `annotations.requires_confirmation`

External MCP tools map into `RegisteredTool` with `provider=mcp_server`,
`provider_tool_id`, `server_name`, and `transport` metadata. Local Python
plugins remain `provider=local_plugin`.

## Resource And Prompt Mapping

MCP resources can be loaded into runtime context when explicitly referenced.

Text resources embedded in a tool result are also included in its normalized
text output. GitHub MCP uses this form for downloaded file bodies; a download
notice alone is not the file content. The normal `ToolExecutor` size limit and
audit behavior still apply. Resource links are not fetched implicitly, and binary
resource blobs are omitted from textual context.
They can also be imported into knowledge with:

- `source_type=mcp_resource`
- `source_uri=<MCP resource URI>`
- `user_id=<current user>`

Citations include the MCP `source_uri`. Copy a reference from a service
card into a tool-enabled chat, e.g. `@resource(notes) <memo://project/handoff>`
or `@prompt(notes) <review>`. Only explicitly named connections are considered.
The shorthand `mcp://notes/path` still works for a service named notes.
Prompt references support prompts without required arguments. The runtime
accepts up to three references and applies the turn's tool budget.
External reads are individually confirmed and audited. Importing an external
MCP resource through `POST /api/knowledge/mcp-resource` requires the caller
to confirm the selected service and URI with `confirmed: true`. Oversized
responses are rejected before indexing.

## Security Model

Access policies are `local-only`, `authenticated`, `disabled`, and `admin-only`.
Permission classes are `read`, `write`, `execute`, `network`, and `destructive`.
Risky permissions require confirmation. Config files must not contain plaintext
secrets; use environment placeholders such as `${API_KEY}`.
Authorization headers may use bearer placeholders such as
`Bearer ${HUGGINGFACE_TOKEN}`. Hugging Face MCP tools are registered as network
tools by default, so calls require confirmation unless a future explicit policy
marks a public read-only search tool as safe to auto-run.

## Audit, Trace, And Tasks

MCP tool calls return the standard `ToolRunResponse` and write provider metadata
to tool-call audit records. When a call is bound to a task, task metadata records
`mcp_tool_call_started`, `mcp_tool_call_finished`, or `mcp_tool_call_failed`.

The frontend renders provider, server name, MCP resources, MCP prompts, and MCP
task events in the runtime inspector and execution timeline.
