# 仓库入口与文档迁移记录

2026 年 12 月 18 日 · 起点 [`5d4b8db`](https://github.com/u2piaaa/AgentDemo/tree/5d4b8db8a2ae992aa961a2047cd819e7f4b14bf2) · [文档目录](../README.md) · [项目介绍](../AgentDemo-项目介绍.html#delivery-rule)

## 为什么调整

原来的 `docs/` 顶层并列放着 18 份文件，包含当前测试命令、旧任务板、演示和面试资料。使用者难以判断应按哪个版本操作，贡献者要在长篇项目介绍里找测试入口。现在从项目首页选择安装或源码启动，从文档目录按任务进入操作指南、技术参考和历史资料。

## 对照与选择

| 查阅的官方仓库快照 | 可核对的做法 | 在 AgentDemo 中的取舍 |
| --- | --- | --- |
| [AnythingLLM 项目说明](https://github.com/Mintplex-Labs/anything-llm/blob/f4634c2aa8dd71d0c7387972b73fdb24f6df8d78/README.md) · [贡献说明](https://github.com/Mintplex-Labs/anything-llm/blob/f4634c2aa8dd71d0c7387972b73fdb24f6df8d78/CONTRIBUTING.md) | 分列前端、服务端和文档处理职责，单独说明问题反馈和开发准备。 | 保留本仓库的模块边界，提供[组件说明](../reference/components.md)和[贡献入口](../../CONTRIBUTING.md)。 |
| [Cherry Studio 首页](https://github.com/CherryHQ/cherry-studio/blob/9ef321d34e58aaabea2e9d241e43ba3d4c4f0036/README.md) · [开发环境指南](https://github.com/CherryHQ/cherry-studio/blob/9ef321d34e58aaabea2e9d241e43ba3d4c4f0036/docs/dev/contrib/development.md) | 桌面应用的用户入口与开发准备分开。 | 安装和双击启动保留在[使用指南](../desktop/guide.md)，开发者从[源码指南](getting-started.md)进入。 |
| [Khoj 首页](https://github.com/khoj-ai/khoj/blob/f687d204ffdd3df37a1f5e20452e92bc2ab12dd8/README.md) | 说明浏览器、桌面等访问方式，分别链接自行部署和参与贡献的指引。 | 明确本机访问条件，将配置边界和反馈渠道放在容易找到的位置。 |

## 从旧路径找到新位置

下表中的旧路径均相对 `docs/`，文件名保持不变。

| 原文件 | 新位置 |
| --- | --- |
| `testing-strategy.md`、`final-regression-checklist.md`、`release-operations.md`、`plugin-authoring.md` | [开发与验证](../README.md#开发与验证)，位于 `development/` |
| `agent-architecture-roadmap.md`、`authentication.md`、`frontend-workspace.md`、`mcp-compatibility.md`、`rag-memory.md`、`task-execution.md` | [模块参考](../reference/)，位于 `reference/` |
| `agent-task-board.md`、`upgrade-2026-10.md` | [旧任务板与升级记录](../archive/README.md)，位于 `archive/` |
| `AgentDemo-项目说明.docx`、`AgentDemo-项目说明-slides.html` | [演示资料](../archive/presentations/)，位于 `archive/presentations/` |
| `AgentDemo-Agent开发面试手册.docx`、`AgentDemo-Agent开发面试手册.md` | [面试资料](../archive/interview/)，位于 `archive/interview/` |

[项目介绍](../AgentDemo-项目介绍.html)、[2.0 离线交付报告](../AgentDemo-2.0-交付报告.html)、`desktop/`、`agent/` 和 `memory-workspace/` 保留原入口。迁移时按源文件和目标文件的新位置重算相对链接，保留指向旧提交的 GitHub 链接。旧书签若指向已移动的分支路径，需按表更新。幻灯片与配套 Word 文档放在同一目录。

## 源码启动入口

首次使用时按[源码指南](getting-started.md#first-installation)准备数据库、迁移和前端构建。仓库根目录的 [Start-AgentDemo.ps1](../../Start-AgentDemo.ps1) 保留旧命令和快捷方式，将参数转交给 [scripts/Start-AgentDemo.ps1](../../scripts/Start-AgentDemo.ps1)。它在 `backend/` 目录调用[本机服务](../../backend/app/local_server.py)。把根脚本单独复制到别处会丢失这些相对路径。

`-Check` 会核对前端入口、监听端口和数据库版本。模型服务与工具连通性需另行验证。只使用本地摘录时，源码部署可在 `backend/.env` 中设置 `MCP_CLIENT_ENABLED=false`，跳过未安装的 Fetch。安装版有独立的运行环境。

## 源码部署的 MCP 配置

示例从仓库根目录移到 [`config/mcp.servers.example.json`](../../config/mcp.servers.example.json)。新配置复制成 `config/mcp.servers.json`，在 `backend/.env` 中设置 `MCP_CONFIG_PATH=../config/mcp.servers.json`。已有根目录私有文件的用户仍可显式指定 `MCP_CONFIG_PATH=../mcp.servers.json`。相对命令路径按 JSON 所在目录解析，搬动私有文件前先看[迁移示例](../reference/mcp-compatibility.md#client-mode)。独立安装版按[模型与工具设置](../desktop/model-services.md)操作。

## 核验与回退

从仓库根目录执行 `python -B scripts/check_docs.py` 检查文档。在 `backend/` 下执行 `uv run --locked --extra dev pytest -q tests/test_repository_layout.py` 可同时复查配置读取和链接示例。两项检查都无需数据库。2026 年 12 月 18 日，Windows 上的 Python 3.12.8 与 3.14.11 分别通过原有 9 个用例。随后加入个人配置隔离与命名隧道规则验证，两种解释器均通过 11 项。

- **链接规则**　[脚本](../../scripts/check_docs.py)核对 Markdown 行内链接、HTML 本地导航和问题表单中的稳定分支入口。校验文件名大小写、中文路径、显式锚点与本仓库使用的 GitHub 标题锚点。首次与独立 Markdown 解析器交叉核对时发现三条跨行标题链接漏检，已加[回归样例](../../backend/tests/test_repository_layout.py)。代码示例和旧提交绝对链接保留原样。检查不访问外部站点，也不执行网页脚本。
- **路径与展示**　检查 Markdown 和 HTML 的本地链接及章节锚点。两份 Word 文件与基线逐字节相同。Chrome 159 离线打开项目介绍，核对 1366、375 和 320 像素宽度下的导航，往返 2.0 报告，并在第 16 张幻灯片核对配套 Word 路径。Node 24.24.0 运行 `node frontend/qa/delivery-report.mjs`，原报告的交互、链接、布局与无障碍检查通过。详见[测试策略](testing-strategy.md#offline-delivery-report)。
- **启动验证**　在含中文、空格和方括号的临时目录复制公开文件，分别用 Windows PowerShell 和 PowerShell 7 从其它工作目录调用两个启动脚本。临时 Python 入口核对工作目录、默认及自定端口、`-Check` 和失败退出，未启动数据库或个人工作区。移走任一启动文件，原检查仍通过，因为命令在代码块中。现已单独校验启动文件、访客命令、配置说明和构建入口的文件名与文件类型。
- **Windows 构建入口**　实际依赖要求 Node.js 24.15.0 或更新的 24.x，已对齐首次安装和发布说明。修复 `Push-Location` 将路径中的方括号解释为通配符的问题。Windows PowerShell 5.1 和 PowerShell 7.7.0 使用同一含中文、空格和方括号的路径执行构建脚本，通过临时 Python 命令核对首次调用的工作目录、失败退出及调用方目录恢复。完整打包在开发树中另行验证。
- **干净构建**　用 `git write-tree` 和 `git archive` 导出待提交文件。初次构建有一个访客 HTML 文件因工作树换行符产生空行差异。使用 [Git 属性](../../.gitattributes) 统一网页入口和公开 SVG 后，干净目录执行 `npm ci`、`npm run build` 生成的全部 14 个文件与发布构建逐字节一致。另在干净目录按锁文件准备 Python 3.12 环境，用两个启动脚本的 `-Check` 连接已迁移的隔离 PostgreSQL 库，分别在 Windows PowerShell 5.1 和 PowerShell 7 通过。
- **配置解析**　在独立临时目录用示例和合成配置验证默认路径、新私有文件与原根目录私有文件。另用 Linux/macOS 样式的命令路径复测私有配置。各项均解析为仓库下的预期 Fetch 路径。随后在没有 Fetch 解释器的隔离目录模拟首次发现，复现了 `FileNotFoundError`。关闭 MCP 客户端后没有发现请求，私有配置也不会被读取。测试未连接外部服务或使用个人令牌。
- 仓库提供两份[问题表单](../../.github/ISSUE_TEMPLATE/)、[拉取请求模板](../../.github/pull_request_template.md)和[安全说明](../../SECURITY.md)。本地只验证模板结构和链接，实际展示取决于 GitHub 默认分支和仓库设置。
- 文档归类不会迁移数据库、重写个人配置或新增外部服务。仅回退文档时，在 `test` 一并恢复文件位置和所有引用它们的导航、脚本与校验规则，复查链接后按[发布流程](release-operations.md)推进。不要删除历史资料或回滚业务数据库。
