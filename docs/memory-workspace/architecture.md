# 记忆工作区实现与接口

[使用指南](guide.md) · [机制分析](research.md) · [实施记录](progress.md) · [验收结果](verification.md)

本版把 AgentDemo 已有的 PostgreSQL、pgvector、LangGraph、工具与任务系统作为底层。应用在用户控制的主机运行，可以只用文本检索。账号用来隔离个人数据。没有订阅、积分、权益分级、付费解锁或商业运营模块。

## 从产品行为到实现

| 参考产品中能观察到的行为 | AgentDemo 的处理 | 复核入口 |
| --- | --- | --- |
| 空间分别管理资料与片段 | 稳定资料标识和多对多关联。手动加入或排除优先于关键词。变更资料内容、空间规则后重算自动项 | [资料服务](../../backend/app/services/library.py) |
| 当前和早期信息可能不同 | 版本正文、段落索引和引用标识分别存储。恢复操作新增一个版本。已有提问记录和摘要不会被改写 | [数据模型](../../backend/app/models/workspace.py)、[检索](../../backend/app/services/rag.py) |
| 片段来自一段交流 | 用户选择连续消息的起止位置，可再指定某一模型的答案。限定单空间时可主动开启每轮自动保存 | [摘录](../../backend/app/services/excerpts.py) |
| 多栏比较和继续其中一条 | 共用一次证据准备与必要的工具执行，最终生成才分路。分支新建会话，以所选答案替代主回答 | [运行时](../../backend/app/agent/runtime.py)、[历史](../../backend/app/api/routes/history.py) |
| 外部历史汇总与搜索 | 只读原件，选中记录导入，独立副本续聊。大对话分窗口按需加载并可定位命中位置 | [历史面板](../../frontend/src/features/workspace/History.tsx) |
| 画像和常用应用 | 来源明确的通用特征与可选场景画像参与模型上下文。应用模板只填充草稿，不自动发送或执行 | [偏好服务](../../backend/app/services/preferences.py)、[模板](../../frontend/src/features/workspace/Catalog.tsx) |
| 文件目录、编程会话与跨应用复用 | 可见页面内跟踪选中的文件。编程 JSONL 在浏览器先筛选，导出可编辑 Markdown。无系统目录扫描或常驻采集 | [前端功能目录](../../frontend/src/features/workspace)、[迁移](../../backend/app/services/transfer.py) |

空间关键词、近期主题和模型选择都有明确的本地规则，便于重现。主题从限定范围内的当前资料、片段和启用的长期记忆提取，最多每类 120 条。算法和界面证据见[图谱实现记录](knowledge-map.md)。参考产品内部采用的匹配模型、排序参数和私有协议均未作假设。

## 一次请求经过哪里

```mermaid
flowchart TD
    UI["React 输入框 / 后台任务 / 计划"] --> Resolve["校验账号、范围、模型与选项"]
    Resolve --> Lock["锁定会话并检查范围"]
    Lock --> Gate{"无记忆？"}
    Gate -->|是| Answer["本地摘录或单路 / 并行生成"]
    Gate -->|否| Context["按配置组合历史、摘要、画像、资料"]
    Context --> Plan{"LangGraph 规划"}
    Plan -->|无需工具| Answer
    Plan -->|工具| Exec["ToolExecutor 校验、审批、限时、裁剪、审计"]
    Exec -->|等待交互| Pending["持久化审批及关联证据"]
    Pending -->|批准并复核| Exec
    Exec -->|成功或可说明的失败| Answer
    Answer --> Filter["净化输出、结束校验、主回答选择"]
    Filter --> Persist["保存完成的消息、引用和审计信息"]
    Persist --> Optional["按设置处理片段和摘要"]
```

图展示数据边界。直达链接可先进入工具规划，避免等待无关检索。任务和定时计划共用运行时，后台不会模拟用户批准。普通网页、GitHub、Hugging Face 和时效搜索各有独立规划逻辑。检索后追加的抓取同样经过 [ToolExecutor](../../backend/app/services/tool_executor.py)。工具返回的明确错误属于失败结果，不能当作网页正文保存。

### 范围与权限

