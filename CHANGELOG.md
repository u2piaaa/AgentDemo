# 更新记录

## 2.2.2

- 在正文关系图中展开[沿途依据](docs/memory-workspace/body-atlas.md#逐步核对沿途依据)，逐步查看关系方向、出处与高亮原文。定位链接不会带出途经内容。
- 改善人物和地名边界，区分地域联系、明确来源与有保留的叙述。聚焦时让不同类型的关系都有机会进入结果，保留来源筛选和原文核对。
- 继续使用数据库版本 `0016_body_atlas`。首次访问时按范围重建正文索引。见[实施与复测](docs/memory-workspace/body-atlas-verification.md)。

## 2.2.1

- 正文词云优先容纳靠前的长名称，完整名称在检索结果中置顶。改进器物、人物、地名和组织的识别，减少叙述词混入专名。
- 从原文核对并列标注的双语名称，沿关联连续浏览后可返回之前的对象。支持 [本机定位链接](docs/memory-workspace/body-atlas.md#回到同一位置)。
- 排序时减少相邻段重复文字的影响。更新后按需分批重建正文索引，数据库仍为 `0016_body_atlas`。见[复测与取舍](docs/memory-workspace/body-atlas-verification.md)。

## 2.2.0

- [正文词云与关系图](docs/memory-workspace/body-atlas.md)按空间分批索引，支持名称、类别和来源筛选。可沿关系回到具体原句，区分直接表达与同段出现。保留来源与记忆视图。
- Windows 安装版增加离线多语段落排序，改进英文姓名的匹配。用户明确选择的少量资料支持中英跨语言查找。
- 数据库升级到 `0016_body_atlas`，增加三张派生索引表。见[迁移说明](docs/development/release-operations.md)与[验收记录](docs/memory-workspace/body-atlas-verification.md)。

## 2.1.6

- Windows「远程访问」增加 [tunnl.gg 临时地址](docs/desktop/remote-access.md#用-windows-自带的-openssh-开启备用地址)。仍默认关闭，优先 Cloudflare。申请受限时可手动选择两种 OpenSSH 入口之一，核对中继方并重新授权。
- 首次提交安全码允许等待 36 秒。若未收到确认，可在原页核对会话，无需重发一次性码。已进入访客空间的断网锁定时限仍为 30 秒。
- 访客网关请求中继保持响应原样，继续禁止缓存。自管地址及浏览器验收会避开浏览器拒绝访问的端口。[线路试验与限制](docs/desktop/remote-verification.md#真实公网验证)

## 2.1.5

- 缩小访客页首次打开和刷新需要传输的网页资源。按网关实际压缩方式统计，每种资源各算一次，由 89,735 字节降到 27,549 字节。[慢网对照与限制](docs/desktop/remote-verification.md#验证范围和限制)
- 访客连续两次输入超过 12,000 字时，保留上一次合法草稿。提交、引用、中文输入和多标签页退出经过实际浏览器验证。
- 从源码更新时，请在 `frontend` 运行 `npm ci` 和 `npm run build`。个人工作区和访客页独立构建，两个入口一起交付。没有新增访客联网服务、账号或数据库迁移。[构建方式](docs/desktop/architecture.md#215-访客网页构建)

## 2.1.4

- 首次下载 Cloudflare 连接器时，只要还有数据写入，就可以继续等待，单次最多 60 分钟。安装成功后仍须手动开启访问。[下载进度与取消](docs/desktop/remote-access.md#下载进度与取消)
- 桌面和本机网页同时打开时，旧窗口只能取消原来的下载。新一轮会继续，两个窗口都能刷新查看。更新后请重新载入旧网页。本次没有数据库迁移或新服务。
- 慢网上传访客资料时，浏览器可在主机支持的情况下压缩大段文字。等待较久会核对会话，回执丢失时先检查主机是否已经保存。保留无有效认证 30 秒锁页的规则。[提交资料与确认](docs/desktop/remote-access.md#提交资料与确认)
- 在支持 Web Locks 的浏览器里，一页退出期间另一页会提示稍后再进入，避免安全码用掉后被旧回执登出。[多标签页操作](docs/desktop/remote-access.md#访问与数据边界)
- 增加统一的[手动清理入口和只读盘点命令](docs/desktop/cache.md)，可从各个工作树定位主仓库的 `.local/cleanup`。
- Windows 构建现在能识别带长度的提前断流，按原次数上限重试。完整包摘要不符仍会中止构建。[过程](docs/desktop/progress.md) · [验收](docs/desktop/verification.md)

## 2.1.3

- 修正慢网刷新时，访客资料还在传输却被提前判为超时的问题。可查看进度、取消本次恢复或重新检查连接。[使用说明](docs/desktop/remote-access.md#慢网恢复与取消)
- 有资料或历史的访客页在刷新完成后重新核对权限。另一页清空或替换资料时，丢弃已过时的正文并尝试同步一次。页面休眠、后退或断线后，逾期的响应无法解锁页面。
- 同一访客多个页面请求过多时，后台轮询会暂停 6 秒。保留本机免登录、手动分享和 30 秒失联锁页，无需迁移数据库或配置新服务。[验证记录](docs/desktop/verification.md)

## 2.1.2

- 保留 Cloudflare 默认入口。Windows 用户可在[远程访问](docs/desktop/remote-access.md#用-windows-自带的-openssh-开启备用地址)手动选择 localhost.run，使用系统 OpenSSH 客户端。遇到地址申请限流可直接进入备用设置，仍需重新确认。关闭访问时自动停止托管连接。
- 访客网页在脚本加载期间显示等待提示。压缩固定网页资源，资料保存成功后和问答更新时减少重复传输。重载可恢复完整资料和问答。另一个标签页更换了资料时，原页面会保留草稿，等访客核对后再提交。
- 手动刷新即时复检连接器和系统组件。禁止将数据库常用端口 5432 作为访客转发目标。无需迁移数据库。参见[实际连接与已知限制](docs/desktop/remote-verification.md#真实公网验证)。

## 2.1.1

- 临时地址支持在[连接方式](docs/desktop/remote-access.md#选择临时地址的连接方式)中选择「仅 TCP（HTTP/2）」。适用于 UDP 受限且允许向 Cloudflare 发起 TCP 7844 出站连接的网络。默认仍为自动，每次更改都需重新确认。
- 区分申请地址时的 429 和连接超时。更改协议无法解除限流，程序不会自动再申请。自管隧道与访客数据范围保持不变。
- [Windows 源码指南](docs/development/getting-started.md)与浏览器验收统一推荐安装版使用的 CPython 3.14.11。插件、模型和数据库均无需迁移。

## 2.1.0

- Windows 本机工作区新增可选的[远程访问](docs/desktop/remote-access.md)。支持临时地址和已配置的 HTTPS 隧道。一次性安全码进入独立访客页，临时对话、摘录和图谱不写入个人资料库。
- 增加可取消的连接器安装、校验和关闭处理。客户端和本机浏览器保持原有的登录和数据规则。
- 新增[自管隧道的源码入口](docs/desktop/remote-access.md#从源码单独运行访客入口)和[访客页实测说明](docs/desktop/remote-verification.md)。默认自动化检查与个人服务配置隔离。
- [重新组织仓库](docs/development/repository-layout.md)，新增开发、配置和示例入口。原根目录启动命令仍然可用。显式配置的旧 MCP 路径继续生效。

## 2.0.1

[使用变化与复测](docs/desktop/reliability.md) 包括窗口内草稿、工单编号匹配、图谱更正、网页正文与工具执行记录。

## 2.0.0

[功能回放](docs/AgentDemo-2.0-交付报告.html) 展示分步执行、搜索核对、知识图谱和模型服务配置。
