# 配置文件

[模型与服务](../docs/desktop/model-services.md) · [MCP 客户端](../docs/reference/mcp-compatibility.md#client-mode) · [远程访问](../docs/desktop/remote-access.md)

- 在源码部署中，把 [后端模板](../backend/.env.example) 复制为 `backend/.env`，填写私有数据库连接和需要的服务。保留已有配置。
- 自定义 MCP 时，把 [示例](mcp.servers.example.json) 复制为同目录的 `mcp.servers.json`，在 `backend/.env` 里设置 `MCP_CONFIG_PATH=../config/mcp.servers.json`。密钥使用环境变量引用。Fetch 的命令路径相对 JSON 所在目录解析。
- 现有用户显式配置的 `MCP_CONFIG_PATH=../mcp.servers.json` 仍可使用。保留原位置即可。如果选择迁移到 `config/`，请同时调整相对命令路径，例如 Windows 下的 `../mcp/fetch/.venv/Scripts/python.exe`。
- 安装版可用 Windows 模型设置管理服务。临时访问的安全码只在打开时生成，无需放入任何文件。
