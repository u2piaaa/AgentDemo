# Windows 构建、运行与恢复

[使用指南](guide.md) · [模型配置与迁移](model-services.md) · [实施记录](progress.md) · [验收记录](verification.md) · [数据与迁移](../development/release-operations.md)

## 运行结构

```mermaid
flowchart LR
    Shortcut[桌面与开始菜单] --> Host[Windows 客户端]
    Host --> View[WebView2]
    Host --> Browser[系统浏览器]
    Host -- 私有父子管道 --> Python[本机 FastAPI 进程]
    View --> UI[127.0.0.1 · 5173]
    Browser --> UI
    UI --> Python
    API[127.0.0.1 · 8000] --> Python
    Python --> DB[(PostgreSQL + pgvector)]
    Python --> Graph[LangGraph]
    Graph --> Tools[ToolExecutor]
    Tools --> Fetch[隔离的 Fetch MCP]
    Python -. 明确开启 .-> Guest[临时独立回环端口]
    Visitor[访客浏览器] --> HTTPS[专用 HTTPS 隧道]
    HTTPS --> Guest
    Guest --> Ephemeral[内存摘录和图谱]
    Guest -. 主人选定 .-> Model[对话模型]
```

- 同一工作区按规范化的个人数据根路径计算实例标识。桌面互斥量和命名事件只在当前 Windows 会话内使用。每次双击触发显示窗口或网页请求，重复启动不创建第二套调度器。没有开机启动注册表项、计划任务、服务或入站规则。
- 一个后端进程持有两个 IPv4 回环监听，提供同一前端构建、API、任务队列和数据库。客户端可发现对应的手动服务。每次启动用 32 字节随机密钥为两个端口分别签署随机挑战，核实匹配后再检查 `/api/health/ready`。发现不匹配的服务会拒绝导航。这个机制用于识别本机实例，不能抵御已拥有同一用户文件访问权的程序。
- 客户端发起的后端通过标准输入退出。桌面端退出时关闭写端，后端等候请求收尾和调度器关闭，最后释放自己启动的独立数据库。手动服务及关联工作区数据库的生命周期仍由原维护方式管理。结束客户端前请等待重要任务完成。
- WebView2 不接受来自页面的宿主脚本调用。只在已验证的本机页面中导航，外部 HTTP(S) 链接交给默认浏览器。页面的「打开模型设置」通过用户主动点击的同源固定片段唤起原生窗口。对话交接仅允许 `#chat/<UUID>`，过滤查询参数。浏览器在进入工作区后校验对话归属。参见 [WebView2 安全建议](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/security)。
- 进入同一个工作区后，客户端和浏览器通过 `GET /api/workspace/changes` 检查当前账号的变化。每个页面使用随机标记忽略自身写入。服务最多保留 256 个账号的各 64 条变更提示，不存储消息或密钥。每 6 秒和窗口重新聚焦时检查，可见且非编辑、流式处理状态下重新读取。被淘汰的游标触发重新读取。该提示适用于当前单进程部署，直接数据库修改不会触发提示。
- 对话和确认继续提供原有两个流式接口。执行图按结构复用，状态留在请求中，确认记录与待续执行的材料写入本地数据库。选择「分步」后，模型从候选工具里提出一个动作，每次都等用户核对，执行仍经过 ToolExecutor 的校验、授权与审计。[运行时记录](../agent/modernization.md)列出搜索、读取、工具发现和中断恢复的具体行为。

## 2.1.6 访客入口和慢网兑换

