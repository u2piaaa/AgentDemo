# AgentDemo Windows 版 · 第三方组件

- 桌面端使用 [Microsoft Edge WebView2](https://developer.microsoft.com/microsoft-edge/webview2/)，相关许可与通知位于 WebView2 目录。WebView2 Evergreen 运行时由 Windows 环境提供。
- 使用 [CPython](https://www.python.org/) 和 [python-build-standalone](https://github.com/astral-sh/python-build-standalone) 的 Windows 发行版。Python 许可位于 workspace/runtime/python/LICENSE.txt。Python 包的作者、版本与许可记录见 python/Lib/site-packages 与 fetch 下的各个 dist-info 目录。
- 数据库使用 [PostgreSQL](https://www.postgresql.org/) 16.16 的 EDB Windows 发行版和 [pgvector](https://github.com/pgvector/pgvector/tree/v0.8.7) 0.8.7。相关许可位于 workspace/runtime/postgres 目录。程序使用 Microsoft Visual C++ 运行时组件，参见 [Microsoft 可再分发文件说明](https://learn.microsoft.com/en-us/visualstudio/releases/2022/redistribution)。
- 前端使用 React、Lucide、react-markdown、remark-gfm 等开源组件，随包提供的许可见 frontend 目录。锁定版本和依赖树见 [AgentDemo 源代码](https://github.com/u2piaaa/AgentDemo)。
- 随附本机中文检索编码器 bge-small-zh-v1.5-q8，相关声明见运行目录中的模型说明。未预置生成式对话模型权重或第三方账号。
- 可选的 [Cloudflare Tunnel 连接器](https://github.com/cloudflare/cloudflared) 需用户另行选择安装，未包含在安装包内。
- 选择 [localhost.run](https://localhost.run/docs/security) 或 [tunnl.gg](https://tunnl.gg/docs) 后调用 Windows 提供的 [OpenSSH 客户端](https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh_install_firstuse)。安装包不包含 ssh.exe。应用内置用于校验两家服务端身份的公开主机公钥。tunnl.gg 使用 Cloudflare 转发 HTTPS 流量，详见[服务方隐私说明](https://tunnl.gg/privacy)。
