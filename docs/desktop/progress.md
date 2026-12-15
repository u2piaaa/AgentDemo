# Windows 客户端与网页共用工作区 · 实施记录

## 2026-12-15 · 重启后的现场

- 用户希望像 MemoryBox 一样双击打开，网页先由本机浏览器访问。保留个人使用定位，不增加商业化模块。无登录自启动、无外网入口、无系统服务或防火墙改动。
- Windows 重启后，原版 5173、8000 和 PostgreSQL 均未运行。先从 run 恢复原有本机数据库和网页，两个端口均就绪。数据库为 0014_episode_ranges，无待执行任务或已启用的定时计划。
- 本地和公开仓库的 test、run 同为 72f52a5。确认工作树后，从 test 建立独立分支 codex/windows-desktop，单独构建和迁移测试库。保持原工作区的配置、数据和其他工作树不变。发布仍按功能分支、test、run 顺序验收与推送。

## 实现目标与验收依据

1. 一个 Windows 窗口和一个浏览器入口，共用同一份编译后的 React 前端、FastAPI 进程、PostgreSQL 数据和任务调度器。网页只监听回环地址。两个入口均能从零启动，重复打开聚焦现有实例。
2. 桌面端提供启动进度、就绪检查、重试、浏览器打开和托盘退出。检查端口和实例身份，遇到其他应用占用时不接管，不将登录信息发送给错误页面。只关闭自己启动的服务。
3. WebView2 使用独立的用户目录，系统浏览器单独登录。验证在两端登录相同账号时能看到同一对话和资料。跨端不在 URL 中传递凭据。未启用系统启动项。
4. 对已有安装，保留配置、会话和本机数据库。新环境的分发物不能含有账号、密钥、运行数据库、个人文件、日志或用户资料。安装、故障恢复、退出和卸载均要有明确步骤。
5. 真实演练冷启动、重复启动、打开网页、关闭窗口、恢复、断线和退出。验证浏览器聊天、来源、待审批请求、工具历史和窄屏布局。独立安装和检查过程只使用临时账号、受控服务和隔离数据库。

## 官方技术资料

Windows 前端采用系统 [WebView2 Evergreen Runtime](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution) 和 [WebView2 SDK](https://www.nuget.org/packages/Microsoft.Web.WebView2)，遵循[导航和宿主边界建议](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/security)。系统缺少运行时时提供可操作的提示并允许使用网页。
