# 配置文件

[模型与服务](../docs/desktop/model-services.md) · [MCP 客户端](../docs/reference/mcp-compatibility.md#client-mode) · [远程访问](../docs/desktop/remote-access.md)

| 运行方式 | 配置入口 | 资料范围 |
| --- | --- | --- |
| Windows 个人工作区 | 客户端的「模型与服务」 | 同一用户的桌面与网页共用 |
| 源码开发 | `backend/.env` 和自选 MCP 配置 | 开发数据库 |
| [独立服务器](../deploy/server/README.md) | 先在 deploy/server 运行 `python3 init.py`，再按[字段示例](../deploy/server/server.example.json)编辑私有的 `.local/server.json` | 服务器独立数据库，按登录账号隔离 |
| 临时访客 | 桌面「远程访问」，仅在开启时分配安全码 | 各自的临时空间 |

服务器不读取桌面配置或开发环境文件。保留初始化生成的连接串，不要用示例覆盖。密钥由部署者提供。服务端禁用本机工具和 MCP。详见[数据去向](../deploy/server/README.md#配置和数据去向)。

- 在源码开发中，把 [后端模板](../backend/.env.example) 复制为 `backend/.env`，填写私有数据库连接和需要的服务。保留已有配置。
- 自定义 MCP 时，把 [示例](mcp.servers.example.json) 复制为同目录的 `mcp.servers.json`，在 `backend/.env` 里设置 `MCP_CONFIG_PATH=../config/mcp.servers.json`。密钥使用环境变量引用。Fetch 的命令路径相对 JSON 所在目录解析。
- 现有用户显式配置的 `MCP_CONFIG_PATH=../mcp.servers.json` 仍可使用。保留原位置即可。如果选择迁移到 `config/`，请同时调整相对命令路径，例如 Windows 下的 `../mcp/fetch/.venv/Scripts/python.exe`。
- 安装版可用 Windows 模型设置管理服务。临时访问的安全码只在打开时生成，无需放入任何文件。
