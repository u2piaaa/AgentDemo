<div align="center">

<img src="frontend/public/mark.svg" width="84" height="84" alt="AgentDemo Logo" />

# AgentDemo

**A Local-First Personal AI Memory Workspace**

Bring documents, conversations, long-term memory, evidence-backed body-text knowledge maps, and audited tool execution together in one verifiable workspace.<br />
Import text, cite exact passages, and trace knowledge graphs back to original sentences — even with **zero API keys**.

<p>
  <a href="README.md">简体中文</a> ·
  <strong>English</strong> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <a href="README.ja.md">日本語</a>
</p>

<p>
  <a href="https://github.com/u2piaaa/AgentDemo/actions/workflows/quality.yml?query=branch%3Arun"><img src="https://github.com/u2piaaa/AgentDemo/actions/workflows/quality.yml/badge.svg?branch=run" alt="Quality" /></a>
  <img src="https://img.shields.io/badge/version-2.3.3-6855DE?style=flat-square" alt="Version 2.3.3" />
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/FastAPI-LangGraph-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI + LangGraph" />
  <img src="https://img.shields.io/badge/React-19%20%2B%20Vite-61DAFB?style=flat-square&logo=react&logoColor=1f2937" alt="React 19 + Vite" />
  <img src="https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-336791?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL 16 + pgvector" />
  <img src="https://img.shields.io/badge/Protocol-MCP-5340B9?style=flat-square" alt="MCP" />
</p>

<p>
  <a href="#key-features">Features</a> ·
  <a href="#deployment-modes">Modes</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#try-in-5-minutes-no-api-key-needed">5-Min Trial</a> ·
  <a href="#repository-layout">Layout</a> ·
  <a href="docs/README.md">Docs</a> ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

</div>

---

> [!TIP]
> **Zero-Key Out of the Box**: No external LLM, web search provider, or remote relay is enabled by default. You can import local text, run local extractive Q&A with sentence-level source highlighting, and explore word clouds & knowledge graphs immediately — then plug in your own cloud or loopback models whenever you want generative answers.
>
> *Language note: Deep-dive developer setup and protocol references (such as [getting-started.md](docs/development/getting-started.md) and [components.md](docs/reference/components.md)) are written in English; desktop, server, and memory-workspace user walkthroughs are primarily written in Simplified Chinese.*

## Key Features

| Area | What You Get |
| --- | --- |
| **Local-First Memory Workspace** | Import TXT, Markdown, and text-extractable PDFs organized by spaces and source tags. Combine keyword retrieval, optional pgvector embeddings, and automatic long-term conversation summaries with verifiable citations. |
| **Evidence-Backed Body Atlas** | Extract entity word clouds and directed relationship graphs directly from document bodies, separating **explicit statements (solid lines)** from **co-occurrence clues (dashed lines)**. Includes house/entity clues, historical tenure filters, single-source isolation, and side-by-side comparison of up to 8 documents. |
| **Linked-Passage Graph Context (2.3.3)** | Follow explicit body-text relations or `[[Document]]` / `《Document》` references across documents to deliver paired, click-to-highlight source passages to the agent. Supports bounded follow-up turns and verified read-only retrieval resumption when retrying background tasks. |
| **Audited Tool Execution & MCP** | Orchestrated with LangGraph while routing every local plugin, web search, Fetch MCP, and GitHub MCP call through `ToolExecutor` for JSON schema validation, explicit user approval cards, timeouts, output limits, and persistent audit logs. |
| **Bring Your Own Models & Budgets** | Supports OpenAI-compatible Chat Completions, Responses, and Messages protocols, multi-service model comparison, keyless loopback LLMs, and per-service input context character budgets (`context_max_chars`). |
| **Background Tasks, Schedules & Flexible Access** | Durable background jobs with leases, heartbeats, and one-time/interval/daily schedules; one-click isolated guest sharing on Windows; and an independent multi-account Docker Compose server for Linux hosts. |

## Deployment Modes

