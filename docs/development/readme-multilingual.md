# 多语言 README 改版与验收记录

2026 年 12 月 24 日 · 起点 [`ce35ade`](https://github.com/u2piaaa/AgentDemo/tree/ce35ade14e9bcd6134de292c738eb3a17e8eb888) · [项目首页](../../README.md) · [文档目录](../README.md) · [项目介绍](../AgentDemo-项目介绍.html#delivery-rule)

## 背景与目标

改版前的根目录 `README.md` 存在以下阅读障碍：

- 顶部将版本、10 篇内存工作区专题链接与简介混排成多行密集超链接，首次访问者难以在几秒内建立对 AgentDemo 定位、使用形态和架构的全貌。
- 文档中段和后半段混杂了中文与英文小节（如前半段使用「本机使用」「自己开一台长期服务器」，后半段转为 `Local setup`、`Repository layout`、`Development`），缺少面向不同语言读者的完整版本。
- 缺少可视化架构图、使用模式对比表以及分组清晰的无密钥试用入口。

本次目标是将首页文档升级为结构统一、视觉清晰、便于外部访客快速浏览的多语言 README 体系，同时保持所有既有文档链接完整可达，并纳入仓库自动化链接与回归校验。

## 设计决策与取舍

| 议题 | 方案选择 | 取舍说明 |
| --- | --- | --- |
| 默认语言与语言覆盖 | 保留 `README.md` 为纯简体中文默认首页，新增 [`README.en.md`](../../README.en.md)（English）、[`README.zh-TW.md`](../../README.zh-TW.md)（繁體中文）、[`README.ja.md`](../../README.ja.md)（日本語） | 仓库内的使用指南、更新记录、贡献规范、安全说明和 Issue 表单均为简体中文；保留 `README.md` 为简体中文可避免既有链接跳转语言割裂，同时在首屏顶部居中提供一键语言切换栏，满足国际与多语种读者浏览需求。 |
| 视觉与排版风格 | 居中 Hero 区复用仓库已有矢量图标 [`frontend/public/mark.svg`](../../frontend/public/mark.svg)、GitHub 原生 Mermaid 架构图、GitHub Alerts、对比表格与 `<details>` 折叠区 | 不引入大体积二进制截图或构建产物，自动适配 GitHub 浅色/深色主题；将 10 篇正文图谱专题演练收纳进结构化折叠表格，首屏信息密度显著下降且未丢失任何原有链接。 |
| 章节锚点兼容性 | 章节标题（`##` / `###`）不添加前导 Emoji，仅在正文表格与提示块中做视觉层次区分 | `scripts/check_docs.py` 与 GitHub 对含 Emoji 标题的 slug 规则存在差异；纯文本标题可确保站内目录锚点在 GitHub 与离线校验脚本中完全一致。 |
| 徽章与外部依赖 | 复用 GitHub Actions Quality 徽章，并使用 `img.shields.io` 静态徽章展示版本号与技术栈 | 仅在 GitHub 网页或在线 Markdown 预览器渲染徽章图片时向 `github.com` / `img.shields.io` 发起只读图片请求；不引入任何运行时依赖、配置变更或遥测脚本。 |

## 交付内容与使用入口

- 四份结构对齐的多语言首页：
  - 简体中文：[`README.md`](../../README.md)
  - English：[`README.en.md`](../../README.en.md)
  - 繁體中文：[`README.zh-TW.md`](../../README.zh-TW.md)
  - 日本語：[`README.ja.md`](../../README.ja.md)
- 离线链接与结构回归：
  - [`scripts/check_docs.py`](../../scripts/check_docs.py) 的 `ENTRY_POINTS` 新增三份多语言 README，每次运行自动核对图标路径、跨语言链接、章节锚点及所有相对文档路径。
  - [`backend/tests/test_repository_layout.py`](../../backend/tests/test_repository_layout.py) 新增 `test_multilingual_readmes_cross_link_consistently`，验证四份 README 均引用项目图标且彼此完整互链。
- 导航更新：[`docs/README.md`](../README.md) 顶部同步列出多语言首页入口，[`docs/AgentDemo-项目介绍.html`](../AgentDemo-项目介绍.html#delivery-rule) 登记本次记录。

## 配置、数据流与回退

- **配置与数据**：无数据库迁移、无配置项变更、无新增外部模型或后端服务调用。
- **第三方资源说明**：README 中的 `Quality` 徽章由 GitHub Actions 提供，版本号与技术栈徽章图片由 `img.shields.io` 提供，仅在浏览器查看 Markdown 渲染页时加载静态 SVG，不涉及本地应用运行过程。
- **回退方式**：如需回退，只需在 `test` 分支还原上述 README、导航、`scripts/check_docs.py` 与 `backend/tests/test_repository_layout.py` 改动，复跑文档检查并按常规 CI 流程推进即可，不影响任何运行数据。

## 已知限制

- 当前仅根目录首页提供简体中文、英文、繁體中文与日文四语版本；`docs/desktop/`、`docs/memory-workspace/`、`deploy/server/README.md` 等深层操作指南仍以简体中文为主，`docs/development/getting-started.md` 与 `docs/reference/` 以英文为主。已在非简体中文 README 顶部给出明确说明。
- 后续版本升级（如版本号变更或新增核心目录/专题文档）时，需同步维护四份 README 中的版本号与链接表；`check_docs.py` 与单元测试可自动兜底失效路径和互链缺失。

## 核验记录

- **离线链接与锚点检查（Windows · Python 3.12.8）**：在 `test` 工作树根目录运行 `python -B scripts/check_docs.py`，输出 `Repository documentation links and anchors passed.`，覆盖四份 README、全部 `docs/` 文档（含项目介绍 HTML）及 GitHub 表单链接。
- **后端静态检查与文档回归（Windows · Python 3.12.8 · uv 锁定依赖）**：
  - `uv run --locked --extra dev ruff check app tests scripts`：`All checks passed!`
  - `uv run --locked --extra dev pytest -q tests/test_repository_layout.py tests/test_read_file_plugin.py`：`15 passed`（含新增的 `test_multilingual_readmes_cross_link_consistently` 互链回归与 `read_file` 插件读取 `README.md` 用例；缓存目录使用统一清理目录下的进程级路径，未污染仓库）。
- **结构与格式核对**：校验四份 README 均为 LF 换行，HTML `<div align="center">` 与 `<details>` 标签成对闭合，各含 1 组 Mermaid 架构图且无外部脚本依赖。
- **CI 首次运行与故障修复**：
  - `test` 首次提交 `93bdc6d`（[Quality #51553921287](https://github.com/u2piaaa/AgentDemo/actions/runs/51553921287)）：`backend`（3.11 / 3.12 / 3.14）、`server` 与 `windows` 全部通过；`frontend` 在 `Audit frontend dependencies` 步骤因新披露的 `parse5` 高危公告（[GHSA-wp8c-jm64-5g84](https://github.com/advisories/GHSA-wp8c-jm64-5g84)，仅影响 `jsdom` 测试开发依赖）失败。
  - 复现与修复：本地 `npm audit --audit-level=high` 复现一致，通过 `npm audit fix --package-lock-only` 将 `frontend/package-lock.json` 中的开发依赖 `parse5` 由 `8.0.1` 升级至 `8.1.1`（`entities` 由 `8.1.0` 升级至 `9.0.0`），不涉及运行时构建产物。使用 Node `v24.14.0` 本地重跑 `npm ci`、`npm test`（41 个文件 553 项全部通过）、`npm run build`（个人工作区与访客页两次构建均通过）与 `npm audit --audit-level=high`（`found 0 vulnerabilities`）。
  - 修复后重新推送 `test` 并复核全量 [Quality](../../.github/workflows/quality.yml) 作业，通过后再合入 `run` 并单独核实 `run` 分支对应提交的检查结果。