- 仅 Windows 本机管理接口受理 `tunnl_gg`。两条 SSH 线路复用[客户端校验与进程管理](../../backend/app/remote/openssh.py)。[tunnl.gg](../../backend/app/remote/tunnl_gg.py) 单独固定主机公钥和连接目标。连接超时 27 秒，启动等待最多 45 秒。只采用首次结构化分配事件的随机 HTTPS 地址，同时核对主机名与子域字段。后续请求通知不进入日志，重复注册、输出异常或断线即撤销。
- 入口返回 `Cache-Control: no-store, no-transform`。保留原有 CSP、同源检查、独立会话和临时端口。自管入口对外地址要避开[浏览器限制端口](https://fetch.spec.whatwg.org/#port-blocking)，内部回环转发端口仍按原有内网规则校验。
- 仅安全码兑换请求等待 36 秒。提交后清除输入，响应不确定时通过原会话手动恢复，不重放一次性码。已进入后的常规校验仍为 9 秒，离线锁定仍为 30 秒。[数据范围与退出](remote-access.md#访问与数据边界)

## 2.1.5 访客网页构建

`npm run build` 先做类型检查，再执行两次独立构建。[个人工作区配置](../../frontend/vite.config.ts)生成 `index.html`、React 及工作区资源。[访客配置](../../frontend/vite.guest.config.ts)只处理 `guest.html`，在同一输出目录补入访客脚本和样式。第二次构建保留第一批文件，图标沿用同一份 `mark.svg`。两次成功后才可一起打包或切换版本。

访客依赖树内的 React 导入统一解析到 [Preact 的兼容层](https://preactjs.com/guide/v11/getting-started/)，包括图标组件和 JSX 运行库。这样无需在访客页下载个人工作区的渲染器。构建时检查额外的渲染器依赖和动态加载。访客服务继续仅提供入口页直接声明的资源，不开放个人工作区脚本，也不从 CDN 加载依赖。保留 `no-store`、同源检查和原有会话隔离。

本机开发服务器与 Vitest 保持 React 环境。[正式构建的 Chrome 检查](../development/testing-strategy.md#visitor-startup-on-a-slow-link)另测兼容层行为，特别是输入法、受控编辑器和键盘焦点。若要回退，先关闭分享，使用原版匹配的网页目录、依赖锁与安装程序。不需要迁移数据库。

## 2.1.4 连接器下载

每次经确认的安装在内存中持有独立任务标识。本机控制面板只取消用户看见的那一轮。服务端按任务归属处理进度、迟到的磁盘检查及取消请求中断。遇到上一轮结果时，窗口展示当前任务，操作细节见[接口说明](api-review.md)。

下载线程用单调时钟记录起点和最近一次成功写入。连续 600 秒无进度或总时长达到 3,600 秒即停止。首包、末包、增量达到 256 KiB 或距前一次报告至少 4 秒且收到新数据时更新进度。连接超时保持 20 秒，单次操作最多 3 次传输尝试。校验固定大小和 SHA-256 后才发布文件。取消后若系统读取还在阻塞，临时文件可能稍后才消失，迟到的数据不能继续写入或发布。

## 2.1.4 访客资料提交

- 完整访客快照通过 `upload_encoding` 声明 gzip 能力。只对同一有效访客的文本 JSON 启用。原文为 4 至 64 KiB 且能节省至少 10% 时，网页使用浏览器的 `CompressionStream`，否则照常发送普通 JSON。压缩开始前固定本次提交内容。准备失败可以回到普通 JSON，发出后不自动重传。
- 只有 `POST /visit/text` 接收单层 `Content-Encoding: gzip`。读取之前和解压之前都核对当前访客及页面标识。传输和解压后的 JSON 各限 64 KiB。拒绝多个 gzip 成员、不完整数据和额外尾部，保留原有字段、字数、权限和资料版本检查。接收当前访客正文的时限保持 30 秒，其他操作为 8 秒。
- 网页的上传请求时限为 36 秒。慢传期间通过 `/visit/state` 独立检查身份和修订号。未得到有效会话确认满 30 秒仍会锁页。收到延迟回执后核对当前资料版本。响应不确定时可只读同步，不重复提交正文。核对过程不把资料写入浏览器存储。

## 2.1 临时访客入口

- Windows 独立窗口与本机浏览器通过同一个已验证的本地账号管理分享。管理路由位于 `/api/auth/local/remote/`，共用本机来源、当前 Windows 连接归属、页面令牌与账号互斥检查。普通密码账号无管理权限。刷新释放单页凭据，工作区锁定或退出全部会话会撤销整次分享。
- 安装版的[访客服务](../../backend/app/remote/)与个人工作区共用一个后端进程，使用独立的回环套接字和路由。托管连接器在子进程中运行。访客页面仅读取编译后的 `guest.html` 及其引用的静态文件。分享有最长时限，访客身份、兑换码、资料、对话和限流计数仅在内存保存。入口只接受已登记 HTTPS 来源。访客流量不转交主应用、数据库、执行器或 MCP。主进程开始退出就关闭来访权限，不等待主聊天流收尾。
- 三种托管模式都在创建连接进程时将它加入独立的 Windows Job。先确认回环端口归属，停止时先撤销访客会话，再等待连接器关闭，最后释放端口。Cloudflare 通过受检连接器的就绪接口获得临时地址。[localhost.run](../../backend/app/remote/localhost_run.py) 与 tunnl.gg 使用 Windows 系统 OpenSSH、固定的服务器公钥和匿名连接，仅读取结构化地址分配事件。地址变更、进程退出或监控通道关闭均会结束分享。
- 访客固定资源按 `Accept-Encoding` 协商 gzip，入口 HTML、Cookie 和动态响应保持原样。授权的访客可通过 `X-AgentDemo-Compact: 1` 选择精简响应。同一浏览器上次核对的版本覆盖最近一次资料变更时，轮询只需返回变化后的对话。首次获取、跨标签修改、资料清空或版本无效时返回完整资料，未变化时仍返回 204。所有分支继续检查身份、期限与标签页，响应禁止缓存。
- 资料变更和问答更新共用递增版本，另记最近一次资料变更的位置。应用资料、清空、图谱和提问时，浏览器随请求发送上次确认正文的版本。主机在读完请求后检查身份和版本。资料过期返回 409 与 `text_changed`，保留访客输入并拉取新资料。仅问答有更新不影响操作。兼容没有版本头的旧页面，旧页面需刷新后才有冲突保护。
- 主机为每轮回答分配当前访客内不重复的 `serial`，清空后也不复用。浏览器可用 `X-AgentDemo-Known-Turns` 声明同一访客已完整接收的最多 12 个终态序号。主机仅对处理前已结束的记录返回序号，按当前顺序保留最后 12 轮。新回答、生成中、刚停止的回答始终发全文。无版本、无访客标识或格式不合要求时不省略记录。客户端仅使用此次请求声明的记录恢复，拒绝重复或未知的引用，退出后丢弃。刷新从完整快照开始。
- [访客恢复](../../frontend/src/guest/recovery.ts)用同一地址的 `POST /visit/state` 取回当前访客的资料。身份探测携带唯一的 `X-AgentDemo-Check: 1`，在 204 判断前处理。主机核对原有来源、Cookie、已知访客标识、有效期和限额。探测只返回五个字段，不续订主机端的 30 分钟闲置期限。重复头、错误值或把该头放在其他操作上都会被拒绝。
- 首次恢复有资料或问答时，最后一个字节到达后须再取得有效的身份和版本确认。任何耗时 6 秒以上的同步也会复核。等候期间每次校验结束 6 秒后再检查，单次检查最多 9 秒。初次探测只凭 Cookie 识别时，后续请求绑定已确认的临时访客标识。刷新时遇到资料被清空或改写，最多再读一次。纯问答更新沿用后续轮询。
- 单次状态下载最多 2 MiB、180 秒，连续 15 秒没有新数据会停止。校验响应最多 4 KiB。收到字节不能延长 30 秒失联锁页时间。后台轮询遇到限流暂停 6 秒继续。退出、离开页面或新的操作可中断同步，页面恢复时复查有效时间。问答、工具或上传不因这项改动自动重试。
- 自管 HTTPS 客户端由部署者维护。源码版可用[独立命令](remote-access.md#从源码单独运行访客入口)。参阅[运行说明](remote-access.md)和[验收记录](remote-verification.md)。

## 2.0 服务配置边界

- Windows 独立安装启动后端前会过滤父进程的服务凭据。工作区私有文件可作为继承配置。`ModelProfile` 用当前用户 DPAPI 保护 `models.dat`，按工作区分隔。旧版单项在内存映射为主对话或本机模型，用户保存时才升级成多项。停用和继承含义见[配置与迁移](model-services.md)。
- 本机网页从 `POST /api/auth/local/model-settings` 发起打开请求。复用本机来源、同一 Windows 用户、工作区绑定和当前会话检查。仅接受空对象，后端通过已有父进程输出通道报告固定信号 `OPEN_MODELS`。该信号只能显示原生对话框。独立 FastAPI 不注册此路由，网页无地址和密钥写入接口。
- Windows 配置通过启动时的子进程环境传给后端。主对话、第二对话、本机模型、向量化、重排、搜索、附加对话服务和远程 MCP 连接相互独立。三种对话协议的工具请求和普通对话使用各自的协议适配。端点、鉴权、停用、回退和实际可见数据详见[外部接口清单](api-review.md)。
- `ModelProbe` 在隐藏进程中启动 `app.service_probe`，经标准输入传递选中服务的草稿，复用实际调用所用的请求和解析逻辑。Windows 最多等待 20 秒。测试拒绝重定向，前端不显示原始失败响应。搜索用固定查询，MCP 只发现工具，模型列表单独请求。不会拿用户的资料、消息或其他服务的密钥做测试。一次成功只说明特定样例可用。
- 向量索引区分服务、模型与维度。短向量补零到 1536 维，检索时使用相同处理。服务不匹配时使用本地检索，可手动重建。旧索引仅在兼容的 1536 维配置下按模型名匹配。凭据轮换不改变索引标识。等待确认和排队的语义检索同时固定向量与重排配置，避免任务无提示改投新服务。

## 1.1 本机身份与入口保护

只有经过 Windows 客户端启动的进程会装载 `WindowsAccount`。手动启动的开发环境、普通服务器和单独的 API 端口仍使用原来的登录方式。项目级访问令牌继续优先校验。安装程序的 `--link` 选择已有项目的数据路径，界面中的「关联已有账号」才选择此数据库内的个人身份。

| 操作 | 行为 |
| --- | --- |
| 进入工作区 | 在客户端网页端口请求 `GET /api/auth/status`，仅当返回 `local: true` 时调用 `POST /api/auth/local/open`。首次创建独立用户。若已保护，先返回锁定状态，用户通过启动密码验证后才发放会话 |
| 关联和返回 | `POST /api/auth/local/link` 复用原账号限流、密码验证与凭据升级。`/unlink` 恢复本机身份。两者均需要本地会话，原业务记录保持原有归属 |
| 保护与锁定 | `/password` 保存 Argon2id 摘要，修改和取消需核对当前密码。`/lock` 撤销当前服务的所有本地令牌。两个动作都不会改动原账号密码 |
| 跨窗口 | 本地令牌只在页面内存中，页面离开时尽力注销。`GET /api/auth/local/current` 按 2.5 秒间隔和窗口聚焦检查本次进程是否仍认可该令牌，不延长空闲期限。旧会话可立即被后端拒绝，后台页的界面更新受浏览器调度影响。锁定页在聚焦和可见时检查是否已在别处关闭启动密码 |

- 本机入口要求 IPv4 回环、真实网页端口、同源 Host 与 Origin、浏览器同源元数据、专用请求头和 JSON。拒绝转发头。借助 Windows [连接所属进程](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-getextendedtcptable)和[进程令牌](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-openprocesstoken)，两次核对已建立的连接，检查进程所属用户与 Windows 登录会话。无法验证时拒绝快速进入。普通浏览器同源策略是其中一层，参考 [OWASP 请求防护建议](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)。
- 身份文件使用 [Windows DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata) 的当前用户范围，临时文件写完再替换。仅记录本地用户 ID、可选关联 ID 与密码哈希的指纹、可选启动密码摘要和格式版本。关联账号被删除或凭据指纹变化时，下次进入会退回本地身份。身份文件不可读或与资料库不符时停止自动进入。缺少原文件的全新启动可能创建空白身份，不能凭用户名找回原身份。
- 用户与会话记录仍写入 PostgreSQL。本地令牌摘要以 `local:` 标识用途，保留完整 SHA-256，并要求服务进程承认同一令牌。普通登录与本地会话分别执行会话数量上限、有效期与空闲限制。锁定不会中止已在执行的后台任务，也不会注销普通密码登录。此模式信任同一 Windows 用户会话，不适合作为多用户共享服务器的访问控制。切勿代理公开本机服务。

## 目录与维护

| 位置 | 作用 |
| --- | --- |
| `%LOCALAPPDATA%\Programs\AgentDemo\app` | Windows 程序、WebView2 SDK、程序清单、静态页面、内置 Python、后台应用、独立 Fetch 和 PostgreSQL 程序 |
| `%LOCALAPPDATA%\AgentDemo\desktop.json` | 本人原有工作区的关联位置、端口及启动选项。卸载保留 |
| `%LOCALAPPDATA%\AgentDemo\Personal` | 独立安装的个人工作区，关联项目模式使用项目原路径 |
| `Personal\.local\postgres` | 独立模式的集群、专用端口和连接资料。此处含数据库访问凭据 |
| `%LOCALAPPDATA%\AgentDemo\Profiles\<id>` | 按工作区隔离的窗口偏好、WebView2 用户数据和可选的加密模型配置 |
| `<工作区>\.local\desktop` | 实例签名文件 `instance-*.key` 在正常关闭后移除。身份与启动设置 `account-*.dat` 长期保留，需要加密备份。均不得公开 |
| `<仓库>\.local\releases` | 开发机生成的安装包、SHA-256 文件与离线使用指南。不可加入 Git |

独立模式只在全新目录执行 `initdb`。生成不同的随机数据库口令，要求 SCRAM 认证，只监听回环地址。先构建临时目录，完成后切入数据目录。创建普通角色与 UTF-8 资料库后以管理员权限启用 vector，再由应用账号迁移到 `0016_body_atlas`。初始化中断会依据已完成的步骤继续。发现已有数据缺失、主版本不匹配或服务端口占用时停止，不自动重置个人资料。参考 [PostgreSQL initdb](https://www.postgresql.org/docs/16/app-initdb.html)、[pg_ctl](https://www.postgresql.org/docs/16/app-pg-ctl.html) 和 [密码认证](https://www.postgresql.org/docs/16/auth-password.html)。

1.2.0 在安装目录下的 `workspace/runtime/models/bge-small-zh-v1.5-q8` 提供本机检索所需的分词器和 ONNX 权重。打包时校验固定版本与文件摘要，首次推理时再次校验。运行中不会自动下载模型。独立数据库从 `0014_episode_ranges` 或 `0015_workspace_memory` 升级时，只执行已知的新增迁移。关联项目由维护者先做恢复演练，再执行 `alembic upgrade head`。新结构详见[自动记忆与检索](../memory-workspace/automatic-memory.md)和[正文图谱](../memory-workspace/body-atlas.md)。2.2.0 同时附带多语段落排序模型，可在本地对用户选定的少量资料排序。两个模型的向量独立使用。旧安装包需配套升级前的数据库副本，新库中的记忆和本机向量无法通过降级保留。

独立数据库为当前用户选择可绑定的回环端口。首次分配时从 20000 至 44999 中随机尝试，启动时检查是否能独占绑定并避开应用的两个端口。遇到冲突时通过 [pg_ctl 的 -o 选项](https://www.postgresql.org/docs/16/app-pg-ctl.html) 仅为本次启动改用其他本机端口。若数据库报告刚刚发生的 IPv4 绑定失败，确认集群已停止后最多再尝试一次。其他数据库错误直接提示。临时端口不写回连接配置，退出只停止本次启动的数据库。与 [Windows 套接字的独占绑定](https://learn.microsoft.com/en-us/windows/win32/winsock/using-so-reuseaddr-and-so-exclusiveaddruse) 相关的冲突也可能发生在没有监听服务的端口上。

关联模式保留原工作区的 `backend\.env`、私有 MCP 配置及原来数据库的连接方式。新配置可在 `backend\.env` 中指定 `MCP_CONFIG_PATH=../config/mcp.servers.json`。已使用仓库根目录私有文件时，保留 `MCP_CONFIG_PATH=../mcp.servers.json` 即可。详见[源码部署配置](model-services.md#搜索和-mcp)。如果原来使用项目下的 `.local\postgres`，客户端仅在已有集群停止且端口可用时启动它。外置数据库仍需原服务可用。GitHub CLI、Docker 或独立 MCP 等额外工具沿用本机已有配置和运行条件。默认独立安装不读取外部账号，内置 Fetch 使用独立的依赖环境。

## 生成 Windows x64 安装包

在干净的已验收工作树中执行。构建机使用 Python 3.12、Node.js 24 LTS（24.15.0 或更新的 24.x）、npm、uv 0.13.16、.NET SDK、.NET Framework 4.8 Targeting Pack、Visual Studio 2022 的 C++ x64 工具和可分发运行库。打包前需有相应的[运行库分发权限](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files?view=msvc-170)。构建机首次准备依赖需要网络。普通用户安装时使用系统 .NET Framework 4.8 与 [WebView2 Evergreen](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution)，无需安装构建工具。

```powershell
git worktree list
git branch --show-current
git status --short --branch
.\desktop\Build-Windows.ps1 -CheckBrowser
Get-FileHash .\.local\releases\AgentDemo-Setup.exe -Algorithm SHA256
Get-Content .\.local\releases\AgentDemo-Setup.exe.sha256
```

1. 前端运行 `npm ci`、测试与生产构建。桌面应用和安装器使用锁定的 NuGet 依赖构建。原生检查使用同一客户端工程中的工作区、协议和配置实现。
2. `prepare_runtime.py` 检查 EDB Windows 压缩包和 pgvector 源码 SHA-256，若有明确字节长度且传输提前结束，按原上限最多尝试 3 次。缓存或完整包的摘要错误会中止构建。随后构建扩展，单独准备内嵌的 CPython 3.14.11、后端和 Fetch。两个 Python 项目都按锁定哈希安装。打包前使用内嵌解释器执行 `desktop/check_shutdown.py`，确认浏览器在关闭阶段重置连接时仍会释放套接字。每次打包重新验证运行环境清单。默认使用主工作树的 [`.local/cleanup/`](cache.md)，各工作树独立存放。准备脚本、依赖锁或本机编码器等输入变化时自动选择新目录。显式指定 `-Cache` 时仍使用给定目录，需自行管理其版本。
3. `package.py` 只收录受 Git 管理的后端、迁移与工具源码白名单、允许的构建文件、验证后的运行环境和许可声明。若 `backend/app` 或 `backend/migrations` 中有未被忽略、符合发布清单但尚未纳入 Git 的源码，打包会停止。运行 `git status --short --untracked-files=all -- backend/app backend/migrations`，核对需要交付的源码是否已经加入版本管理。请把个人脚本和密钥留在发布范围外。安装包尾部包含负载长度与 SHA-256。校验用于发现损坏，不证明发布者身份。本地构建没有代码签名。
4. `verify_release.py` 把生成的安装程序运行在随机隔离目录，使用一次性数据库和合成账号。全程不写正式快捷方式和卸载注册表项。为构建命令加上 `-CheckBrowser` 可用 Chrome 验证自动进入、多次刷新、模型入口、离线摘录和引用定位、锁定、升级后解锁、关联切换，以及卸载重装后的两套资料恢复。默认使用系统 Chrome，也可用 `CHROME_PATH` 指定浏览器文件。失败目录仅供本地检查，含测试口令，不要提交。
5. 使用 `-CheckBrowser` 时，安装验证会在 `.local/desktop-qa` 中保存十二张合成场景截图，包含试画、词云、图谱、依据、问答、记忆和账号界面。`frontend/qa/desktop-guide.mjs` 读取本指南所链接的 `guide.md`、截图、实际版本号与安装包摘要，在输出目录生成 `AgentDemo-使用指南.html`。它会离线打开文件，核对校验值、目录跳转、三种宽度的布局和可访问性。指南不依赖在线图片或脚本。需要用相同的默认目录重新生成时，从仓库根目录执行 `node frontend/qa/desktop-guide.mjs`。请勿替换成含私人内容的截图。
6. 2.2.0 新增 `0016_body_atlas`。更新已关联的数据库前，请执行[数据库备份、独立恢复及迁移检查](../development/release-operations.md)，再交付安装包。`run` 上单独更新 Git 文件不会自动替换安装目录内的程序。


### 构建下载中断时

如果 EDB 压缩包反复在下载途中断开，可在主工作树的[统一清理目录](cache.md#找到统一入口)里新建一个专用构建子目录，用支持断点续传的工具从 [EDB 官方源](https://get.enterprisedb.com/postgresql/postgresql-16.16-4-windows-x64-binaries.zip) 取得完整的 `postgresql-16.16-4-windows-x64-binaries.zip`。保留原文件名。先用 `Get-FileHash -Algorithm SHA256` 核对 [prepare_runtime.py](../../desktop/prepare_runtime.py) 中的 `PG_SHA`。确认一致后，向 `Build-Windows.ps1` 传入 `-Cache` 和这个目录的完整路径。构建脚本还会再次校验。遇到摘要错误时保留异常文件供排查，改用新的专用目录重新获取。无需修改锁定的版本或摘要。

### 验证双击打开和退出

先完成安装或升级验收。安装程序同一时间只允许一个实例执行。请在已登录的 64 位 Windows 桌面运行以下命令，验证可信的本地安装包。需要 PowerShell、Python、Git、.NET 和 WebView2。检查会短暂打开隔离的真实窗口。

```powershell
$setup = (Resolve-Path -LiteralPath '.local/releases/AgentDemo-Setup.exe').Path
.\desktop\Check-Window.ps1 -Setup $setup
```

默认读取同目录的 `.exe.sha256`，也可通过 `-Sha256` 指定独立核对过的摘要。脚本在当前工作树的[清理目录](cache.md)中新建随机的 `windows-smoke-*`，不写入用户的快捷方式和当前安装目录。临时实例使用随机回环端口。脚本检查两个端口属于同一个服务、数据库与结构就绪、自动建立了本地账号。收起到最小化后再次启动同一个程序，检查第一进程与窗口句柄不变，退出后检查子进程和三个监听端口。测试目录会保留到手动清理。

首启与再次打开分别报告 `first` 和 `restored`。`local-model-button` 表示通过 Windows UI 自动化读取到可见的「选择模型，本地摘录」。`chromium-hwnd-only` 仅表示可见的 WebView2 窗口与本地账号建立成功，需要另外核对界面内容。GitHub 上只检查脚本语法，实际桌面验收在交互式 Windows 上进行。

### 复现跨版本安装

保留一份可信的旧版检出目录。需有旧版安装程序及其摘要、对应版本编译出的 `desktop/Checks` 和前端浏览器检查依赖。在新版目录构建后，从根目录执行下列命令。传入的旧目录必须是自己验证过的源码和本机产物，检查会运行其中的程序。

```powershell
python -B desktop/verify_release.py --setup .local/releases/AgentDemo-Setup.exe --previous-root D:\AgentDemo-previous --browser
```

脚本在独立目录安装旧版，创建账号、历史和五项受 Windows 保护的模型配置。再用新包原位升级，核对旧记录、服务调用与加密文件摘要。验证全程只使用回环测试端点和临时数据库。此流程补充本版全新安装验收，不能替代正式升级前的工作区备份。

## 关联已有项目

首次关联时，在目标稳定工作树中打开带 `--link` 参数的安装向导。工作区位置只保存在本机。可选的 `--github-cli` 适用于此前已经授权并在用 GitHub CLI 的工作区。已经关联后，退出应用，直接双击新安装包即可更新。

```powershell
.\.local\releases\AgentDemo-Setup.exe --link (Get-Location).Path
```

### 检查已有数据库的登录边界

关联项目会沿用项目自己的 PostgreSQL 和访问规则，安装更新不会自动改动它们。请同时检查数据库的监听地址和 `pg_hba.conf` 的第一条匹配记录。只在回环地址提供服务仍允许本机其他进程尝试连接。若规则为 [trust](https://www.postgresql.org/docs/16/auth-trust.html)，数据库会信任符合规则的连接所声明的角色。桌面启动密码不能保护这条直接连接。

新建的独立工作区使用随机口令与 SCRAM。维护已有工作区时，先完整备份，确认应用和其他数据库客户端都能用新配置连接，再由数据库维护者协调变更认证方式。请避免在缺少有效密码时单独更改登录规则。Windows 下做独立恢复验证时也可以使用 [SSPI](https://www.postgresql.org/docs/16/sspi-auth.html) 和[显式账号映射](https://www.postgresql.org/docs/16/auth-username-maps.html)。保留域名，只给当前用户和目标数据库授权。恢复工具能使用的登录方式与应用驱动支持的方式可能不同。

## 验证与恢复

- 双击 AgentDemo，访问 [网页就绪检查](http://127.0.0.1:5173/api/health/ready) 和 [API 就绪检查](http://127.0.0.1:8000/api/health/ready)，两者都要显示数据库和结构正常。检查监听进程相同且仅监听 127.0.0.1。实际验收还需读写账号和对话。
- 安装程序在旁边的临时目录校验并准备应用文件，检查正在运行的实例和程序目录中清单之外的文件。短暂的 Windows 文件占用会在目录更名前等待，累计不超过 2.8 秒。不会因重试而重复写入注册表或重新执行一次卸载。发生安装错误会尝试恢复旧程序与快捷方式。不要把自己的资料放在程序目录。
- 仅恢复程序时，退出应用，确认所用数据库结构与目标构建兼容，运行已验证的同版本或兼容版本安装包。若安装目录里有额外文件，先将其单独保留。不要手动覆盖运行中的程序。
- 独立模式进行完整冷备份时，先从托盘退出并用自带 pg_ctl 核对专用数据库已经停止。备份整个 Personal，包含隐藏文件和数据库口令。恢复前将现存目录另行完整保留，检查备份与目标 PostgreSQL 主版本一致，再把完整备份复制回原处。不要拼接两个 data 目录。恢复后用原 Windows 用户打开，核对本地和关联账号的资料与历史。不同电脑优先使用「本机数据迁移」和对话导出。
- 关联模式的数据库独立存在。请先用 pg_dump 导出归档，检查 pg_restore 的目录清单，再还原到独立数据库并核对结构与业务表行数。将项目下的 `.local\desktop\account-*.dat` 与同一时间点的数据库一同保护，原有私有配置文件也需单独备份。不要把这些文件加入发布包或公开仓库。
