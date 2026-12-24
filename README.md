<div align="center">

<img src="frontend/public/mark.svg" width="84" height="84" alt="AgentDemo Logo" />

# AgentDemo

**本地优先的个人 AI 记忆工作区**

把资料、对话、长期记忆、正文知识图谱与受控工具执行放进同一个可追溯工作区。<br />
无需模型密钥即可导入文本、按原文摘录核对依据，并从图谱一键回到最初的句子。

<p>
  <strong>简体中文</strong> ·
  <a href="README.en.md">English</a> ·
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
  <a href="#核心特性">核心特性</a> ·
  <a href="#使用方式对比">使用方式</a> ·
  <a href="#系统架构">系统架构</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#五分钟无密钥体验">无密钥体验</a> ·
  <a href="#仓库结构">仓库结构</a> ·
  <a href="docs/README.md">文档总览</a> ·
  <a href="CHANGELOG.md">更新记录</a>
</p>

</div>

---

> [!TIP]
> **零密钥即可上手**：安装或启动后默认不开启任何外部模型、联网搜索或远端中继。您可以直接导入本地文本、使用「本地摘录」定位原句、浏览正文词云与关系图，并在需要生成式回答时再按需接入自己的云端或本地模型。

## 核心特性

| 能力领域 | 核心体验 |
| --- | --- |
| **本地优先记忆工作区** | 导入 TXT、Markdown 与可提取文本的 PDF，按空间与来源标签管理版本；结合关键词、向量与自动长期记忆摘要，答案与引文可随时回溯原文。 |
| **正文知识图谱与主题词云** | 从文章正文分批提取实体词云与有向关系图，清晰区分**明确表达（实线）**与**同段共现（虚线）**；支持家族线索、历史任职、单篇限定与最多 8 份资料的跨搜索对照阅读。 |
| **跨文档关联检索（2.3.3）** | 提问时沿正文关系或 `[[资料名]]` / `《资料名》` 明确引用跨文档补查下一份原文，成组保留双份可回读依据；支持部分紧邻追问，后台任务重试时自动复核资料位置与版本。 |
| **受控工具执行与 MCP 生态** | 基于 LangGraph 编排对话与工具流程，所有本地插件、联网搜索、Fetch MCP 与 GitHub MCP 均经由 `ToolExecutor` 统一执行参数校验、用户审批、超时控制、输出限流与审计落库。 |
| **自带模型与按服务限流** | 兼容 Chat Completions、Responses、Messages 协议；支持主/副服务、纯本地回环模型、多模型对照与按服务配置输入上下文字符上限（`context_max_chars`）。 |
| **后台任务、调度与灵活分享** | 支持持久化后台任务、一次性/间隔/每日定时调度与租约恢复；Windows 版提供一键开启的隔离访客入口，同时支持在 Linux 主机独立部署多账号服务器。 |

## 使用方式对比

| 使用方式 | 适用场景 | 入口与部署 | 账号与数据归属 | 需要外部密钥？ |
| --- | --- | --- | --- | --- |
| **Windows 个人工作区** | 单机日常使用、桌面与浏览器无缝切换 | 运行已核验的 `AgentDemo-Setup.exe`，双击 **AgentDemo** 或 **AgentDemo 网页版** | 本机独立工作区，免注册自动绑定当前 Windows 用户（可设启动密码） | 否（可选） |
| **独立账号服务器** | 多设备长期访问、给受信任成员分别建号 | Linux x86-64 + Docker Compose（[`deploy/server`](deploy/server/README.md)） | 服务器独立 PostgreSQL，管理员在主机 CLI 建号，各账号隔离 | 否（可选） |
| **临时远程访客入口** | 短时间邀请跨网络访客试用文档检索与图谱 | Windows 客户端「工作区设置 → 远程访问」 | 每次生成一次性安全码，访客仅使用各自的临时空间，与个人资料完全隔离 | 否（可选） |
| **源码开发与定制** | 二次开发、编写插件、接入自定义 MCP 或运行测试 | 源码检出 + `Start-AgentDemo.ps1` 或热更新模式 | 本地 PostgreSQL 16 + pgvector，使用本机账号登录 | 否（可选） |

