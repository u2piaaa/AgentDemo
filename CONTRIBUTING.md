# 参与 AgentDemo 开发

[项目首页](README.md) · [文档导航](docs/README.md) · [仓库协作规则](AGENTS.md) · [安全问题](SECURITY.md)

## 反馈问题

- 普通故障和改进建议可在 [Issues](https://github.com/u2piaaa/AgentDemo/issues) 中搜索或新建。可预览[故障表单](.github/ISSUE_TEMPLATE/bug_report.yml)和[建议表单](.github/ISSUE_TEMPLATE/feature_request.yml)。写明版本或提交号、使用入口、最短重现步骤、预期与实际结果。
- 遇到搜索、记忆或工具问题，请注明模型选择、资料范围、是否启用工具以及审批结果。用虚构的工单、项目名和示例文本复现，不要上传聊天导出、访问令牌、远程邀请地址、安全码、原始日志或私人截图。
- 可能涉及越权、凭据泄露或未授权执行时，请按[安全报告说明](SECURITY.md)联系维护者。

## 准备改动

1. 以 `test` 为开发基线。外部贡献者可以从自己的分支向上游 `test` 发起拉取请求。`run` 用于已验证的稳定版本。
2. 已有本地检出时，先确认 `git worktree list`、`git branch --show-current` 和 `git status --short --branch`。按[源码启动指南](docs/development/getting-started.md#local-setup)配置本机环境。默认测试可以使用模拟服务，无须提供个人模型密钥。
3. 修复故障时先保留能复现旧行为的最小样例，再补自动化回归。对用户可见的改动，检查真实页面或客户端中的完整操作。区分模拟调用、本机实际运行和外部服务验证。
4. 改动工作流时保留既有资料范围、工具确认和审计。新增工具经 `ToolExecutor` 执行。维护聊天流事件和旧会话重载行为。参见[组件说明](docs/reference/components.md)和[工具接入](docs/development/plugin-authoring.md)。

首次运行可先试用[两份合成日志](examples/README.md)。源码部署若暂不接入 MCP，在 `backend/.env` 设置 `MCP_CLIENT_ENABLED=false`，避免启动时尝试查找尚未安装的 Fetch 程序。启用时参照[独立 Fetch 环境与私有配置](docs/reference/mcp-compatibility.md#client-mode)。

## 选择本地检查

以下是新开发环境中的起步检查。按改动补跑[测试策略](docs/development/testing-strategy.md)中对应的回归。需要数据库时使用已迁移的独立测试库，核对 `TEST_DATABASE_URL` 和应用数据库地址，避免测试读写个人工作区。

改文档或调整目录时，在仓库根目录执行 `python -B scripts/check_docs.py`。这个[离线检查](scripts/check_docs.py)使用 Python 标准库核对本机启动文件、链接路径、大小写和章节锚点。

在 `backend/` 下可先跑静态检查和无需数据库的配置、文档与记忆提取用例。

```console
uv sync --locked --extra dev --python 3.14.11
uv run --locked --extra dev ruff check app tests scripts
uv run --locked --extra dev pytest -q tests/test_repository_layout.py tests/test_memory_extract.py
```

在 `frontend/` 下使用 Node.js 24 LTS（24.15.0 或更新的 24.x）和提交的锁文件。

```console
npm ci
npm test
npm run build
```

Windows 构建与升级另见[桌面端维护说明](docs/desktop/architecture.md)。临时检查和缓存统一放在主工作树忽略的 `.local/cleanup/` 下，按[缓存说明](docs/desktop/cache.md)定位。请勿把真实配置、测试凭据、下载的模型、依赖目录、日志或安装包加入提交。

## 提交与发布

- 按[拉取请求模板](.github/pull_request_template.md)写清用户能观察到的变化、复现步骤、已运行检查及未验证项。涉及数据或配置时说明迁移、第三方数据流和回退方法。
- 产品改动同步更新使用说明和过程记录，并从[项目介绍](docs/AgentDemo-项目介绍.html#delivery-rule)链接交付证据。调整路径后检查[文档导航](docs/README.md)、相对链接和离线生成脚本。
- 维护者每轮先核对 `test` 与 `run` 的 Actions 状态。合入 `test` 后跟踪该提交的 [Quality](.github/workflows/quality.yml) 及其他必要检查。通过后才可合入 `run`，并单独核对 `run` 的同一提交。遇到失败先查作业、步骤和日志，在 `test` 修复并复测。详见[发布流程](docs/development/release-operations.md)与[持续集成规则](AGENTS.md#github-actions-on-every-iteration)。
