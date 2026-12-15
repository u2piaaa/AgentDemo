# Windows 构建、运行与恢复

[使用指南](guide.md) · [实施记录](progress.md) · [验收记录](verification.md) · [数据与迁移](../release-operations.md)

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
```

- 同一工作区按规范化的个人数据根路径计算实例标识。桌面互斥量和命名事件只在当前 Windows 会话内使用。每次双击触发显示窗口或网页请求，重复启动不创建第二套调度器。没有开机启动注册表项、计划任务、服务或入站规则。
- 一个后端进程持有两个 IPv4 回环监听，提供同一前端构建、API、任务队列和数据库。客户端可发现对应的手动服务。每次启动用 32 字节随机密钥为两个端口分别签署随机挑战，核实匹配后再检查 `/api/health/ready`。发现不匹配的服务会拒绝导航。这个机制用于识别本机实例，不能抵御已拥有同一用户文件访问权的程序。
- 客户端发起的后端通过标准输入退出。桌面端退出时关闭写端，后端等候请求收尾和调度器关闭，最后释放自己启动的独立数据库。手动服务及关联工作区数据库的生命周期仍由原维护方式管理。结束客户端前请等待重要任务完成。
- WebView2 不接受来自页面的宿主脚本调用。只在已验证的本机页面中导航，外部 HTTP(S) 链接交给默认浏览器。页面的「打开模型设置」通过用户主动点击的同源固定片段唤起原生窗口。对话交接仅允许 `#chat/<UUID>`，过滤查询参数。浏览器在登录后校验归属。参见 [WebView2 安全建议](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/security)。
- 分别登录后，客户端和浏览器通过 `GET /api/workspace/changes` 检查当前账号的变化。每个页面使用随机标记忽略自身写入。服务最多保留 256 个账号的各 64 条变更提示，不存储消息或密钥。每 6 秒和窗口重新聚焦时检查，可见且非编辑、流式处理状态下重新读取。被淘汰的游标触发重新读取。该提示适用于当前单进程部署，直接数据库修改不会触发提示。
- 现有两个聊天流、确认、工具策略、MCP 处理和审计均沿用原实现。配置本机模型后按实际服务名称出现在模型菜单。客户端提供的配置通过启动时的子进程环境传给后端，受 Windows 当前用户保护的文件与原项目 `.env` 相互独立。

## 目录与维护

| 位置 | 作用 |
| --- | --- |
| `%LOCALAPPDATA%\Programs\AgentDemo\app` | Windows 程序、WebView2 SDK、程序清单、静态页面、内置 Python、后台应用、独立 Fetch 和 PostgreSQL 程序 |
| `%LOCALAPPDATA%\AgentDemo\desktop.json` | 本人原有工作区的关联位置、端口及启动选项。卸载保留 |
| `%LOCALAPPDATA%\AgentDemo\Personal` | 独立安装的个人工作区，关联项目模式使用项目原路径 |
| `Personal\.local\postgres` | 独立模式的集群、专用端口和连接资料。此处含数据库访问凭据 |
| `%LOCALAPPDATA%\AgentDemo\Profiles\<id>` | 按工作区隔离的窗口偏好、WebView2 用户数据和可选的加密模型配置 |
| `<工作区>\.local\desktop` | 实例验证材料，正常关闭后移除。不得公开 |
| `<仓库>\.local\releases` | 开发机生成的安装包与 SHA-256 文件。不可加入 Git |