| Mode | Best For | Entry Point | Accounts & Data Scope | API Keys Required? |
| --- | --- | --- | --- | --- |
| **Windows Desktop & Local Web** | Daily personal work on one machine with seamless desktop/browser handoff | Verified `AgentDemo-Setup.exe`; launch **AgentDemo** or **AgentDemo Web** | Local workspace bound automatically to the current Windows user (optional startup password) | No (optional) |
| **Independent Account Server** | Persistent multi-device access or isolated accounts for trusted members | Linux x86-64 + Docker Compose ([`deploy/server`](deploy/server/README.md)) | Dedicated PostgreSQL cluster; admin creates accounts via CLI with strict per-user isolation | No (optional) |
| **Temporary Remote Visitor** | Short-term remote demos of document Q&A and knowledge graphs | Windows client → *Workspace Settings → Remote Access* | One-time access codes; each guest gets an ephemeral sandbox completely isolated from personal data | No (optional) |
| **Source / Developer Setup** | Contributing, authoring plugins, customizing MCP servers, running CI checks | Source checkout + `Start-AgentDemo.ps1` or hot-reload dev servers | Local PostgreSQL 16 + pgvector with local account sign-in | No (optional) |

## Architecture

AgentDemo enforces three strict architectural boundaries — **authorization at the API layer**, **planning & state flow in the LangGraph runtime**, and **safety, confirmation & auditing in `ToolExecutor`** — shared by both interactive streaming chat and background tasks.

```mermaid
flowchart TB
    subgraph clients["Entry Points"]
        win["Windows Desktop / Local Browser"]
        srv["Independent Account Server Web"]
        guest["Isolated Visitor Page · Ephemeral Sandbox"]
    end

    subgraph api["API & Access Gate · FastAPI"]
        route["REST API & SSE Stream · Auth & Ownership Checks"]
        vgate["Dedicated Visitor Gateway · One-Time Code"]
    end

    subgraph core["Runtime Orchestration"]
        rt["AgentRuntime · LangGraph State Graph"]
        sched["TaskScheduler · Queue / Leases / Cron Schedules"]
    end

    subgraph cap["Core Capabilities"]
        rag["RAG · Memory Summaries · Body Atlas & Graph Context"]
        gw["ModelGateway · Multi-Protocol Routing"]
        exec["ToolExecutor · Schema / Approval / Timeout / Audit"]
    end

    subgraph infra["Storage & Optional Extensions"]
        db[("PostgreSQL 16 + pgvector")]
        llm["External API or Loopback Models · Optional"]
        tools["Local Plugins · Web Search · Fetch / GitHub MCP · Optional"]
    end

    win --> route
    srv --> route
    guest --> vgate
    route --> rt
    sched --> rt
    vgate --> rag
    rt --> rag
    rt --> gw
    rt --> exec
    rag --> db
    exec -.->|"Tool call & approval audit"| db
    gw --> llm
    exec --> tools
```

<details>
<summary>Core streaming endpoints & SSE event contract</summary>

- Primary chat stream: `POST /api/conversations/chat/stream`
- Confirmed tool continuation: `POST /api/conversations/chat/confirm/stream`
- Public SSE event contract: `status`, `plan`, `tool_call`, `tool_result`, `token`, `done`, `error`
- See [Components and protocols](docs/reference/components.md) and the offline [Project Deep Dive (HTML, zh-CN)](docs/AgentDemo-项目介绍.html) for full details.

</details>

## Quick Start

### 1. Windows Desktop (Personal Local Workspace)

1. Install from a locally verified `AgentDemo-Setup.exe`, or build the installer from source using the [Windows build & architecture guide](docs/desktop/architecture.md). This repository distributes source code, synthetic samples, and documentation only.
2. Double-click **AgentDemo** or **AgentDemo 网页版** on your desktop. Both shortcuts share the same local workspace without requiring registration (an optional startup password can be set), and closing the window keeps the tray icon ready for quick resume or clean exit.
3. Try the bundled [synthetic logs](examples/README.md) or click **Try Sample Graph** inside the Knowledge Map. When you want generative replies, open [Model Settings](docs/desktop/model-services.md) from the model switcher beside the composer.

> Full walkthrough: [Windows User Guide (zh-CN)](docs/desktop/guide.md).

### 2. Self-Hosted Account Server (Linux + Docker Compose)

To access a persistent workspace across multiple devices, deploy the independent account server on your own Linux x86-64 host (requires Docker Engine 28+, Docker Compose, and Python 3.11+). From a clean `run` checkout:

```sh
cd deploy/server
python3 init.py
docker compose up --build --detach --wait
docker compose exec app python -m app.server create-user reader
```

