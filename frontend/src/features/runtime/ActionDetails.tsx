import type { ToolTrace } from "./runtimeTrace";

/** Only local labels appear as headings. Server descriptions are untrusted text. */
const titles: Record<string, string> = {
  web_search: "搜索公开网页",
  read_file: "读取本机文件",
  list_dir: "查看本机目录",
  search_files: "搜索本机文件",
  "mcp.fetch.fetch": "读取网页正文",
  "mcp.github.get_file_contents": "读取 GitHub 仓库内容",
  "mcp.github.get_commit": "查看 GitHub 提交",
  "mcp.github.issue_read": "查看 GitHub 议题",
  "mcp.github.pull_request_read": "查看 GitHub 合并请求",
  "mcp.huggingface.hub_repo_details": "查阅 Hugging Face 仓库",
  "mcp.huggingface.model_search": "搜索 Hugging Face 模型",
  "mcp.huggingface.dataset_search": "搜索 Hugging Face 数据集",
  "mcp.huggingface.space_search": "搜索 Hugging Face Spaces",
  "mcp.huggingface.hf_doc_fetch": "读取 Hugging Face 文档",
  "mcp.huggingface.paper_search": "检索 Hugging Face 论文",
};
const permissions: Record<string, string> = {
  network: "网络访问", read: "读取", write: "写入", execute: "执行",
  destructive: "破坏性操作",
};
const names: Record<string, string> = {
  url: "网址", doc_url: "文档地址", path: "路径", query: "查询词", uri: "资源地址",
  recency_days: "近几天", max_results: "结果上限", max_length: "最多字符",
  start_index: "起始位置", owner: "所有者", repo: "仓库", repo_id: "仓库",
  ref: "版本", method: "方法", issue_number: "议题编号", pullNumber: "合并请求",
};

export function actionTitle(tool: ToolTrace) {
  if (Object.hasOwn(titles, tool.tool_name)) return titles[tool.tool_name];
  if (tool.tool_name.startsWith("mcp_ref.")) {
    return tool.provider_tool_id === "resources/read" ? "读取 MCP 资源" : "获取 MCP 提示词";
  }
  return tool.provider === "mcp_server" ? "调用 MCP 工具" : "调用本机插件";
}

export function ActionDestination({ tool }: { tool: ToolTrace }) {
  const review = tool.review;
  const service = tool.tool_name === "web_search" ? review?.service : tool.server_name;
  const permission = review?.permission;
  const transport = tool.provider === "mcp_server" && review?.transport;
  const host = tool.tool_name === "web_search" && review?.host;
  return <>
    {service && <span>服务 <bdi>{service}</bdi></span>}
    {host && <bdi className="action-domain" dir="ltr">{host}</bdi>}
    {transport && <span>{transport === "stdio" ? "本机进程" : transport.toUpperCase()}</span>}
    {permission && Object.hasOwn(permissions, permission) &&
      <span className={"permission-label " + permission}>{permissions[permission]}</span>}
    <code dir="ltr">{tool.tool_name}</code>
    {tool.provider_tool_id && !tool.tool_name.endsWith(tool.provider_tool_id) &&
      <code dir="ltr">{tool.provider_tool_id}</code>}
  </>;
}

// Keep the exact keys and typed JSON values. Isolate control characters so that
// a display override in a tool argument cannot visually reorder its target.
function shown(value: unknown) {
  return (JSON.stringify(value, null, 2) ?? "null").replace(/[\u061c\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]/g,
    ch => "\\u" + ch.charCodeAt(0).toString(16).padStart(4, "0"));
}

export function ApprovalArguments({ args }: {args: Record<string, unknown>}) {
  const entries = Object.entries(args);
  if (!entries.length) return <p className="action-empty">此项没有附加参数</p>;
  if (entries.length > 6 || entries.some(([key, val]) =>
    !/^[a-zA-Z0-9_.-]{1,36}$/.test(key) || (typeof val === "object" && val !== null) ||
    (typeof val === "string" && val.length > 500))) {
    return <pre tabIndex={0} dir="ltr" aria-label="工具参数">{shown(args)}</pre>;
  }
  return <dl className="action-fields" aria-label="工具参数" dir="ltr">
    {entries.map(([key,value]) => <div key={key}>
      <dt>{Object.hasOwn(names,key) && <span>{names[key]}</span>}<code>{key}</code></dt>
      <dd><bdi>{shown(value)}</bdi></dd>
    </div>)}
  </dl>;
}

export function ApprovalTime({ date }: {date?: string}) {
  if (!date || !Number.isFinite(Date.parse(date))) return null;
  const text = new Intl.DateTimeFormat("zh-CN", {
    month:"numeric", day:"numeric", hour:"2-digit", minute:"2-digit", hour12:false,
  }).format(new Date(date));
  return <time className="approval-time" dateTime={date}>有效至 {text}</time>;
}