独立模式只在全新目录执行 `initdb`。生成不同的随机数据库口令，要求 SCRAM 认证，只监听回环地址。先构建临时目录，完成后切入数据目录。创建普通角色与 UTF-8 资料库后以管理员权限启用 vector，再由应用账号迁移到 `0014_episode_ranges`。初始化中断会依据已完成的步骤继续。发现已有数据缺失、主版本不匹配或服务端口占用时停止，不自动重置个人资料。参考 [PostgreSQL initdb](https://www.postgresql.org/docs/16/app-initdb.html)、[pg_ctl](https://www.postgresql.org/docs/16/app-pg-ctl.html) 和 [密码认证](https://www.postgresql.org/docs/16/auth-password.html)。

独立数据库为当前用户选择可绑定的回环端口。首次分配时从 20000 至 44999 中随机尝试，启动时检查是否能独占绑定并避开应用的两个端口。遇到冲突时通过 [pg_ctl 的 -o 选项](https://www.postgresql.org/docs/16/app-pg-ctl.html) 仅为本次启动改用其他本机端口。若数据库报告刚刚发生的 IPv4 绑定失败，确认集群已停止后最多再尝试一次。其他数据库错误直接提示。临时端口不写回连接配置，退出只停止本次启动的数据库。与 [Windows 套接字的独占绑定](https://learn.microsoft.com/en-us/windows/win32/winsock/using-so-reuseaddr-and-so-exclusiveaddruse) 相关的冲突也可能发生在没有监听服务的端口上。

关联模式保留原工作区的 `backend\.env`、`mcp.servers.json` 及原来数据库的配置和连接方式。如果原来使用项目下的 `.local\postgres`，客户端仅在已有集群停止且端口可用时启动它。外置数据库仍需原服务可用。GitHub CLI、Docker 或独立 MCP 等额外工具沿用本机已有配置和运行条件。默认独立安装不读取外部账号，内置 Fetch 使用独立的依赖环境。

## 生成 Windows x64 安装包

在干净的已验收工作树中执行。构建机使用 Python 3.12、Node.js 24、npm、uv、.NET SDK、.NET Framework 4.8 Targeting Pack、Visual Studio 2022 的 C++ x64 工具和可分发运行库。打包前需有相应的[运行库分发权限](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files?view=msvc-170)。构建机首次准备依赖需要网络。普通用户安装时使用系统 .NET Framework 4.8 与 [WebView2 Evergreen](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution)，无需安装构建工具。

```powershell
git worktree list
git branch --show-current
git status --short --branch
.\desktop\Build-Windows.ps1
Get-FileHash .\.local\releases\AgentDemo-Setup.exe -Algorithm SHA256
Get-Content .\.local\releases\AgentDemo-Setup.exe.sha256
```

1. 前端运行 `npm ci`、测试与生产构建。桌面应用和安装器使用锁定的 NuGet 依赖构建。原生检查使用同一客户端工程中的工作区、协议和配置实现。
2. `prepare_runtime.py` 检查 EDB Windows 压缩包和 pgvector 源码 SHA-256，构建扩展，单独准备 CPython、后端和 Fetch。两个 Python 项目都按锁定哈希安装。每次打包重新验证运行环境清单。指定 `-Cache` 可复用受信任的构建缓存，脚本或锁变化时改用新缓存目录。
3. `package.py` 只收录受 Git 管理的后端、迁移与工具源码白名单、允许的构建文件、验证后的运行环境和许可声明。安装包尾部包含负载长度与 SHA-256。校验用于发现损坏，不证明发布者身份。本地构建没有代码签名。
4. `verify_release.py` 把生成的安装程序运行在随机隔离目录，使用一次性数据库和合成账号。全程不写正式快捷方式和卸载注册表项。为构建命令加上 `-CheckBrowser` 可用 Chrome 验证全新安装的模型入口、导入、离线摘录和引用定位。默认使用系统 Chrome，也可用 `CHROME_PATH` 指定浏览器文件。失败目录仅供本地检查，含测试口令，不要提交。
5. 本次没有新增表结构迁移。后续如需更新已有数据库，请先执行[数据库备份、独立恢复及迁移检查](../release-operations.md)，再交付安装包。`run` 上单独更新 Git 文件不会自动替换安装目录内的程序。


## 关联已有项目

首次关联时，在目标稳定工作树中打开带 `--link` 参数的安装向导。工作区位置只保存在本机。可选的 `--github-cli` 适用于此前已经授权并在用 GitHub CLI 的工作区。已经关联后，退出应用，直接双击新安装包即可更新。

```powershell
.\.local\releases\AgentDemo-Setup.exe --link (Get-Location).Path
```

## 验证与恢复

- 双击 AgentDemo，访问 [网页就绪检查](http://127.0.0.1:5173/api/health/ready) 和 [API 就绪检查](http://127.0.0.1:8000/api/health/ready)，两者都要显示数据库和结构正常。检查监听进程相同且仅监听 127.0.0.1。实际验收还需读写账号和对话。
- 安装程序在旁边的临时目录校验并准备应用文件，检查正在运行的实例和程序目录中清单之外的文件。短暂的 Windows 文件占用会在目录更名前等待，累计不超过 2.8 秒。不会因重试而重复写入注册表或重新执行一次卸载。发生安装错误会尝试恢复旧程序与快捷方式。不要把自己的资料放在程序目录。
- 仅恢复程序时，退出应用，确认所用数据库结构与目标构建兼容，运行已验证的同版本或兼容版本安装包。若安装目录里有额外文件，先将其单独保留。不要手动覆盖运行中的程序。
- 独立模式进行完整冷备份时，先从托盘退出并用自带 pg_ctl 核对专用数据库已经停止。备份整个 Personal，包含隐藏文件和数据库口令。恢复前将现存目录另行完整保留，检查备份与目标 PostgreSQL 主版本一致，再把完整备份复制回原处。不要拼接两个 data 目录。恢复后登录核对资料与历史。不同电脑优先使用「本机数据迁移」和对话导出。
- 关联模式的数据库独立存在。请先用 pg_dump 导出归档，检查 pg_restore 的目录清单，再还原到独立数据库并核对结构与业务表行数。原有私有配置文件需单独保护。不要把这些文件加入发布包或公开仓库。