Open `http://127.0.0.1:8787/` locally on the host, or connect from another machine over [SSH port forwarding or a private HTTPS reverse proxy](deploy/server/README.md#从另一台电脑打开). The server uses its own database and accounts and **does not automatically sync desktop data**. See [Server Deployment Guide](deploy/server/README.md) and [Server Verification](docs/development/server-verification.md).

### 3. Temporary Remote Visitor Access (Windows Desktop)

Personal workspaces listen on loopback only by default. To invite guests from another network for a bounded trial, open **Workspace Settings → Remote Access** on Windows:

- Defaults to **Cloudflare Quick Tunnels**, with manual fallback to [tunnl.gg or localhost.run via Windows OpenSSH](docs/desktop/remote-access.md#用-windows-自带的-openssh-开启备用地址) or your own self-managed HTTPS tunnel.
- Review duration, visitor model selection, and third-party data flows before enabling, then **send the visitor URL and one-time security code through separate channels**.
- Guests can only work inside their own temporary session; personal workspaces, accounts, and local tools remain isolated. Never point any tunnel at ports `5173`, `8000`, or the database port.
- See [Remote Access & Data Boundaries](docs/desktop/remote-access.md) and the standalone [source visitor console](docs/desktop/remote-access.md#从源码单独运行访客入口).

### 4. Run from Source (Developers)

Follow the [First Installation Guide](docs/development/getting-started.md#first-installation) to set up PostgreSQL 16 with pgvector, a dedicated database role, private `backend/.env`, Alembic migrations, locked Python/Node dependencies, and the production frontend build. **Source deployments use account sign-in.**

After setup, verify and launch from the repository root:

```powershell
.\Start-AgentDemo.ps1 -Check
.\Start-AgentDemo.ps1
```

Open `http://127.0.0.1:5173/`. Configure external or loopback providers via [Model Configuration](docs/development/getting-started.md#model-configuration), and review [Third-Party Data Flows](docs/desktop/api-review.md) before enabling any external service.

## Try in 5 Minutes (No API Key Needed)

Test AgentDemo immediately with the synthetic fixtures shipped in `examples/`:

1. **Cross-Document Linked Retrieval**: Import [`架构说明.txt`](examples/graph-context/架构说明.txt) and [`值班名册.txt`](examples/graph-context/值班名册.txt) into the same space, pick **Local Extractive** mode, and ask who owns the downstream service of *Northshore Service* (*北岸服务*). Inspect both linked citations and jump directly to the highlighted sentences. See [Graph Context Guide](docs/memory-workspace/graph-context.md) and [Examples](examples/README.md#跨文档检索).
2. **Exact Ticket Matching & Sandbox Map**: Import the [two synthetic maintenance logs](examples/README.md#按工单查原文) to verify exact separation between `TK-7810`, `TK-78101`, and missing `TK-7819`, or use the built-in sandbox graph preview with zero setup.

<details>
<summary>Browse all Memory Workspace & Body Atlas guides (10 walkthroughs & verification logs, zh-CN)</summary>

| Scenario | Walkthrough | Design & Verification |
| --- | --- | --- |
| Cross-document linked retrieval & retry resumption | [Linked-passage Q&A walkthrough](docs/memory-workspace/graph-context.md) | [Experiments & limitations](docs/memory-workspace/graph-context-verification.md) |
| People, houses, artifacts & regional history | [Field notes exercise](docs/memory-workspace/field-notes.md) | [Verification & rollback](docs/memory-workspace/field-notes.md#验收记录) |
| House crests, mottos & homonymous entries | [House clues walkthrough](docs/memory-workspace/house-clues.md) | [Implementation & tradeoffs](docs/memory-workspace/house-clues.md#实现与取舍) |
| Inter-house relations & territories | [Family links walkthrough](docs/memory-workspace/family-links.md) | [Verification log](docs/memory-workspace/family-links.md#验证记录) |
| Historical vs. current offices & tenure | [Tenure verification guide](docs/memory-workspace/tenure.md) | [Verification log](docs/memory-workspace/tenure.md#验证记录) |
| Disambiguating same-name figures in one source | [Single-source graph guide](docs/memory-workspace/single-source.md) | [Testing & rollback](docs/memory-workspace/single-source.md#验证记录) |
| Side-by-side comparison across searches (up to 8 docs) | [Cross-document comparison](docs/memory-workspace/comparison.md) | [Verification log](docs/memory-workspace/comparison.md#验证记录) |
| Body-text word clouds, graphs & path evidence | [Body Atlas user guide](docs/memory-workspace/body-atlas.md) | [Implementation & benchmarks](docs/memory-workspace/body-atlas-verification.md) |

</details>

## Security & Data Boundaries

> [!IMPORTANT]
> **"Local-first" means conversations, documents, tasks, and tool audits live in your own application and database.** Whenever you opt into external chat models, embeddings, rerankers, web search, MCP servers, or remote relays, the relevant request payloads are transmitted to the provider you chose.

- **Loopback by default**: Personal APIs, dev servers, and PostgreSQL bind to loopback only; visitor sharing is off on startup and never auto-resumes after reboot.
- **Guarded tool execution**: Local plugins, webpage fetch, and MCP tools pass through `ToolExecutor` for argument validation, explicit user approval, timeouts, and audit logging.
- **Responsible disclosure**: Review [Third-Party API & Data Flows](docs/desktop/api-review.md) before enabling external providers. Report security issues privately per [SECURITY.md](SECURITY.md) rather than opening public issues.

## Repository Layout

| Directory | Responsibility |
| --- | --- |
| [`backend/`](backend/) | FastAPI, LangGraph runtime, RAG, Body Atlas, Alembic migrations, and tests; [`app/remote/`](backend/app/remote/) isolates visitor gateway logic |
| [`frontend/`](frontend/) | React 19 + TypeScript workspace, [`src/guest/`](frontend/src/guest/) standalone visitor app, and browser QA scripts |
| [`desktop/`](desktop/) | Windows WebView2 client, per-user installer, packaging scripts, and upgrade verification |
| [`plugins/`](plugins/) · [`mcp/`](mcp/) | Local tool plugins and isolated Fetch MCP environment |
| [`config/`](config/) · [`examples/`](examples/) | Copyable config templates, synthetic sample texts, and Caddy / Cloudflare tunnel examples |
| [`deploy/server/`](deploy/server/) | Independent account server Dockerfile, Compose stack, templates, reverse-proxy example, and recovery checks |
| [`scripts/`](scripts/) · [`.github/`](.github/) | Launchers, offline doc link checker, contribution templates, and GitHub Actions workflows |
| [`docs/`](docs/README.md) | User guides, technical references, verification records, interactive HTML overview, and [archives](docs/archive/README.md) |

## Documentation & Development

| Category | Key Links |
| --- | --- |
| **Guides & Deployment** | [Windows Guide](docs/desktop/guide.md) · [Model Settings](docs/desktop/model-services.md) · [Remote Access](docs/desktop/remote-access.md) · [Server Deployment](deploy/server/README.md) · [Verification & Limits](docs/desktop/verification.md) |
| **Architecture & Extensions** | [Dev Hot-Reload Setup](docs/development/getting-started.md#development) · [Components & Protocols](docs/reference/components.md) · [Agent, Search & Approvals](docs/agent/modernization.md) · [MCP Connections](docs/reference/components.md#mcp-connections) · [Plugin Authoring](docs/development/plugin-authoring.md) |
| **Memory & Research** | [Knowledge Map](docs/memory-workspace/knowledge-map.md) · [Chinese Retrieval Evals](docs/memory-workspace/automatic-memory.md) · [Product Research](docs/memory-workspace/research.md) · [Repository Layout & Migrations](docs/development/repository-layout.md) |
| **Testing & Governance** | [Testing Strategy](docs/development/testing-strategy.md) · [Contributing](CONTRIBUTING.md) · [Project Workflow Rules](AGENTS.md) · [Cache Maintenance](docs/desktop/cache.md) · [Third-Party Notices](desktop/NOTICE.md) |

> [!NOTE]
> **Branch & Release Discipline**: Active development happens on `test`; `run` is the verified stable branch. Every push must pass [Quality](.github/workflows/quality.yml) checks for its exact commit SHA before promoting to `run`. Always [back up data and configuration](docs/desktop/architecture.md#验证与恢复) before upgrading an existing workspace, and keep personal configs, databases, model weights, tunnel credentials, and build outputs out of Git.

---

<div align="center">

[Documentation Index](docs/README.md) · [Project Deep Dive (HTML)](docs/AgentDemo-项目介绍.html) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

</div>
