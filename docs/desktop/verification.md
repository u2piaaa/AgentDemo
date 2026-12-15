# Windows 版验收记录

本次验收在 Windows x64 上完成，使用已安装的 .NET Framework 4.8.1、WebView2 Evergreen 和 Chrome。原有项目与新建资料目录分开检查。参考 [构建与维护](architecture.md)、[过程记录](progress.md)、[工作区功能验收](../memory-workspace/verification.md)。

## 2026-12-16 · 客户端与网页

| 验收项 | 方法与结果 |
| --- | --- |
| 重启后的现场 | 用户电脑重启后检查到网页、API、数据库均未启动。恢复原项目后端连接并记录结构版本。没有为测试再次重启电脑 |
| Windows 窗口 | 真实 WebView2 显示工作区登录页。关闭就绪窗口后，两个端口仍可用。再次双击恢复同一进程和同一窗口 |
| 两个入口 | 客户端和网页都使用本机编译资源。两个监听由同一后端持有。另一个启动器核验实例后复用服务，退出复用者不会停止原服务 |
| 独立会话 | 两个独立 Chrome 上下文分别登录。一个页面启用客户端入口显示标志，另一个页面使用常规浏览器。验证指定对话交接、草稿、同步新消息、资料空间和单端退出 |
| 工具审批 | 网页发起请求，在另一端取消，两处审批一起消失，受控 Fetch 无调用。另一次手机布局中刷新再确认，只执行一次，最终回答和工具历史可见 |
| 可访问性 | 构建后的应用在亮色桌面、深色手机、320 像素窄屏接受布局和 axe 检查。Windows 安装向导和客户端启动页另行观察 |
| 新目录 | 带中文和空格的路径创建个人库。两次登录使用不同会话，共读含中文和表情符号的对话。数据库只监听回环，普通角色，UTF-8，pgvector 0.8.7 |
| 更新与恢复 | 在沙箱安装、更新、卸载、重装，重新登录读取原始消息。运行中升级、安装包损坏、存在非清单文件时均拒绝修改。空目录首次启动约 11 至 13 秒，再次启动约 7 至 10 秒，仅为这台电脑上的观测 |
| 模型设置 | 以受控的回环服务跑通客户端加密配置、模型列表、一次流式生成和恢复默认配置。没有使用真实服务密钥测试外部模型 |
| 备份 | 对原库制作自定义归档，校验清单、摘要、恢复记录与结构版本。恢复到独立数据库时 15 张业务表的行数对齐。没有重建或迁移原库 |

## 可复查的检查命令

以下命令从仓库根目录启动。后端需要已完成迁移的本机测试数据库，`TEST_DATABASE_URL` 中的数据库名必须带 `test`，浏览器检查需要创建临时数据库的权限。不要把测试连接指向正在使用的个人工作区。

```powershell
.\desktop\Build-Windows.ps1
Set-Location backend
uv sync --locked --extra dev --python 3.12
uv run --locked --extra dev ruff check app tests scripts ../desktop
uv run --locked --extra dev python -m app.evals
uv run --locked --extra dev pytest --cov=app --cov-report=term-missing --cov-fail-under=80 -q
uv run --locked --extra dev python scripts/check_workspace.py
Set-Location ../frontend
npm audit --audit-level=high
Set-Location ..
```

- 后端 548 项通过，1 项显式外部服务测试未启用，覆盖率 89.95%。智能体评测 12/12。FastAPI 依赖中有一条遥测接口弃用提示。
- 前端 69 项通过，TypeScript 严格编译和生产构建完成。Windows 原生 58 项检查通过，客户端及安装程序均无编译警告。
- Windows 发行版验收使用内置运行环境和真实 PostgreSQL。程序清单、CRC、构建路径和常见凭据格式检查通过。没有把构建物、个人目录、模型密钥、截图、数据库、备份或日志放进提交。

## 使用边界

本版工作区只开放本机回环端口。不含公网部署、隧道、浏览器插件、系统启动项或捆绑模型权重。联网模型与外部工具的服务可用性取决于实际配置。安装程序为本地构建，未签发发布者证书。Windows 的应用信誉和组织策略可能影响运行。未在其他 Windows 机器、ARM 架构或全新操作系统镜像上验证。
