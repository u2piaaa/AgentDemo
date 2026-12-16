# Agent 工作区改造记录

基线为 2026 年 12 月 16 日的 Windows 1.3.0（45a8534）。先从 test 验证独立的[外部服务改造](../desktop/api-review.md)，形成 1.4.0（6ce1bc7），再从这个提交建立 codex/agent-runtime。正式交付前，稳定分支与已安装版本保留原状。仅使用本地回环地址作为工作区入口。

## 产品目标和取舍

同一份资料、同一个问题和相同的权限，在客户端和浏览器里应有一致的结果。没有任何外部配置时可以查资料、看记忆和图谱。联网和使用工具时，用户能看见要做什么、用了哪些来源、哪里停下了。用户关闭程序后，尚未执行的确认仍可核对，已经执行的动作不会因刷新而重复发起。不引入账户收费、会员或托管中转服务。

## 观察依据

| 参考 | 可以验证的做法 | 在本项目中怎么用 |
| --- | --- | --- |
| [MemoryBox 对话](https://docs.memorybox.ai/phases/active-chats) · [空间](https://docs.memorybox.ai/phases/my-spaces) · [既有实机记录](../memory-workspace/knowledge-map.md) | 在对话中选择模型和资料范围，按空间管理资料 | 保持本机优先，选择范围、工作方式和模型的入口靠近输入框。无法由界面得知其内部编排器或检索参数 |
| [Codex 执行循环](https://openai.com/index/unrolling-the-codex-agent-loop/) · [Agents SDK](https://openai.github.io/openai-agents-python/running_agents/) | 一轮决策可以得到回答或工具请求，执行结果可供下一轮判断。设置轮次上限 | 在已选服务上支持受限的逐步工具决策。中途审批需要保存剩余预算 |
| [Anthropic 工具检索](https://www.anthropic.com/research/advanced-tool-use) · [有效的智能体](https://www.anthropic.com/research/building-effective-agents) | 按任务缩小工具集合，确定的流程可以直接执行 | 具体网址和文件走确定性路线，避免等待额外模型调用。开放任务只发送相关工具定义 |
| [LangGraph 持久化](https://docs.langchain.com/oss/python/langgraph/persistence) · [中断](https://docs.langchain.com/oss/python/langgraph/interrupts) · [Deep Agents](https://docs.langchain.com/oss/python/deepagents/overview) | 执行状态、用户中断和副作用恢复是分开的设计问题 | 保留 LangGraph 和现有 SSE 事件。数据库中的一次性审批继续负责权限与恢复，不引入第二套保存完整消息的检查点 |
| [MCP 传输](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports) · [工具](https://modelcontextprotocol.io/specification/2026-07-28/server/tools) | 协商能力、分页发现工具、校验输入输出、区分工具错误与传输失败 | 保留官方 SDK 与旧 stdio 适配，改进发现时机、按服务刷新、可见状态及审批失效行为 |

## 基线核查

| 模块 | 实际问题或已有能力 | 改造或保留的理由 |
| --- | --- | --- |
| 运行时 | 单个 runtime.py 超过 80 KB。每次请求重新编译两种图之一，确认后跳过下一轮决策，重复调用缺少通用判定 | 统一有预算的图，拆开路由、执行、观察与恢复。会话、数据库连接和用户身份按请求隔离 |
| 模型和工具 | 旧的 plan_tool_call 仅根据工具名做字符串匹配，无法可靠给出参数。名称和描述容易挤占上下文 | 按协议解读原生结构化调用，绑定本次提供的工具和模式，限制参数长度、总步数和执行时间。默认任务无须额外推理 |
| 搜索和抓取 | 文本规则与网页选择混在运行时，网页读取另有循环，重复来源占用页面预算 | 分离意图识别与来源整理，保留 GitHub、Hugging Face、普通网页和关键词搜索的独立路线。读取原文服从单独开关和逐项授权 |
| MCP | 启动时等待所有服务，单个不可用连接会阻塞本地工作。全量刷新会重复联系其他服务 | 区分可选服务和本地必需项，工具目录按连接更新，检查旧审批绑定的目标 |
| 记忆和 RAG | 已有关键词、离线语义、混合排序、版本引用、主题、图谱和修正联动 | 保留本机向量模型及分域过滤，回归离线检索和历史审批范围。外部向量和重排走新版服务配置 |
| 任务和鉴权 | 已有任务租约、防重放、会话撤销、本机身份与密码散列 | 留用可靠的存储与鉴权。在执行循环与前端中复验后台任务、中止和权限边界 |
| 桌面、网页和构建 | 桌面已能双击打开，项目元数据、网页和 API 版本号仍停在 0.1.0。多个组件有可用更新 | 统一用户看见的版本，升级有验证依据的依赖，核查两个界面及安装恢复流程 |

## 工作记录

- 12 月 16 日，核对 Git 工作树和运行端口。1.4.0 的配置、探测和隔离安装通过后推送 test。新功能在独立分支实施。通过源码和测试定位上表的旧行为。
- 对照 uv tree --locked --outdated、npm outdated、NuGet 和各个锁文件。部分 npm dist-tag 比现有依赖更旧，采用符合引擎与版本范围的稳定版并复测。锁文件只记录实际解析通过的版本。

### 依赖和版本

- 1.4.0 的远端 [Quality 运行](https://github.com/u2piaaa/AgentDemo/actions/runs/49833738026)通过。2.0.0 在新建的 Windows 虚拟环境中安装后端和 Fetch MCP。保留各自的锁文件与依赖目录，核对产品、前端、桌面、安装器及 API 版本一致。
- 主要变化包括 LangGraph 1.2.15 → 1.3.3、FastAPI 0.143.1 → 0.168.1、SSE Starlette 3.5.0 → 4.0.1、pypdf 6.21.4 → 7.4.0、Fetch 2026.10.10 → 2026.12.11、Vite 8.3.4 → 8.4.4。保留已安装的 MCP SDK 2.3.0、WebView2 1.0.4402.50 和 React 19.3.1。完整解析版本见对应锁文件。
- 试装 tokenizers 1.0.0 时，源内缺少 Windows x64 分发文件。保留已在离线模型验证过的 0.23.3，并在 uv 解析要求里加入打包平台。系统 npm.cmd 使用了旧 Node，漏装 Rolldown 本机组件。改用 Node 24.24.0 启动 npm，重新执行 ci、构建和测试。根据锁文件中最严格的引擎要求更正版本检查。
- 中期回归在新环境完成了后端 719 项、覆盖率 88.96%、前端 85 项及场景 12 项。两套 Python 的 pip-audit 和 npm audit 未报告已知漏洞。后端首次审计遇到 PyPI TLS 连接中断，保留证书校验重试完成。这里的检查不能覆盖个人自装的插件、外部服务或将来披露的问题。
