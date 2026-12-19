# 用自己的服务器运行 AgentDemo

[Windows 客户端](../../docs/desktop/guide.md) · [临时访客](../../docs/desktop/remote-access.md) · [配置模板](server.example.json) · [实现与验收](../../docs/development/server-verification.md)

想从多台电脑登录同一个长期工作区时，部署这一套。服务器有独立的账号、数据库、历史、图谱和服务设置。**电脑上的资料不会自动同步。** 只想在本机用，直接双击 AgentDemo。只想让其他人短暂试用，打开桌面版「工作区设置 → 远程访问」。

| 要做的事 | 打开哪里 | 资料保存位置 |
| --- | --- | --- |
| 在 Windows 客户端和浏览器之间切换 | 双击 AgentDemo 或 AgentDemo 网页版 | 同一 Windows 用户的个人工作区 |
| 让获准使用服务器的人长期登录 | 打开部署者提供的独立服务器地址 | 服务器中的个人账号，每人分开 |
| 给访客一次性体验 | 进入专用访客网址，输入安全码 | 每个访客的临时空间 |

## 第一次开通

以下命令在一台自己管理的 Linux x86-64 主机上执行。使用 Docker Engine 28 或更新版本、支持 `up --wait` 的 Docker Compose 和 Python 3.11 以上。选用干净的稳定分支。首次构建会拉取基础镜像和锁定的 Python、Node 依赖，需要能连接镜像源和软件包仓库。构建不需要模型账号。关于回环端口的旧版本限制，见 [Docker 端口发布说明](https://docs.docker.com/engine/network/port-publishing/)。

```sh
git clone --branch run https://github.com/u2piaaa/AgentDemo.git
cd AgentDemo/deploy/server
python3 init.py
docker compose config --quiet
docker compose up --build --detach --wait
docker compose exec app python -m app.server probe
docker compose exec app python -m app.server create-user reader
```

最后一步会要求输入两次口令。用户名长 3 到 40 个字符，首字符可用英文字母、数字或下划线，后面还可用短横线和点号。口令长 15 到 128 个字符。请用自己生成的独立口令。网页没有抢先注册入口。管理员只需在主机上执行一次建号命令，日常使用者无需 Docker 权限。

在这台主机的浏览器打开 [服务器工作区](http://127.0.0.1:8787/)。看到「登录服务器工作区」和实际地址后，用新账号登录。点「资料库 → 写笔记」，试写“河岸档案的信标编号为 LAMP-216”。回到对话，选择「原文摘录」，问“河岸档案的信标编号是什么？”。点来源核对笔记。刷新页面，再回到同一个账号查看。此过程不需要 LLM 密钥。

**非默认端口**　如需使用 9887，在空目录首次运行时把上面的初始化替换成以下两行。后续每个终端都要先导出相同的端口，或在该目录的私有 `.env` 中仅设 `AGENTDEMO_PORT=9887`。已部署后换端口还应同步修改 `server.json` 的 `origin`，再重建应用容器。

```sh
export AGENTDEMO_PORT=9887
python3 init.py --port 9887
```

## 从另一台电脑打开

服务器只向宿主机的 `127.0.0.1` 发布一个端口，数据库没有宿主机映射。服务器自己有独立的网页和同源 API。桌面客户端可保持运行。不要把桌面、开发服务或数据库端口转发到公网。

**个人连接**　有 SSH 访问权时，在自己的电脑运行下面的命令，把 `user@your-server` 换成真实的登录目标。核实服务器主机密钥后，保持终端打开，在自己电脑的浏览器访问 [127.0.0.1:8787](http://127.0.0.1:8787/)。结束时按 Ctrl+C。使用其他端口时把两个 8787 同步替换成设置值。参见 [OpenSSH 本地转发](https://man.openbsd.org/ssh)。

```sh
ssh -NT -o ExitOnForwardFailure=yes -L 127.0.0.1:8787:127.0.0.1:8787 user@your-server
```

**已有私网与 HTTPS 域名**　可以让受信任设备通过私网反向代理登录。为独立服务准备专用域名和受信任的证书。把 `origin` 改为完整来源，例如 `https://workspace.example.org`。如使用非默认端口，请加端口。只填小写域名及协议，不含路径、结尾斜杠或默认的 443。网页与 API 始终走同一个站点的根路径。

[Caddy 示例](Caddyfile.example)针对单独运行在同一宿主机的实例，使用管理员提供的证书，示例只监听回环。要开放给私网设备，先在防火墙和私网中限制来源，再把域名、证书、绑定的私网 IP 和上游端口换成实际值。保留浏览器原始 Host、Origin 和 Authorization。不要缓存 API 响应或缓冲聊天事件流。另见 [Caddy 反向代理文档](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)。应用忽略代理提供的客户端 IP，经过同一反代的登录可能共用频率额度。此配置用于受控用户，未对公共注册或面向陌生人的开放站点作容量与安全验收。

## 配置和数据去向

- [初始化程序](init.py)生成 `deploy/server/.local/`。已有目录会停止，不覆盖、不续写。目录权限为 0700。其内的 `postgres-password` 和 `app-password` 只挂给数据库，`server.json` 只挂给应用。后者含应用专用连接串。Linux 下文件允许挂载它们的容器进程读取，依靠私有父目录隔离宿主机其他账号。请保留目录权限，勿把单个文件复制到公共目录。详见 [Compose 文件型密钥](https://docs.docker.com/compose/how-tos/use-secrets/)。
- 持久卷 `agentdemo-server_pgdata` 存放 PostgreSQL 数据。初始化脚本只在空卷首次运行。只改密码文件不会轮换已建立的数据库登录。存在旧卷却丢失配置时，先恢复备份，切勿重新初始化或删除卷。
- `backend/.env` 属于普通源码入口。服务器通过 `AGENTDEMO_SERVER_CONFIG` 读取独立 JSON，拒绝未知设置，忽略环境中的桌面密钥和服务地址。默认没有外部模型、嵌入、重排或联网搜索。供浏览器使用的账号无需配置密钥。
- 部署者可编辑 `.local/server.json`。保留生成的 `database_url` 和 `origin`，其余按需设置。[示例](server.example.json)中的字段沿用[模型与服务](../../docs/desktop/model-services.md)的协议语义，字段名用小写。配置后运行 `docker compose up --detach --wait --force-recreate app`，在「工作区设置」核对来源与启用情况。
- 每个账号的数据按账号授权。模型和搜索服务由部署者统一提供。部署者有主机及数据库管理权限。登录前确认地址，上传前确认接收方。要从桌面迁入，先从桌面导出所需内容，再登录服务器，选「导入项目文档」或「导入对话历史」并核对预览。导出文件和备份包含正文，均需单独保护。服务器不会自动连接桌面或继承其 API。

| 在 JSON 中选填 | 行为与数据范围 |
| --- | --- |
| `llm_base_url`、`llm_chat_model`、`llm_api_key`、`llm_options` | 选择生成式对话模型后，问题、参与回答的记忆、资料摘录及工具结果可能发送到该服务。支持 `chat-completions`、`responses`、`messages`。地址按服务填写，保留所需版本路径 |
| `secondary_llm_*`、`chat_services` | 每项分别设置端点、模型与认证。附加服务可用 `{"id":"research","base_url":"https://model.example/v1","models":["my-model"],"api_key":""}` 这种结构，使用前填写自己的真实值 |
| `embedding_*` | 配置可用的嵌入服务后，建索引、重建与检索可能发送文档分段或查询。即使没有选择聊天模型也要先核对索引设置 |
| `rag_rerank_mode`、`rag_rerank_url`、`rag_rerank_model`、`rag_rerank_api_key` | 默认内部排序。切到 `api` 并完整配置后，可将查询和候选摘录发送给重排服务 |
| `web_search_provider`、`web_search_base_url`、`web_search_api_key` | 默认 `disabled`。启用后仍需确认搜索，查询词会发往所选服务。服务器不自动跟进抓取网页，不启动 MCP 或本机文件工具 |

当前镜像不内置 Windows 的离线向量模型。空配置可使用关键词检索、原文摘录和正文图谱。浏览器导入的文件会传到这台服务器。容器中的回环地址指向容器自身。请勿把工作站上的回环模型地址直接照搬进来。使用外部服务时选择经核实的 HTTPS 地址。不要把令牌放进前端或 URL。

## 日常维护

在 `deploy/server` 下执行。部署者可为其他人逐个建号，也可以重置口令。重置成功后，该账号已有会话同时失效。输入密码时使用交互提示。脚本如需非交互输入，可使用 `--password-stdin` 并从受保护的凭据来源向标准输入写入一行，不要把密码放入命令参数、日志或环境文件模板。

```sh
docker compose ps
docker compose exec app python -m app.server check
docker compose exec app python -m app.server reset-password reader
docker compose stop
docker compose start
```

`check` 只检查配置和数据库。`probe` 访问当前服务的就绪和身份接口。若登录报错，先查容器健康状态和这两项，再用真实账号保存并重读一条虚构笔记。遇到 400 或 403，先核对浏览器地址与 `origin`，不要放宽来源校验。遇到 429，按提示等待后再试。

## 备份、升级与恢复

**升级前**　暂停写入。下例从宿主机在用户主目录创建独立私有目录。确认空间足够。数据库、整份私有配置、端口和当前提交号都要保留，备份应另有受保护的副本。不要提交 Git，勿放进临时清理目录。

```sh
set -eu
umask 077
backup="$(mktemp -d "$HOME/agentdemo-backup-XXXXXXXX")"
docker compose stop app
git rev-parse HEAD > "$backup/revision"
cp -R .local "$backup/server-state"
docker compose exec -T db pg_dump -w -U agentdemo_app --no-owner --no-acl --no-comments -Fc -d agentdemo_server > "$backup/server.dump"
docker compose exec -T db pg_restore --list < "$backup/server.dump" > "$backup/contents"
printf '%s\n' "$backup"
```

**升级**　先做一次独立恢复演练。切到已验证的目标版本，保留原项目名、卷和私有配置，先构建新镜像，再显式迁移。服务只自动初始化空库。旧版资料库若需升级会拒绝直接启动。

```sh
docker compose build app
docker compose up --detach --wait db
docker compose run --rm --no-deps app python -m app.server migrate
docker compose up --detach --wait app
docker compose exec app python -m app.server probe
```

**恢复演练或回退**　在同版本的新检出目录使用独立 Compose 项目名和未占用的端口。先确认练习项目名与数据卷没有使用者，目标目录没有已有配置。下例在空库恢复受信任的自有备份，不覆盖原库，不使用清空选项。先只启动数据库，阻止应用抢先迁移。保留原项目直到核对完版号、账号、资料与图谱。

```sh
export AGENTDEMO_PORT=9887
python3 init.py --port 9887
docker compose -p agentdemo-recovery up --detach --wait db
docker compose -p agentdemo-recovery exec -T db pg_restore -w -U agentdemo_app --no-owner --no-acl --no-comments --exit-on-error --single-transaction -d agentdemo_server < "$backup/server.dump"
docker compose -p agentdemo-recovery exec -T db psql -XAtw -U agentdemo_app -d agentdemo_server -c 'SELECT version_num FROM alembic_version'
```

备份包含已登录会话和定时任务。演练时保持应用停止，先核对记录。实际接管时退出旧实例，先在隔离环境确认待运行任务、会话撤销及可用服务，按需要从备份恢复服务项，保留新项目的数据库地址与来源。再以同一 `-p agentdemo-recovery` 前缀执行 `up --build --detach --wait app`。原库仍在时不要对其再次还原。参考 PostgreSQL 16 的 [pg_dump](https://www.postgresql.org/docs/16/app-pgdump.html) 和 [pg_restore](https://www.postgresql.org/docs/16/app-pgrestore.html)。
