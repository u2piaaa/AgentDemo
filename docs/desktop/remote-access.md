# 让其他网络的访客使用 AgentDemo

[使用指南](guide.md) · [服务与数据去向](api-review.md) · [实测与限制](remote-verification.md) · [安装验收](verification.md) · [转发示例](../../examples/remote/Caddyfile.example)

Windows 安装版默认关闭远程访问，启动时不会安装连接器或建立公网连接。双击「AgentDemo」或「AgentDemo 网页版」，在本机工作区打开 **工作区设置 → 远程访问**。只有经过当前 Windows 身份校验的本机工作区可以操作。用密码登录的普通网页账号和开发服务器没有远程管理权限。

## 没有域名或服务器

1. 点「设置远程访问」，选择「Cloudflare 临时地址」。首次使用点「下载并校验 cloudflared」。此操作从 GitHub 官方发行源下载 Windows x64 连接器，完成校验后才放入应用的专用目录。支持取消。没有成功安装时仍可用本机工作区。
2. 选择访问时长和访客模型。默认 15 分钟和「本地摘录」。也可以选择 1、4 或 8 小时。选择模型后先核对服务名与主机，它会收到访客的问题和相关文字，并可能消耗你配置的服务额度。
3. 确认访问范围和数据去向，点「开启远程访问」。等待「已开启」。此时连接器已接通，临时域名可能仍需时间生效。将 **访客地址** 与 **安全码** 通过不同渠道发给受邀者。无需提供 Windows 登录信息、模型密钥或启动密码。
4. 访客在自己的浏览器打开 HTTPS 地址。若提示域名无法解析或出现 Cloudflare 错误页，请稍等再刷新原地址，无需为此换码。核对网址并看到 AgentDemo「进入访客空间」后再输入安全码。主人若已重新开启，请索取新地址和新码。可粘贴文字或导入 UTF-8 编码的 TXT、Markdown，再点「使用资料」。手机上可点「资料与图谱」返回资料页。试问 [合成工单](../../examples/README.md) 的恢复地点，或点「查看知识图谱」。
5. 每个安全码只可兑换一次，最长 10 分钟，访问到期后不能继续使用。离开设置页后不能查看原码，已发送的码仍可在有效期内兑换。用「换一个安全码」邀请下一位，未兑换的旧码立即失效，已连接访客不受影响。同时最多 5 位。请勿把安全码放在网址中。
6. 在本机任一页面点「远程访问中」回到设置，点「关闭远程访问」即可撤销全部访问。锁定 AgentDemo 工作区、切换本机绑定账号、修改启动密码、从托盘退出程序或到期也会关闭。**只关闭窗口会留在托盘，分享会继续。** 电脑必须保持运行和联网。重启不会恢复分享。

[Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) 用于临时试用。每次生成新地址，没有可用性保证，并发在途请求最多 200 个，不支持 SSE。访客页面使用有界的短请求读取回答进度。原本机流式聊天、工具审批与执行记录保持不变。正式部署请使用你控制的独立 HTTPS 域名和隧道。

## 选择临时地址的连接方式

连接器校验通过后，在「Cloudflare 临时地址」下展开「连接方式」。默认「自动」先尝试 QUIC，在满足连接器的回退条件时可改用 HTTP/2。网络限制 UDP 且管理员允许向 Cloudflare 的 TCP 7844 端口发起出站连接时，可直接选「仅 TCP（HTTP/2）」。无需开放本机入站端口。请遵守所在网络的访问策略。

这个选择只影响本机连接器到 Cloudflare 的传输，访客仍使用同样的 HTTPS 和一次性安全码。切换后需重新勾选确认。状态栏显示本次选择，自动模式下不推断实际协商的协议。关闭设置重新打开时恢复「自动」。程序不会因失败自动申请新地址。