1. [输入模型](../../backend/app/workspace_schemas.py)校验枚举、数量、互斥条件并规范化 ID。后端用当前账号重新解析 ID。不存在、已删除或越权的选择不会降级到通用范围。
2. [工作区解析](../../backend/app/services/workspace_turn.py)按服务器配置枚举可用模型。浏览器只传 ID。外部路由、推理强度和本机独立服务各自受配置约束。自动选择在同一服务组的两个候选间按当前问题特征选择。最多三个对话模型并排。
3. 在同一会话第一次绑定范围时加行锁。已有会话不可切换到不同范围或版本策略。全局特征 `include_global` 与通用资料范围 `scope.mode=universal` 是两个独立开关。`none` 不取历史、摘要、画像或资料，不启用工具。对话消息仍写入数据库。
4. 文档检索首先在 SQL 中限制所有者、版本、空间或明确选项，之后才截断候选。未传 `workspace` 的旧客户端只读原有类型文档。仅本对话排除通用资料。所选资料先按来源平衡，缺少匹配时可返回标明为开头的片段。上下文预算仍可能裁剪。
5. 本地摘录不调用对话模型、远端向量或工具。启用外部语义检索、外部向量索引、外部模型或联网工具会改变发送的数据。独立的本机检索模型在 CPU 上运行。令牌、密钥和服务 URL 均由后端持有，目录只返回用于确认的名称、主机和选项。
6. 审批续跑复核用户、会话、已选模型和证据。私有审批状态记录当时加载的历史、摘要标识和更新时间，避免补入等待期间的新信息。批准只可认领一次。主动取消后再次点击或重放也不执行。工具执行后中断不会自动重试副作用。

## 接入已有应用

已登录后，在 `POST /api/conversations/chat/stream` 传入可选的 `workspace`。下面的请求只用本地检索，首次创建会话时可不传会话编号。后续发送时沿用服务端返回的 `conversation_id` 和原始范围。

```json
{
  "message": "试点有几家店？",
  "workspace": {
    "scope": { "mode": "universal", "edition": "current" },
    "model_ids": ["local"],
    "tools_enabled": false,
    "summaries_enabled": false,
    "semantic": false
  }
}
```

- `spaces` 要求 `space_ids` 为 1 至 32 个所属空间，`items` 要求 `item_ids` 为 1 至 8 个所属资料。版本可用 `current` 或 `first`。`conversation` 和 `none` 只接受 `current`，不指定资料和空间。
- 只有 `conversation` 支持 `recall_earlier`。`remember` 只允许单空间当前版和对话模型。`model_ids` 的值从 `GET /api/workspace/models` 获取。`local` 代表确定性摘录，`loop-` 开头的编号代表已配置的本机生成模型。
- 保留 `status`、`plan`、`tool_call`、`tool_result`、`token`、`done`、`error` 七种 SSE 事件。单路通过 `token` 分段展示。并排的临时预览在 `status.comparison` 中，按模型拼接 `delta`。主回答仍由 `token` 提供，严禁把预览再附加到主回答。成功终态 `done` 可含 `workspace`、`answers`、`citations`。中断后按库内完成状态恢复。
- 确认走 `POST /api/conversations/chat/confirm/stream`，使用原始申请的会话、审批号、问题、工具名与参数。取消走 `POST /api/conversations/chat/confirm/cancel`。两者都须登录。不要从浏览器重新构造一个已执行的工具结果。

### 记忆与检索

`semantic` 开关控制外部语义服务，本机向量单独使用。`remember` 控制将问答存为片段。`memory_enabled` 是账号级自动记忆开关。通用或单空间下的当前版本可以从一轮成功对话的用户输入中提取信息。助手回答后用独立保存点写入，超时不阻塞已生成的正文。`done.workspace.memory_saved` 提供本轮回执。`citations` 中的 `source_type=memory` 提供来源消息、会话、记忆修订和记录时间。

查找先在数据库中过滤账号、空间和版本。时间查询另选有效期。查询中的项目名称约束记忆和资料，短追问只从当前会话最近的用户输入继承唯一明确的项目。对话模型和本地摘录共用证据。具体机制和限制见[算法记录](automatic-memory.md)。

### REST 接口索引

以下路径相对于 `/api/workspace`。具体字段见[工作区路由](../../backend/app/api/routes/workspace.py)、[历史路由](../../backend/app/api/routes/history.py)及[迁移路由](../../backend/app/api/routes/transfer.py)。

