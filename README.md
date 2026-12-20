# AgentDemo

**个人记忆工作区 · 2.3.3**　[使用指南](docs/desktop/guide.md) · [服务器部署](deploy/server/README.md) · [远程访问](docs/desktop/remote-access.md) · [从源码启动](docs/development/getting-started.md#local-setup) · [文档总览](docs/README.md) · [参与贡献](CONTRIBUTING.md)

把文件、对话和长期记忆放在一起。可以在 Windows 客户端或本机浏览器里提问，按引用核对原文，从知识图谱回到最初的记录。没有模型密钥也可以导入文字、做本地摘录、查看资料之间的关系。

[![Quality](https://github.com/u2piaaa/AgentDemo/actions/workflows/quality.yml/badge.svg?branch=run)](https://github.com/u2piaaa/AgentDemo/actions/workflows/quality.yml?query=branch%3Arun) · [更新记录](CHANGELOG.md) · [验证与限制](docs/desktop/verification.md) · [安全反馈](SECURITY.md)

[从人物查到家族、器物和地方史](docs/memory-workspace/field-notes.md) · [看家徽、族语和同名条目](docs/memory-workspace/house-clues.md) · [查家族往来和地点](docs/memory-workspace/family-links.md) · [查人物在某一时期的职务](docs/memory-workspace/tenure.md) · [按出处查同名人物](docs/memory-workspace/single-source.md) · [跨搜索对照多份资料](docs/memory-workspace/comparison.md) · [从正文查人物、家族与地点](docs/memory-workspace/body-atlas.md) · [正文图谱实施和验证记录](docs/memory-workspace/body-atlas-verification.md)

**让 Agent 跨文档找依据**　[试问一个服务的下游由谁负责](docs/memory-workspace/graph-context.md) · [准备两份练习文件](examples/README.md#跨文档检索) · [查看对照实验和限制](docs/memory-workspace/graph-context-verification.md)

## 本机使用

1. 从本地已核验的 `AgentDemo-Setup.exe` 安装，或参考 [Windows 构建说明](docs/desktop/architecture.md) 从源码生成安装包。仓库只提供源码、示例和文档。
2. 双击桌面的 **AgentDemo** 或 **AgentDemo 网页版**。两个入口共用一个工作区。Windows 安装版支持免注册进入，可另设启动密码。关窗后仍可从托盘恢复或退出。
3. 试用 [两份检修日志](examples/README.md) 或在「知识图谱」里点「试画图谱」。需要生成式回答时，从输入框旁的模型菜单打开[模型设置](docs/desktop/model-services.md)。

默认仅监听本机。**工作区设置 → 远程访问** 可以主动邀请其他网络的访客。默认选 Cloudflare。也可手动选 [tunnl.gg 或 localhost.run 临时地址](docs/desktop/remote-access.md#用-windows-自带的-openssh-开启备用地址)或使用自管 HTTPS 隧道。核对时长、模型和第三方数据去向，确认开启后分开发送网址和一次性安全码。访客只能使用各自的临时内容。不要将隧道指向本机工作区的 5173、8000 或数据库端口。参见[操作与数据边界](docs/desktop/remote-access.md)。

## 自己开一台长期服务器

希望在不同设备上登录同一个账号时，可按[服务器指南](deploy/server/README.md)在自己的 Linux 主机部署独立工作区。准备 Docker Engine 28 以上、Compose 和 Python 3.11 以上。在稳定版检出目录中执行以下步骤。

```sh
cd deploy/server
python3 init.py
docker compose up --build --detach --wait
docker compose exec app python -m app.server create-user reader
```

在服务器本机打开 [127.0.0.1:8787](http://127.0.0.1:8787/)，其他设备用 [SSH 或私网 HTTPS](deploy/server/README.md#从另一台电脑打开)。管理员在主机上建号并按需配置服务。服务器有自己的数据库，不会自动同步你的桌面资料。参见[实施与验收](docs/development/server-verification.md)。

## Local setup

For a source checkout, follow the [first installation guide](docs/development/getting-started.md#first-installation). It covers PostgreSQL 16 with pgvector, a dedicated login, the private `backend/.env`, migrations, locked Python and Node dependencies, and the production frontend build. **Source deployments use account sign-in**. The Windows launcher adds the verified local identity and the owner-only sharing panel. A separate [visitor console](docs/desktop/remote-access.md#从源码单独运行访客入口) works with an existing HTTPS tunnel without running the personal workspace.

After setup, check the workspace and start it from the repository root.

```powershell
.\Start-AgentDemo.ps1 -Check
.\Start-AgentDemo.ps1
```

Open [the local workspace](http://127.0.0.1:5173/). [Configure providers](docs/development/getting-started.md#model-configuration) with your own endpoints and credentials. External models, search, MCP and relays are optional. Review the [data flows](docs/desktop/api-review.md) before enabling them.

## Repository layout

| 目录 | 负责内容 |
| --- | --- |
| [backend](backend/) | FastAPI、LangGraph、检索、数据库迁移和测试。[访客服务](backend/app/remote/) 与个人 API 分离 |
| [frontend](frontend/) | React 工作区、[独立访客页](frontend/src/guest/) 和浏览器验收 |
| [desktop](desktop/) | Windows 客户端、安装程序、打包与升级验证 |
| [plugins](plugins/) · [mcp](mcp/) | 本地工具和独立的 Fetch 运行环境 |
| [config](config/) · [examples](examples/) | 可复制配置、试用资料、隧道转发示例 |
| [deploy/server](deploy/server/) | 账号服务器、独立数据库、配置模板、反代示例与恢复检查 |
| [scripts](scripts/) · [.github](.github/) | 开发命令、贡献模板与质量检查 |
| [docs](docs/README.md) | 使用、开发、接口、发布记录和[历史归档](docs/archive/README.md) |

## Development

- [源码部署与热更新](docs/development/getting-started.md#development) · [模块与接口](docs/reference/components.md) · [目录调整与旧路径](docs/development/repository-layout.md)
- [Agent、搜索与审批](docs/agent/modernization.md) · [MCP 配置](docs/reference/components.md#mcp-connections) · [插件开发](docs/development/plugin-authoring.md)
- [知识图谱](docs/memory-workspace/knowledge-map.md) · [中文检索评估](docs/memory-workspace/automatic-memory.md) · [参考产品研究](docs/memory-workspace/research.md)
- [测试命令](docs/development/testing-strategy.md) · [项目协作规则](AGENTS.md) · [统一清理目录](docs/desktop/cache.md) · [第三方声明](desktop/NOTICE.md)

开发分支为 `test`，稳定分支为 `run`。每次推送都需核对对应提交的 GitHub Actions 结果。已有工作区升级前请先[备份资料与配置](docs/desktop/architecture.md#验证与恢复)。不要把个人设置、数据库、模型、隧道凭证或构建产物放进 Git。
