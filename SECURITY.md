# 安全问题报告

## 独立服务器

请使用[独立服务器配置](deploy/server/README.md)。把 `deploy/server/.local/`、数据库备份、证书私钥、会话和访问日志保留在受保护的目录。不要提交到 Git 或随问题报告发送。个人端口、开发端口和数据库端口均应避免公开。报告账号隔离问题时请使用虚构资料。

## 私下报告

如果发现跨账号或跨空间读取资料、跳过工具审批、泄露凭据等安全问题，请勿在公开 Issue、拉取请求或评论中披露细节。

1. 打开仓库的 [Security 页面](https://github.com/u2piaaa/AgentDemo/security)。若有 **Report a vulnerability** 按钮，请通过该表单私下提交。
2. 如果没有这个按钮，可在 [Issues](https://github.com/u2piaaa/AgentDemo/issues) 创建空白问题，仅写“请提供安全问题的私下联系渠道”。等待维护者提供私下渠道后再发送细节。GitHub 的[私下报告功能](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately)需仓库单独启用。

## 私下报告可提供的信息

- 版本或提交号、操作系统、客户端或浏览器、安装版或源码启动方式。
- 涉及的功能、需要的权限、预期边界及实际影响。请标明是否启用了模型、搜索、MCP、定时任务或外部访问。
- 在本人控制的测试环境中用虚构资料复现的最短步骤，必要时附已脱敏的错误摘要。请勿发送个人资料库、原始聊天、服务密钥、会话令牌、系统身份文件或完整配置。

## 数据与执行边界

- 安装版默认使用当前 Windows 用户的本地工作区。共享同一系统账号的人可能访问相同资料。有关启动密码和本机访问条件，请查阅[使用指南](docs/desktop/guide.md)。
- 排查[远程访问](docs/desktop/remote-access.md)时，请区分本机邀请端和访客页，说明隧道类型。不要公开邀请网址、安全码、隧道凭据或访问日志。
- 选择外部服务时，问题、摘录、搜索词或工具参数可能离开本机。请先核对[第三方调用清单](docs/desktop/api-review.md)、[模型配置](docs/desktop/model-services.md)和当前资料范围。
- 本地插件会加载 Python 代码，标准输入输出模式的 MCP 服务会启动本地程序。只安装可信来源的实现，复核权限和启动配置。详见[插件说明](docs/development/plugin-authoring.md)与 [MCP 支持范围](docs/reference/mcp-compatibility.md)。

普通功能问题请参考[贡献指南](CONTRIBUTING.md)。
