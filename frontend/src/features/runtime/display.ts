/** Keep the stored protocol values unchanged. Only display localized descriptions. */
const labels: Record<string, string> = {
  skipped: "已跳过", running: "执行中", success: "成功", succeeded: "已完成", failed: "失败", timeout: "超时",
  queued: "排队中", stale: "已中断", pending: "等待中", blocked: "已拦截", cancelled: "已取消",
  approved: "已批准", completed: "已完成", disabled: "已停用", ready: "就绪", available: "可用",
  unavailable: "不可用", connected: "已连接", error: "异常", read: "读取", network: "网络",
  "Tool configuration changed. Check the target and submit a new request.": "工具配置已变化，请核对目标并重新请求。",
  "Fetch is unavailable. Use the saved search snippets.": "网页读取不可用，回答会使用已有的搜索摘要。",
  "Confirmed by the user.": "已通过本次确认。",
  "The requested file has already been read.": "已读取所需文件。",
  "The requested GitHub repository content has already been read.": "已读取 GitHub 仓库内容。",
  "The requested web page has already been fetched.": "已获取网页内容。",
  "The requested Hugging Face MCP lookup has already been completed.": "已完成 Hugging Face 查询。",
  "The web has already been searched.": "已完成网络搜索。",
  "The user asked to read a local file before answering.": "回答前需要读取指定的本地文件。",
  "The user asked for current or external web information.": "需要联网查询时效性信息或外部资料。",
  "The user asked about available tools.": "查看当前可用工具。",
  "No tool is needed for this message.": "本轮无需使用工具。",
  "No tool call was used for this response.": "本轮未调用工具。",
  "The user asked to read a specific web page, but the fetch MCP tool is not available.": "当前无法使用 Fetch MCP 读取网页。",
  "The user asked to fetch and summarize a specific web page URL.": "通过 Fetch MCP 读取指定网页，供回答时参考。",
  "The user shared a GitHub link, so read repository content through GitHub MCP before answering.": "使用 GitHub MCP 读取链接指向的仓库内容。",
  "The user asked to search or read Hugging Face Hub resources through MCP.": "通过 MCP 搜索或读取 Hugging Face Hub 资源。",
  "Fetch this search result page to supplement the saved search snippets.": "读取搜索结果中的页面，核对摘要和原文。",
  "Tool requires confirmation before execution": "等待你批准这次调用",
  "Approval expired; send a new request.": "本次确认已过期，请重新提问。",
  "Approval consumed. See the continuation and tool history for the execution outcome.": "已批准。可在后续回复和工具历史中查看执行结果。",
  "Username is already taken": "该用户名已被使用，请换一个。",
  "Invalid username or password": "用户名或密码错误，请重试。",
  "Credentials changed; please sign in again": "账户凭据有变更，请重新登录。",
  "Authentication required": "请先登录。",
  "TimeoutError": "请求超时，请先检查已保存的记录。",
  "Failed to fetch": "连接失败，请检查本地服务是否已启动。",
  "Current message exceeds the runtime context budget": "消息超过当前上下文长度，请缩短内容或导入资料。",
  "Agent run exceeded its total time budget": "本次运行超时，请检查已保存的回复后再试。",
  "Model request exceeded its total time budget": "模型响应超时，请重试或切换模型。",
  "Search text files inside the AgentDemo workspace.": "在本地工作区的文本文件中搜索。",
  "Search the public web for current or external information.": "联网检索最新信息或外部资料。",
};
export function displayLabel(value: string) {
  const approved = value.startsWith("Confirmed: ");
  const label = approved ? value.slice(11) : value;
  const text = Object.hasOwn(labels, label) ? labels[label] : label;
  return approved ? "已确认 · " + text : text;
}