## 系统架构

AgentDemo 将**访问权限校验（API 层）**、**状态流转与规划（Runtime 层）**以及**安全审批与审计（ToolExecutor 层）**拆分为三条清晰边界，前台流式对话与后台定时任务共享同一套运行时。

```mermaid
flowchart TB
    subgraph clients["使用入口"]
        win["Windows 客户端 / 本机浏览器"]
        srv["独立账号服务器网页"]
        guest["独立访客页 · 临时隔离空间"]
    end

    subgraph api["接口与门禁 · FastAPI"]
        route["REST API 与 SSE 事件流 · 鉴权与资源归属校验"]
        vgate["独立访客网关 · 一次性安全码"]
    end

    subgraph core["运行时编排"]
        rt["AgentRuntime · LangGraph 状态图"]
        sched["TaskScheduler · 后台队列 / 租约 / 定时调度"]
    end

    subgraph cap["核心能力层"]
        rag["RAG · 记忆摘要 · 正文图谱与关联检索"]
        gw["ModelGateway · 多协议模型路由"]
        exec["ToolExecutor · 校验 / 审批 / 超时 / 审计"]
    end

    subgraph infra["存储与外部扩展"]
        db[("PostgreSQL 16 + pgvector")]
        llm["外部 API 或本机回环模型 · 可选"]
        tools["本地插件 · Web Search · Fetch / GitHub MCP · 可选"]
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
    exec -.->|"工具调用与审批审计"| db
    gw --> llm
    exec --> tools
```

<details>
<summary>查看对话核心接口与 SSE 事件契约</summary>

- 主对话流：`POST /api/conversations/chat/stream`
- 审批确认续跑：`POST /api/conversations/chat/confirm/stream`
- 公开 SSE 事件契约：`status`、`plan`、`tool_call`、`tool_result`、`token`、`done`、`error`
- 架构详解与离线可读图解请见 [模块与协议参考](docs/reference/components.md) 与 [项目全解（HTML）](docs/AgentDemo-项目介绍.html)。

</details>

## 快速开始

### 1. Windows 本机使用

1. 使用本地已核验的 `AgentDemo-Setup.exe` 安装，或参考 [Windows 构建说明](docs/desktop/architecture.md) 从源码自行生成安装包（仓库只提供源码、示例与文档）。
2. 双击桌面的 **AgentDemo** 或 **AgentDemo 网页版**。两个入口共用同一工作区，支持免注册进入与可选启动密码，关闭窗口后仍可从系统托盘恢复或彻底退出。
3. 导入示例资料或在「知识图谱」中点击「试画图谱」。需要生成式回答时，从输入框旁的模型菜单打开 [模型设置](docs/desktop/model-services.md)。

> 更多安装与日常操作说明见 [Windows 使用指南](docs/desktop/guide.md)。

### 2. 部署独立账号服务器（Linux + Docker Compose）

希望在多台设备长期登录同一个工作区时，可在自管 Linux 主机部署独立账号服务器（需 Docker Engine 28+、Compose 与 Python 3.11+）。在稳定版检出目录中执行：

```sh
cd deploy/server
python3 init.py
docker compose up --build --detach --wait
docker compose exec app python -m app.server create-user reader
```