**申请地址出现 429 时请等服务恢复。** 地址申请在隧道建连之前完成，切换连接方式无法解除限流。也可手动选择下方的 localhost.run 备用地址，或使用已有的自管入口。参见[连接器协议说明](https://developers.cloudflare.com/tunnel/reference/run-parameters/#protocol)和[地址申请顺序](https://github.com/cloudflare/cloudflared/blob/2026.12.2/cmd/cloudflared/tunnel/quick_tunnel.go#L143-L225)。

## 用 Windows 自带的 OpenSSH 开启备用地址

不需要域名、服务器或 localhost.run 账号。如果网络允许连接外部 SSH 服务，可在设置中主动选择「localhost.run 临时地址」。Cloudflare 申请遇到 429 时也可点「改用 localhost.run」。这个按钮只打开设置，不会替你连接。

1. 查看 Windows 的「可选功能」。若缺少 OpenSSH，请按[微软说明](https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh_install_firstuse)添加 **OpenSSH 客户端**，回到设置点「刷新状态」。这里只需要客户端。无需启动 SSH 服务器或开放入站端口。
2. 查看数据范围，选定时长和访客模型，重新勾选确认并开启。电脑通过 TCP 22 主动连接 [localhost.run](https://localhost.run/docs/cli)。应用只转发本次临时访客端口，使用系统目录中的客户端，不使用个人 SSH 身份、密钥或连接配置。
3. 访客先核对完整的 HTTPS 网址。看到「正在载入访客空间」时等候脚本就绪，出现「进入访客空间」后再向邀请人索取安全码。**不要把安全码填入其他页面。** 若载入太慢导致旧码过期，主人可以换码，访客不必重开页面。
4. 结束时点「关闭远程访问」。应用会停止自己的连接。网络中断或服务商另分配地址时，此次访问结束，需重新确认、开启并分发新的地址和安全码。

[临时域名会轮换，带宽由用户共享](https://localhost.run/docs/free-tier)。不保证可用时长和速度。服务商会[解密 HTTPS](https://localhost.run/docs/security)，可读取安全码、会话 Cookie 和访客内容，且[说明会保留取证日志](https://localhost.run/blog/2026/hashicorp-ci-compromise/)。日志具体字段和保存时间未核实。只邀请可信的人处理适合经过第三方的资料。关闭分享无法清除第三方记录。

若系统组件未通过校验，请先检查 Windows 可选功能。若连接超时，请核对网络是否允许该服务。若官方主机密钥或临时域名格式发生变化，旧版本可能拒绝连接，应先核对来源并更新软件，保留身份校验。两种临时方式不会自动切换、反复申请或在下次启动时恢复。

## 已经有 HTTPS 隧道

1. 准备**专用子域名**，例如 `https://guest.example.org`。不要与其它网站、同源脚本、Service Worker、个人工作区或管理界面共享这个来源。只填写 HTTPS 来源，不附路径、参数、账号、片段。需要时可指定公网 HTTPS 端口。
2. 选择「自管隧道」，填入网址并选择空闲本机端口，例如 17837。开启后只监听 `http://127.0.0.1:17837`。这里显示的「已开启」代表本机访客服务就绪。域名、证书、DNS 和转发服务由你管理。
3. 令同一台电脑上的转发客户端只指向上一步的访客端口，保留浏览器请求的公开 `Host`（含非默认端口），由可信的 HTTPS 网关覆盖 `X-Forwarded-Proto` 为 `https`。保持原始 `Origin`、POST JSON 和 Cookie 头。不要缓存页面、API 或记录请求体、Cookie。仅允许受信任的 HTTPS 站点接入，HTTP 只做跳转。参照 [Caddy 参数](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy) 和[示例文件](../../examples/remote/Caddyfile.example)。
4. 用另一网络的浏览器打开网址，应先看到「进入访客空间」。只要看到了个人聊天、项目登录页或客户端模型设置，立即关闭转发，核对目标是否填错。**不要把 5173、8000、5432、开发服务器或任何个人 API 转发到公网。**
5. 关闭分享时 AgentDemo 会释放访客端口。自管隧道进程仍由你管理，请一并停用，避免它将访问转给将来复用该端口的其它程序。

## 已有固定域名的 Cloudflare 隧道

已有[本地管理的隧道](https://developers.cloudflare.com/tunnel/features/locally-managed-tunnels/create-local-tunnel/)和独立域名时，可以在 AgentDemo 里选择「自管隧道」。此选项由你独立维护连接器，应用不会读取此隧道的凭据。

1. 复制[命名隧道示例](../../examples/remote/cloudflared.yml.example)到仓库之外，例如 `$HOME\.cloudflared\agentdemo.yml`。更新隧道 UUID、凭据文件的绝对路径、专用主机名和本机访客端口。凭据 JSON 只交给自己的连接器。不要覆盖其他服务的配置。
2. 确认这个主机名已指向该隧道，并且没有其他来源、脚本或缓存规则共用此地址。按[官方配置校验说明](https://developers.cloudflare.com/tunnel/features/locally-managed-tunnels/configuration-file/)在 PowerShell 中检查。下面的命令仅验证规则，先把域名替换成实际值。访客状态路径应匹配第 0 条规则，个人 API 应匹配第 1 条并返回 404。

```powershell
$config = Join-Path $HOME '.cloudflared\agentdemo.yml'
cloudflared tunnel --config $config ingress validate
cloudflared tunnel --config $config ingress rule https://guest.example.org/visit/state
cloudflared tunnel --config $config ingress rule https://guest.example.org/api/auth/status
```

3. 用相同的公开 HTTPS 地址和端口开启 AgentDemo 的自管入口。确认目标只指向本机访客端口后，再用自己的连接器启动这个专用隧道。你可以在上面的终端运行 `cloudflared tunnel --config $config run <隧道UUID>`，将占位符连同尖括号替换成实际 UUID。结束时停止转发进程并关闭分享。不要把它设为转发到可被其他应用复用的常开端口。

## 从源码单独运行访客入口

已经有 HTTPS 转发服务时，可以只运行访客页。按[开发环境准备](../development/getting-started.md#first-installation)安装 Python 与前端依赖并构建网页。以下命令在项目根目录执行。替换为你控制的独立域名。访客进程本身不需要 PostgreSQL、个人工作区或客户端。

```sh
cd backend
uv run --locked --extra dev python -m scripts.share_visitors --origin https://guest.example.org --port 17837 --minutes 15
```

在自己的交互终端核对转发目标，键入 `START` 确认。输入 `S` 查看人数，`N` 换码，`Q` 关闭入口。非 Windows 终端需按回车。不要开启终端录像或保留包含安全码的输出。命令拒绝将安全码重定向到文件。该进程独立运行，不会随另一个客户端锁定而停止。退出后也要关闭你自己的转发程序。

默认使用本地摘录。明确添加 `--model default` 才授权访客使用 `backend/.env` 配置的主模型。先核对终端显示的服务主机。命令只启动回环入口，不安装连接器，不更改 DNS 或证书，不能用来远程操作本机软件。

## 访问与数据边界

- 分享的是临时访客工作区。每个安全码兑换为一个独立浏览器会话，同一来源下共用 Cookie 的标签页共用此会话。切勿把给访客的地址误作个人工作区的远程登录入口。
- 多个标签页共用一份资料。若看到「另一个页面已修改资料」，先核对「已应用」中的新正文，再决定是否重新提问、应用草稿或清空。系统不会自动重发刚才的操作。已打开的老版本页面请先刷新。
- 访客不能查看邀请人的对话、资料、记忆、任务、账号、配置、密钥或工具，无法发起 MCP、仓库、文件、搜索访问或执行模型工具。访客页面只加载自己的网页资源和 `/visit/` 接口。客户端原来的两个端口仍然只在本机提供服务。
- 访客每次可使用一份最多 12,000 字的文本。选择文件时先由浏览器读取，确认「使用资料」后才将文字发送给主机。最多保留 12 轮临时问答。连续 30 分钟没有向服务端提交操作、退出访客空间或结束分享后清空服务端内存。只阅读、输入草稿和后台刷新均不延长时限。单独关闭访客标签页可能仍能在有效期内重新进入。清除或撤销无法收回他人已看到、复制或下载的内容。
- 在访客页运行期间，若连续 30 秒没有收到有效的会话状态，页面将锁定并清空视图。浏览器休眠或冻结时计时可能暂停。恢复网络后可以重新检查连接。页面锁定不代表服务端已撤销访问。
- **离开公用设备前**，请在访客页点「退出」并等待成功确认。确认退出时立即隐藏本页，主机收到请求后才清空临时内容。如果出现「未能确认服务端退出」，浏览器的 Cookie 可能仍有效。请恢复连接后在原页点「重试退出」，或请邀请人关闭本次分享。未收到退出结果时，仅在当前浏览历史项保留退出待确认标记，避免刷新这个页面时重新展示资料。新标签页和其他已打开的页面可能仍可访问。
- 各访客在浏览器和邀请人本机的临时内存中处理自己的内容，不写入个人数据库。**HTTPS 在隧道服务处解密。** 邀请人控制主机，隧道运营方可能处理网址、IP、请求、验证码、Cookie 和内容。传输期间请勿提交敏感资料。外部服务的数据保留规则由该服务决定。
- 本地摘录仅用访客的文字做关键词和完整编号匹配。关系图提取同样只读这些文字，最多展示前 20 个不同事项，仍会处理这些事项后面的明确更正。含敏感标记的资料不生成图谱。过长且未断句的内容、复杂指代和多词英文项目名可能无法准确识别。宜用完整句子写明项目、事项和结论。若邀请人显式授权一个生成模型，当前问题、最多三轮历史和匹配的资料片段会发给该服务。每位访客同时只能生成一个回答，全局最多两个。每分钟每位访客最多发出 10 次提问，所有访客合计最多 30 次。界面不会把连接凭证交给访客。
- 邀请码和来访会话仅存摘要，访问 Cookie 带有 `Secure`、`HttpOnly`、`SameSite=Strict`，请求同时校验 HTTPS 转发标记、公开主机与同源来源。参考 [OWASP 会话管理](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) 和[跨站请求防护](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)。

## 下载、故障与回退

- 自动下载只请求 GitHub 官方发行 API 和受限的官方发行文件地址。锁定 [cloudflared 2026.12.2](https://github.com/cloudflare/cloudflared/releases/tag/2026.12.2) 的 `cloudflared-windows-amd64.exe`，大小 56,006,800 字节。SHA-256 为 `6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264`。
- 手动部署时核对摘要后将文件重命名为 `cloudflared.exe`。独立安装的路径为 `%LOCALAPPDATA%\AgentDemo\Personal\.local\desktop\connectors\cloudflared.exe`，关联工作区的路径为项目的 `.local/desktop/connectors/cloudflared.exe`。已有文件不合规时不会覆盖。应用不搜索 PATH，不要求手动粘贴隧道 token。
- 下载被限流、证书验证失败或连接器无法启动时，检查网络策略并重新核对版本。不要关闭 TLS 校验。建连超时或掉线后旧会话会结束。重新开启会产生新地址和新码。自管地址返回 403 时先检查转发协议、Host 和来源，返回 502 时检查服务是否已停止或端口填错。
- 申请临时地址提示 429，表示临时服务当前限制了申请。稍后再手动尝试，也可以重新确认后改用 localhost.run 或自管隧道。GitHub 限制下载与 Cloudflare 限制申请是两个独立步骤。下载成功后无需因申请失败而重新下载。
- 连接超时时，请管理员核对[Cloudflare 的出站连接要求](https://developers.cloudflare.com/tunnel/configuration/)，包括 TCP 或 UDP 7844。不要打开本机入站端口，避免把个人服务暴露出去。
- 在很慢的网络上，访客首次进入和提交资料可能需要数十秒。30 秒没有收到有效会话状态时页面会先锁定。重试连接后请核对当前资料是否已经提交。手动刷新会丢失尚未提交的草稿。
- 这次没有数据库迁移。恢复本机使用只需关闭分享。需要移除可选连接器时先从托盘退出，确认连接器没有运行，再单独移除以上专用文件。不要删除整个资料目录。程序版本回退前先[备份资料](architecture.md#验证与恢复)。
