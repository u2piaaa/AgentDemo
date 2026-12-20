# 配置自己的模型、搜索与工具

新安装默认不开启外部模型和联网搜索。Windows 安装包附带本机中文检索模型和本地 Fetch 工具。导入、搜索本地资料、摘录、长期记忆、知识图谱和主题词云可以先用。生成回答时，按需接入自己的服务。当前功能面向工作区所有者，设置作用于同一个工作区的所有账号。

## Windows 使用者

1. 在客户端或本机网页点击输入框旁的模型名，选择「打开模型设置」。也可以从「工作区设置 → 模型与外部服务」或系统托盘进入。网页只负责打开本机原生窗口，后端不提供从浏览器改写密钥或服务器地址的接口。
2. 选择主对话、第二对话、本机模型、向量化、重排或联网搜索，切换到「自定义服务」。需要更多服务时点击「＋ 对话服务」或「＋ 远程 MCP」，每类最多 12 个独立连接。给新增项取唯一的简短标识，使用字母、数字、下划线和横线。
3. 先选协议、鉴权方式和地址，再填密钥。聊天和向量化可填根地址，保留必要的 `/v1` 等路径，或勾选「完整地址」精确指定请求路径。重排、联网搜索和远程 MCP 直接填写完整请求地址。远程服务使用 HTTPS。本机回环地址可用 HTTP。不要在地址内放查询串、密钥、账号、密码或片段。
4. 填写真实模型名。对话支持每行一个，最多 24 个，同一服务内可自动选择或对照。提供根地址时可点击「获取模型」，会向该服务的 `/models` 发出一次带当前鉴权的 GET 请求，呈现返回结果中至多 200 个符合格式的名称。服务没有列表接口、需要翻页或名称特殊时可手填。完整地址模式不推断列表地址。
5. 点击「测试连接」。仅向你选定的服务发送固定测试数据，可能消耗该服务的配额。不发送工作区正文、历史、画像或其他角色的密钥。测试窗口最多等待 20 秒，遇到重定向请手填最终地址。对话只测第一项并等待完整结束标记，向量化核对维度和数值，重排核对两个索引与分数。搜索只发出一次固定查询。远程 MCP 只发现工具，不运行工具。
6. 点击「保存设置」。默认下次启动时生效。勾选立即重连会中断正在进行的回答和任务。生效后在网页刷新查看，已配置表示程序读到了设置。实际可用性取决于服务及权限。

| 选择 | 行为 |
| --- | --- |
| 沿用工作区配置 | 移除此项桌面覆盖值，读取本机工作区私有设置 |
| 自定义服务 | 加密保存此角色的地址、协议、密钥及选项。新增服务和原有服务分别保留 |
| 停用此项 | 清除此项桌面覆盖值，同时屏蔽工作区对应服务 |
| 移除服务 | 从新增连接列表移除。保存前可取消整个窗口保留原配置 |

旧密钥不会在密码框中回显。只有用途、标识、协议、鉴权、地址模式和地址一致时才能沿用已加密的密钥。修改目标会清空现场输入的密钥。自定义本机模型只接受回环地址，不发送鉴权头。

### 设置输入上下文大小