完成后在服务器本机访问 `http://127.0.0.1:8787/`，其他设备可通过 [SSH 端口转发或私网 HTTPS 反代](deploy/server/README.md#从另一台电脑打开) 接入。服务器拥有独立数据库与账号体系，**不会自动同步桌面端资料**。完整配置、备份与恢复演练见 [服务器部署指南](deploy/server/README.md) 与 [实施与验收记录](docs/development/server-verification.md)。

### 3. 开启临时远程访客访问（Windows 桌面版）

个人工作区默认仅监听本机回环地址。需要邀请其他网络的人短暂体验时，可在桌面端打开 **工作区设置 → 远程访问**：

- 默认支持 **Cloudflare 临时地址**，也可手动切换基于 Windows 自带 OpenSSH 的 [tunnl.gg 或 localhost.run 备用地址](docs/desktop/remote-access.md#用-windows-自带的-openssh-开启备用地址)，或接入已有的自管 HTTPS 隧道。
- 开启前核对时长、访客模型与第三方数据去向，确认后**分开发送访客网址与一次性安全码**。
- 访客仅能访问各自的临时空间，无法读取个人知识库、账号或本机工具。切勿将隧道指向 `5173`、`8000` 或数据库端口。
- 详见 [远程访问操作与数据边界](docs/desktop/remote-access.md)；源码用户也可参考 [单独运行访客入口](docs/desktop/remote-access.md#从源码单独运行访客入口)。

### 4. 从源码构建与运行

开发者请先按 [首次安装指南](docs/development/getting-started.md#first-installation) 完成环境准备（PostgreSQL 16 + pgvector、专用数据库账号、私有 `backend/.env`、数据库迁移、锁定 Python/Node 依赖及前端生产构建）。**源码部署采用账号密码登录**。

完成初始化后，在仓库根目录执行自检与启动：

```powershell
.\Start-AgentDemo.ps1 -Check
.\Start-AgentDemo.ps1
```

随后在浏览器打开 `http://127.0.0.1:5173/`。如需接入模型、向量化、重排、联网搜索或 MCP，请参考 [模型与服务配置](docs/development/getting-started.md#model-configuration)，启用外部服务前建议先核对 [第三方调用与数据流核查](docs/desktop/api-review.md)。

## 五分钟无密钥体验

仓库内置合成示例文件，不配置任何 LLM 密钥即可体验核心能力：

1. **跨文档关联检索**：在「我的空间」新建空间并导入 [`架构说明.txt`](examples/graph-context/架构说明.txt) 与 [`值班名册.txt`](examples/graph-context/值班名册.txt)，选择「本地摘录」，提问「**北岸服务所依赖的服务由谁负责？**」，展开双份关联依据并点击定位原文。详情见 [关联检索练习](docs/memory-workspace/graph-context.md) 与 [示例说明](examples/README.md#跨文档检索)。
2. **精确工单核对与试画图谱**：导入 [两份合成检修日志](examples/README.md#按工单查原文) 核对 `TK-7810` 与 `TK-78101` 的精确匹配与缺项提示，或在「知识图谱」中点击「试画图谱」零门槛体验实体关系抽取。

<details>
<summary>展开查看全部「记忆工作区与正文图谱」专题演练（10 篇指南与验收记录）</summary>

| 场景主题 | 指南与练习 | 过程、实验与验证 |
| --- | --- | --- |
| 跨文档关联检索与任务续接 | [试问一个服务的下游由谁负责](docs/memory-workspace/graph-context.md) | [对照实验与限制](docs/memory-workspace/graph-context-verification.md) |
| 从人物查到家族、器物与地方史 | [练习《沿海纪事》](docs/memory-workspace/field-notes.md) | [验证与回退](docs/memory-workspace/field-notes.md#验收记录) |
| 家族词云、家徽、族语与同名条目 | [试读《潮汐手札》](docs/memory-workspace/house-clues.md) | [实现取舍与检查](docs/memory-workspace/house-clues.md#实现与取舍) |
| 家族往来（联姻/宣战）与封地地点 | [跟着一封信试用](docs/memory-workspace/family-links.md) | [识别方法与验证](docs/memory-workspace/family-links.md#验证记录) |
| 区分时任、曾任与现任历史职务 | [核对人物在某一时期的职务](docs/memory-workspace/tenure.md) | [验证记录](docs/memory-workspace/tenure.md#验证记录) |
| 按单篇出处排查同名人物 | [只看此文与版本核验](docs/memory-workspace/single-source.md) | [单篇测试与回退](docs/memory-workspace/single-source.md#验证记录) |
| 跨搜索多文档对照阅读（最多 8 份） | [跨搜索对照多份资料](docs/memory-workspace/comparison.md) | [选段方法与验证](docs/memory-workspace/comparison.md#验证记录) |
| 正文词云、关系图与沿途依据 | [从正文查人物、家族与地点](docs/memory-workspace/body-atlas.md) | [正文图谱实施与验收记录](docs/memory-workspace/body-atlas-verification.md) |

</details>

## 安全与数据边界

> [!IMPORTANT]
> **“本地优先”意味着状态、资料、任务与工具审计默认保存在您的本地实例和数据库中**；当您主动开启外部对话模型、Embedding、重排、联网搜索、MCP 或临时远程中继时，对应请求内容会发往您自行选定的服务方。

- **默认不对外暴露**：个人 API、开发服务与数据库端口仅绑定回环地址；远程访客默认关闭且不随重启自动恢复。
- **工具审批与审计**：文件读取、网页抓取与外部 MCP 工具均经由 `ToolExecutor` 执行参数校验、确认拦截与落库审计。
- **隐私与漏洞反馈**：启用第三方能力前请先核对 [第三方调用与数据流](docs/desktop/api-review.md)；发现安全隐患请勿公开提交 Issue，按 [安全报告说明](SECURITY.md) 私下反馈。

## 仓库结构

| 目录 | 负责内容 |
| --- | --- |
| [`backend/`](backend/) | FastAPI、LangGraph 运行时、RAG 检索、正文图谱、数据库迁移与测试；[`app/remote/`](backend/app/remote/) 独立承载访客服务 |
| [`frontend/`](frontend/) | React 19 + TypeScript 工作区、[`src/guest/`](frontend/src/guest/) 独立访客页与浏览器自动化验收脚本 |
| [`desktop/`](desktop/) | Windows WebView2 客户端、安装程序、打包流程与升级验证 |
| [`plugins/`](plugins/) · [`mcp/`](mcp/) | 本地工具插件与独立的 Fetch MCP 运行环境 |
| [`config/`](config/) · [`examples/`](examples/) | 可复制配置模板、合成试用资料、Caddy / Cloudflare 隧道示例 |
| [`deploy/server/`](deploy/server/) | 独立账号服务器镜像、Compose 编排、配置模板、反代示例与恢复演练 |
| [`scripts/`](scripts/) · [`.github/`](.github/) | 启动与文档离线校验脚本、贡献模板与 GitHub Actions 质量工作流 |
| [`docs/`](docs/README.md) | 使用指南、开发参考、验收记录、项目全解 HTML 与 [历史归档](docs/archive/README.md) |

## 文档索引与开发协作

| 分类 | 推荐阅读 |
| --- | --- |
| **使用与配置** | [Windows 使用指南](docs/desktop/guide.md) · [模型与服务配置](docs/desktop/model-services.md) · [远程访问](docs/desktop/remote-access.md) · [服务器部署](deploy/server/README.md) · [验证与限制](docs/desktop/verification.md) |
| **架构与扩展** | [源码部署与热更新](docs/development/getting-started.md#development) · [模块与接口](docs/reference/components.md) · [Agent、搜索与审批](docs/agent/modernization.md) · [MCP 配置](docs/reference/components.md#mcp-connections) · [插件开发](docs/development/plugin-authoring.md) |
| **记忆与研究** | [知识图谱设计](docs/memory-workspace/knowledge-map.md) · [中文检索评估](docs/memory-workspace/automatic-memory.md) · [参考产品研究](docs/memory-workspace/research.md) · [目录调整与旧路径](docs/development/repository-layout.md) |
| **测试与规范** | [测试策略](docs/development/testing-strategy.md) · [参与贡献](CONTRIBUTING.md) · [项目协作规则](AGENTS.md) · [统一清理目录](docs/desktop/cache.md) · [第三方组件声明](desktop/NOTICE.md) |

> [!NOTE]
> **分支与发布纪律**：开发分支为 `test`，稳定分支为 `run`。每次推送均需核对对应提交的 [Quality 工作流](.github/workflows/quality.yml) 结果，通过后方可合入 `run`。升级已有工作区前请先 [备份资料与配置](docs/desktop/architecture.md#验证与恢复)，切勿将个人设置、数据库、模型权重、隧道凭证或构建产物提交至 Git。

---

<div align="center">

[文档总览](docs/README.md) · [项目全解（HTML）](docs/AgentDemo-项目介绍.html) · [更新记录](CHANGELOG.md) · [参与贡献](CONTRIBUTING.md) · [安全反馈](SECURITY.md)

</div>
