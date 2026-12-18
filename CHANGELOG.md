# 更新记录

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