在主对话、第二对话、本机模型或新增对话服务的「自定义服务 → 生成参数」里，可以单独设置「输入上下文上限（字符）」。留空沿用系统上限。这个限制用于选择历史、工具结果和[关联依据](../memory-workspace/graph-context.md#调整上下文大小)，与「输出上限（Token）」分开。不同文字的 Token 占用不同，请给模型的系统提示、协议和回答留出容量。

## 源码和服务器部署

在网页的「工作区设置」展开相应服务，选择协议、地址模式和鉴权，复制空白模板。模板选择只在当前页面生成示例。把所需设置写到后端私有 `backend/.env`，按需修改同名行，重启后端。避免向浏览器环境或前端构建脚本提供密钥。初次可用[配置模板](../../backend/.env.example)起步，在仓库根目录执行以下命令可保留已有文件。

```powershell
if (-not (Test-Path -LiteralPath 'backend/.env')) {
    Copy-Item -LiteralPath 'backend/.env.example' -Destination 'backend/.env'
}
```

| 用途 | 地址、模型与密钥 | 其他设置 |
| --- | --- | --- |
| 主对话 | `LLM_BASE_URL`、`LLM_CHAT_MODEL`、`LLM_API_KEY` | `LLM_EXTRA_MODELS`、`LLM_OPTIONS` |
| 第二对话 | `SECONDARY_LLM_BASE_URL`、`SECONDARY_LLM_CHAT_MODEL`、`SECONDARY_LLM_API_KEY` | `SECONDARY_LLM_EXTRA_MODELS`、`SECONDARY_LLM_OPTIONS` |
| 本机模型 | `LOCAL_LLM_BASE_URL`、`LOCAL_LLM_MODELS` | `LOCAL_LLM_OPTIONS`，模型列表用 JSON 数组，限 127.0.0.1、localhost 或 [::1] |
| 其他对话 | `CHAT_SERVICES`，最多 24 项，见下方示例 | 每组拥有独立的 id、模型列表、协议和鉴权，切换密钥时只改本组 |
| 向量化 | `EMBEDDING_BASE_URL`、`EMBEDDING_MODEL`、`EMBEDDING_API_KEY` | `EMBEDDING_AUTH`、`EMBEDDING_ENDPOINT_MODE`、`EMBEDDING_DIMENSIONS` 和 `EMBEDDING_SEND_DIMENSIONS` |
| 重排 | `RAG_RERANK_URL`、`RAG_RERANK_MODEL`、`RAG_RERANK_API_KEY` | `RAG_RERANK_MODE=api`、`RAG_RERANK_AUTH`、`RAG_RERANK_PROTOCOL=jina` 或 `cohere` |
| 联网搜索 | `WEB_SEARCH_PROVIDER`、`WEB_SEARCH_BASE_URL`、`WEB_SEARCH_API_KEY` | `WEB_SEARCH_AUTH`、条数、超时、逐次确认和原文开关 |
| MCP 工具 | `MCP_CONFIG_PATH` 指向私有 JSON，令牌使用进程环境变量 | `MCP_CLIENT_ENABLED`、`MCP_SERVER_NAMES`、`MCP_ALLOWED_TRANSPORTS` |

### 对话服务协议

可选 `context_max_chars` 取值 1000 至 1000000，只用于本应用的输入整理，不会作为请求参数发给服务。实际取服务限制和全局 `AGENT_CONTEXT_MAX_CHARS` 中较小的值。全局默认值为 48000。多模型比较时对所有模型使用其中最小的上限。

在对应的 `*_OPTIONS` 填写 JSON 对象。示例各自独立，需按实际情况补齐地址、模型和密钥。已有配置请逐组迁移，改地址时同时换成相应密钥。

```dotenv
LLM_OPTIONS={"protocol":"responses","endpoint_mode":"base","auth":"auto","max_output_tokens":4096,"context_max_chars":24000}
SECONDARY_LLM_OPTIONS={"protocol":"messages","endpoint_mode":"full","auth":"x-api-key"}
LOCAL_LLM_BASE_URL=http://127.0.0.1:8080/v1
LOCAL_LLM_MODELS=["my-local-model"]
LOCAL_LLM_OPTIONS={"protocol":"chat-completions","temperature":null,"token_parameter":"omit"}
CHAT_SERVICES=[{"id":"team","base_url":"","api_key":"","models":["my-model"],"options":{"protocol":"chat-completions"}}]
```

- `chat-completions` 追加 `/chat/completions`。输出参数 `token_parameter` 支持 `max_tokens`、`max_completion_tokens` 或 `omit`。默认温度 0.3，设为 `null` 省略。选用推理强度时不同时发温度。
- `responses` 追加 `/responses`。映射系统指令、历史和当前问题，发送 `store=false`。只读取输出文本及拒答文本，要求成功的完成事件。服务方仍有独立的数据保留策略。[Responses 参数](https://developers.openai.com/api/reference/resources/responses/methods/create/)与[流式事件](https://developers.openai.com/api/docs/guides/streaming-responses)。
- `messages` 追加 `/messages`。独立传系统指令，默认 `anthropic_version` 为 `2026-10-21`，可选 `2023-06-01`。只收文字增量，校验结束原因，不传温度与 OpenAI 推理强度。[Messages 流式事件](https://platform.claude.com/docs/en/build-with-claude/streaming)与[版本说明](https://platform.claude.com/docs/en/api/versioning)。
- `endpoint_mode=full` 使用填写的完整路径。鉴权 `auto` 根据协议选择，手动可设 `bearer`、`api-key` 或 `x-api-key`。不接受任意脚本或自定义请求头。主对话在本机无需密钥时设 `LLM_API_KEY_REQUIRED=false`。其他对话、向量化和重排的本机回环服务可留空密钥。远程模型需填写密钥。
- 向量化按索引还原顺序，并校验每条向量非零、有限、维度一致。1 至 1536 维的索引向量和查询向量均在尾部补零到 1536 维，保持内积和模长。默认不在请求里指定维度。仅在服务支持时开启 [dimensions 参数](https://developers.openai.com/api/reference/resources/embeddings/methods/create/)。原生输出更长的模型应选用支持缩短输出的服务。重排使用完整 POST 地址，[Cohere 格式](https://docs.cohere.com/reference/rerank)省略额外的文档回传参数。

### 搜索和 MCP

- `WEB_SEARCH_PROVIDER=disabled` 默认不联网搜索。`tavily` 与 `brave` 可使用官方地址，详见 [Tavily Search](https://docs.tavily.com/documentation/api-reference/endpoint/search) 与 [Brave Search](https://api-dashboard.search.brave.com/documentation/services/web-search)。两者都可替换为兼容地址。原版 [Bing Search API 已退役](https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement)，保留 `bing` 格式，必须明确提供兼容服务地址。
- `searxng` 向完整地址以表单 POST 发送 `q`、`format=json`、`categories=general` 及可选 `time_range`。请确认实例[支持 JSON](https://docs.searxng.org/dev/search_api.html)。`http-json` 以 JSON POST 发送 `query`、`max_results`、`recency_days`，读取 `results`、`items` 或 `data` 数组，每项应有标题、HTTP(S) 链接及摘要。两者可按需填写密钥。
- `WEB_SEARCH_MAX_RESULTS` 与 `WEB_SEARCH_TIMEOUT_SECONDS` 取 1 至 20。`WEB_SEARCH_REQUIRE_CONFIRMATION=true` 要求发送前确认。Windows 新增搜索默认勾选，旧版源码配置继承原行为。`WEB_SEARCH_REWRITE_QUERY=false` 只用本地规则整理搜索词。`WEB_SEARCH_FETCH_RESULTS=false` 不继续读取搜索结果页。这不影响用户主动要求读取的网址。
- `WEB_SEARCH_REWRITE_TIMEOUT_SECONDS=4` 是单独的改写时限。开启搜索前确认时只用本地规则形成待确认的查询词。若允许自动改写，系统可能先向对话服务发送问题。分步规划始终逐项确认。直接搜索和后续网页读取各算一步。
- `WEB_SEARCH_FETCH_MAX_PAGES=3` 可在 0 到 5 之间调整。0 表示仅读摘要。Windows 原生窗口用复选框关闭读取，启用时允许 1 至 5 页。后续读取仍需独立的 Fetch MCP。可在网页读取确认卡选择「用已有内容回答」，不会继续访问剩余页面。
- `WEB_SEARCH_ALLOW_DOMAINS` 和 `WEB_SEARCH_BLOCK_DOMAINS` 接受逗号分隔的域名，例如 `docs.example.org,example.net`。域名匹配包含子域，排除规则优先。留空不限制该项。过滤发生在收到搜索结果后，搜索服务仍会收到查询词。用户直接提交的网址另按网页工具策略处理。修改后请重新提交旧的搜索审批。
- 源码部署时，从仓库根目录将 [`config/mcp.servers.example.json`](../../config/mcp.servers.example.json) 复制到私有的 `config/mcp.servers.json`，保留已有文件。按需启用服务，在 `backend/.env` 中设置 `MCP_CONFIG_PATH=../config/mcp.servers.json`，从 `backend/` 重启后端。只复制文件时仍读取示例。原来把私有文件放在仓库根目录的用户可以继续指定 `MCP_CONFIG_PATH=../mcp.servers.json`。
- 配置里的相对命令路径从 JSON 所在目录解析。若将旧文件移到 `config/`，请同时核对 Fetch 等本地程序的路径。见[配置与迁移示例](../reference/mcp-compatibility.md#client-mode)。
- `MCP_CLIENT_ENABLED=false` 或 `MCP_SERVER_NAMES=[]` 关闭发现和执行。省略名单时使用所有已启用项。`MCP_SERVER_NAMES=["fetch"]` 只允许名为 fetch 的服务。私有文件中关闭的服务不会被强制开启。远程使用 HTTPS，默认不允许旧 SSE 传输。参考 [MCP 配置](../reference/mcp-compatibility.md)。
- 独立安装可在 Windows 设置中新增远程 Streamable HTTP 服务，令牌由系统加密。相同名称的原有文件配置优先。私有 JSON 引用的令牌从后端进程的系统环境中读取，打包进程不继承普通开发环境里的密钥。自行启动的第三方 MCP 进程可访问哪些文件和网络，取决于它自身的权限和实现。
- 源码部署可在后端环境运行 `python -m app.service_probe primary` 检查固定样例或加 `--models` 获取列表。也可指定 `secondary`、`local`、`embedding`、`rerank`、`search` 或 `custom --profile team`。每次只测选中的一组，返回状态码，不打印响应正文和密钥。

## 从旧版本迁移

- 可沿用 1.3 的五项加密配置，旧文件只读打开时不变。主动保存后使用新版格式。回退前留存对应版本的加密文件，旧版不能读取新版配置。
- 1.2 的 Windows 单服务文件可直接读取。旧版「接入本机模型」只覆盖本机模型，旧版「自定义兼容服务」只覆盖主对话。读取时不改写原文件。用户下次主动保存后，写入带版本号的多服务格式。
- 项目原有的 `LLM_BASE_URL`、`LLM_CHAT_MODEL`、`LLM_API_KEY` 仍有效。过去仅使用 `DEEPSEEK_API_KEY` 的项目，需已明确填写该厂商的官方根地址和模型名，且使用兼容的旧版提供方标记或省略标记。修改为其他地址后请改用该地址的独立密钥。
- 旧版 `OPENAI_BASE_URL` 和 `OPENAI_API_KEY` 配合 `OPENAI_CHAT_MODEL` 可继续提供第二对话，配合 `OPENAI_EMBEDDING_MODEL` 可继续向量化。只有对应的新版变量全部缺省时才回读旧组。该用途一旦设置新版地址、模型名或密钥中的任一项，包括空白值，就不会拼接旧地址或旧密钥。迁移时请一次填写完整的一组，避免把整份新版模板直接覆盖到已有文件。
- 仅依赖旧版默认厂商、默认模型或非回环 HTTP 地址的部署需要补全地址、模型和鉴权信息。未配置完整的服务不会发出请求。更换模型后，即使维度一致，向量也可能无法比较。新索引会校验服务地址与模型标识。旧版索引只记录了模型名，同名时仍可用。更换同名模型的提供方时，请按需重建对应索引。更换密钥无需重建。
- 「停用」不会删除项目配置或已有向量。外部索引和语义检索需要在相应操作中启用。选择本地摘录时只走本机检索。计划任务或等待确认的请求如果已启用外部语义检索，发现向量或重排服务更换后会要求重新核对选项。

## 数据与备份

Windows 客户端使用当前用户的 DPAPI 加密 `models.dat`，在工作区的独立配置目录中临时写入并替换。每次启动只把覆盖项传给自己的后端子进程。普通的源码部署仍由操作者管理 `backend/.env`，此文件是明文，请保护文件权限。不要把这些文件随安装包、资料导出或 Git 一起分发。回退到旧版前保留与旧版匹配的加密配置和数据库备份。详见[工作区结构与备份](architecture.md)。

`GET /api/workspace/models` 仅提供显示所需的模型名称、主机、可选能力与不完整的用途。Windows 本机网页的 `POST /api/auth/local/model-settings` 只接受空对象，成功返回 204。调用需通过本机网页端口、同源、Windows 用户归属和当前工作区身份检查。服务端仅发出固定的打开窗口信号。客户端和浏览器不会把模型密钥放在网页请求、地址栏或剪贴板模板里。
