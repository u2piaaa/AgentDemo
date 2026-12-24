# AgentDemo 文档

[项目首页](../README.md)（[English](../README.en.md) · [繁體中文](../README.zh-TW.md) · [日本語](../README.ja.md)） · [Windows 使用指南](desktop/guide.md) · [从源码启动](development/getting-started.md#local-setup) · [参与贡献](../CONTRIBUTING.md) · [安全报告](../SECURITY.md)

## 先跑通一次

| 想做的事 | 从这里开始 |
| --- | --- |
| 查看 RAG、拒答和长期记忆的实测结果 | [优化前后对照](agent/rag-improvements.md) · [实现与验证](agent/rag-workflow.md) · [14 项基线](agent/rag-2026.md) · [数据与复测](agent/rag-reproduction.md) |
| 双击打开客户端或本机网页，核对两边的数据 | [安装与首次使用](desktop/guide.md) |
| 让 Agent 跨文档补查原文，重试时复核依据 | [关联检索](memory-workspace/graph-context.md) · [实施与验证](memory-workspace/graph-context-verification.md) |
| 不配置模型，导入[两份示例日志](../examples/README.md)并核对原文 | [按完整编号查原文](desktop/guide.md#逐个核对工单) |
| 从人物查到家族、器物和地方史 | [练习《沿海纪事》](memory-workspace/field-notes.md#沿海纪事) · [版本与回退](memory-workspace/field-notes.md#更新和回退) |
| 从家族查家徽、族语、驻地与出处 | [试读《潮汐手札》](memory-workspace/house-clues.md) · [选取原句的过程](memory-workspace/house-clues.md#实现与取舍) |
| 在正文词云区分长短名字，回看家族之间的往来与地点 | [跟着一封信试用](memory-workspace/family-links.md) · [查原文与判断边界](memory-workspace/body-atlas.md) |
| 新建空间，查看图谱中的人物和项目，修正错误记忆 | [操作示例](desktop/guide.md#用图谱找回项目决定) · [管理长期记忆](desktop/guide.md#管理长期记忆) |
| 选择本机模型或自有 API，了解哪些数据会离开电脑 | [模型与服务配置](desktop/model-services.md) · [第三方调用核查](desktop/api-review.md) |
| 在自己管理的服务器开设账号，跨设备登录和备份 | [部署指南](../deploy/server/README.md) · [配置](../config/README.md) · [实施与验收](development/server-verification.md) |
| 从其他网络邀请访客，选择临时地址和核对资料范围 | [远程访问](desktop/remote-access.md) · [备用线路](desktop/remote-access.md#用-windows-自带的-openssh-开启备用地址) · [实测与限制](desktop/remote-verification.md) |
| 迁移、更新或恢复安装 | [个人数据备份](desktop/guide.md#更新备份与卸载) · [Windows 维护](desktop/architecture.md) |

## 开发与验证

| 任务 | 指南 |
| --- | --- |
| 准备开发环境 | [首次安装](development/getting-started.md#first-installation) · [日常启动](development/getting-started.md#daily-use) · [开发热更新](development/getting-started.md#development) · [各组件职责](reference/components.md) |
| 选择测试，复现浏览器检查 | [测试策略](development/testing-strategy.md) · [内置工作区的 Chrome 验收](development/testing-strategy.md#built-workspace-in-chrome) |
| 接入工具 | [插件编写](development/plugin-authoring.md) · [MCP 支持范围](reference/mcp-compatibility.md) · [启停与配置](reference/mcp-compatibility.md#client-mode) |
| 检查身份、会话与服务可用性 | [鉴权与 API](reference/authentication.md) |
| 跟踪一次执行或定时任务 | [运行时与工具边界](reference/agent-architecture-roadmap.md) · [后台任务和调度](reference/task-execution.md) |
| 验证改动并发布 | [回归清单](development/final-regression-checklist.md) · [发布与回退](development/release-operations.md) · [缓存清理](desktop/cache.md) |
| 查找迁移后的文档 | [目录调整对照表](development/repository-layout.md) · [多语言 README 记录](development/readme-multilingual.md) |

## 资料、记忆与检索

- [沿着家族和人物核实历史职务](memory-workspace/tenure.md)
- [从出处进入单篇关系图，避免混淆同名人物](memory-workspace/single-source.md)
- [跨搜索对照文档、补充段落和验证记录](memory-workspace/comparison.md)
- [正文词云与实体关系](memory-workspace/body-atlas.md) · [设计、测试与限制](memory-workspace/body-atlas-verification.md)

- **使用工作区**　[操作指南](memory-workspace/guide.md) · [前端交互](reference/frontend-workspace.md) · [数据流与代码入口](memory-workspace/architecture.md)
- **核对证据**　[检索与记忆管线](reference/rag-memory.md) · [自动记忆与中文检索评测](memory-workspace/automatic-memory.md) · [知识图谱与词云](memory-workspace/knowledge-map.md)
- **追溯设计**　[研究记录](memory-workspace/research.md) · [实施过程](memory-workspace/progress.md) · [工作区验收](memory-workspace/verification.md)

## 交付记录与历史

- [更新记录](../CHANGELOG.md) · [桌面端迭代记录](desktop/progress.md) · [安装及升级验收](desktop/verification.md) · [2.0.1 的检索、草稿与工具回归](desktop/reliability.md)
- [2.0 运行时、搜索和 MCP 改造](agent/modernization.md) · [2.0 离线交付报告](AgentDemo-2.0-交付报告.html)
- [项目介绍](AgentDemo-项目介绍.html)保留早期代码讲解和后续交付入口。[历史资料](archive/README.md)收录旧任务板、升级记录、演示和面试手册。

仓库中的 HTML 适合下载整个项目后用浏览器打开。GitHub 文件页会显示源码。历史材料中的版本、命令和测试结果以当时的提交为准。