| 资源 | 主要操作 | 约束 |
| --- | --- | --- |
| `/knowledge-map` | 按类型、空间、全文筛选来源及关系 | 只读，隐藏被替代的记忆，暂停后只显示文档和片段 |
| `/knowledge-map/preview` | POST 提交一段不超过 1600 字符的试画内容，最多返回 6 条 | 只针对本次请求，不读个人资料，不写入图谱或记忆，也不触发窗口同步 |
| `/memories`、`/memories/{id}` | 查询、修订、移动、忘记 | 修改和删除须校验修订号，来源按会话和消息定位 |
| `/memories/preview`、`/memories/apply`、`/memories/index` | 旧消息预览、确认所选、补建本机索引 | 提交时重新计算候选。补建保留原有外部向量 |
| `/spaces`、`/spaces/{id}`、`/membership` | 列表、新建、编辑、移除、修改归属 | 移除空间保留资料。手动排除只对当前关联生效 |
| `/items`、`/items/selection`、`/items/{id}` | 搜索、目录和标签统计、选择、详情、更新与删除 | 条目对应逻辑资料。`facets=true` 请求聚合 |
| `/upload`、`/items/{id}/versions`、`/batch` | 文件导入、提交版本、批量修改 | 同路径修订需核对原版。版本冲突应重新读取，不能以重试覆盖 |
| `/bookmarks/{message_id}/context`、`/bookmarks` | 查看可选范围和创建片段 | 最多连续 20 条可见消息，可指定回答栏 |
| `/attachments/{id}` | 按 `conversation_id` 读取、删除 | 原始上传仍走 `/api/knowledge/documents/upload`。此处不能操作资料库版本 |
| `/history`、`/history/{id}/window`、`/history/{id}/continue` | 历史查询、按窗口定位、创建副本 | 归档只读，打开窗口不触发模型 |
| `/history/preview`、`/history/import/selected`、`/history/import` | 预览、导入选区、直接导入 | 选区需要与预览内容、账号和已导入状态匹配 |
| `/preferences`、`/preferences/sources/{id}`、`/presets` | 偏好、用户证据、画像及模板 | 偏好更新带修订号，证据来自本人用户消息 |
| `/passages`、`/transfer/export`、`/transfer/preview`、`/transfer/import` | 原文选择与跨库迁移 | 明文文件。导入无远端索引请求，不覆盖已有资料 |

按空间分别迁入时，`/transfer/preview` 的 `available_links` 列出可补齐的归属。仅匹配同一账号之前迁入的同源资料，逐版检查标题和正文摘要，校验来源、类别和标签。已有归属决定包括明确排除都优先。导入表单可显式传 `restore_links=true`，省略则跳过。判断结果与账号、输入文件和目标标识一起纳入 `stamp`，状态发生变化需重新预览。不会把本机未迁入过的资料按标题或相似度绑定到新空间。

摘要的查询、修订、停用和删除继续使用 [`/api/memory/summaries`](../../backend/app/api/routes/memory.py)。后台作业沿用 `/api/tasks`。常规 4xx 错误需用户核对选择，409 冲突先获取新状态。运行中的 SSE 错误依事件处理，不能只看 HTTP 状态码。

## 存储与升级

| Alembic 修订 | 新增语义 |
| --- | --- |
| `0011_memory_workspace` | `memory_spaces`、`space_links`、`library_items` 和 `workspace_presets`。文档按条目和版本保存提取文本，历史版本保留索引。会话保存范围与最近工作区选项 |
| `0012_schedule_workspace` | 定时计划保留创建时的工作区设置，兼容旧作业 |
| `0013_workspace_preferences` | 账号级特征、新对话默认值及修订号 |
| `0014_episode_ranges` | 保存消息起点和选中回答。组合唯一索引允许部分重合的摘录，删除源消息会级联清理关联片段 |
| `0015_workspace_memory` | 可追溯的版本化记忆、用户记忆开关、512 维本机向量。现有正文和远程向量保留 |
| `0016_body_atlas` | 可重建的[正文词云与关系索引](body-atlas.md)，仅存名称、次数、类型与原文位置。删除资料时级联移除 |

先备份和演练，再按[发布手册](../development/release-operations.md)升级。跨版本回退需使用与旧代码匹配的备份。已有重叠片段时旧索引不能表达新数据。资料迁移 JSON 只覆盖选定的资料、归属和可选偏好，不能替代 PostgreSQL 备份。
