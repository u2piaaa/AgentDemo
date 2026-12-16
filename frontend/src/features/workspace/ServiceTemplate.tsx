import { useState } from "react";
import { CopyButton } from "../chat/MessageContent";

const chat = [
  ["chat-completions", "Chat Completions"],
  ["responses", "OpenAI Responses"],
  ["messages", "Anthropic Messages"],
];

const protocols = {
  primary: chat,
  secondary: chat,
  local: chat,
  custom: chat,
  embedding: [["embeddings", "Embeddings"]],
  rerank: [["jina", "Jina Rerank"], ["cohere", "Cohere Rerank"]],
  search: [["http-json", "自定义 HTTP JSON"], ["tavily", "Tavily"], ["brave", "Brave Search"],
    ["searxng", "SearXNG"], ["bing", "Bing 兼容接口"]],
  mcp: [["all", "按私有配置文件启用"], ["fetch", "仅允许 fetch"], ["off", "停用所有 MCP"]],
};

export type ServiceRole = keyof typeof protocols;

// Generate only from public choices. This component never receives actual service configuration.
type Options = {
  protocol: string;
  auth: string;
  full: boolean;
  dimensions: number;
  requestDimensions: boolean;
  confirm: boolean;
  fetch: boolean;
  rewrite: boolean;
  pages: number;
  rewriteTimeout: number;
};

export function deploymentTemplate(id: ServiceRole, options: Options) {
  const { protocol, auth, full, dimensions, requestDimensions, confirm, fetch, rewrite } = options;
  const endpoint_mode = full ? "full" : "base";
  const chatOptions = JSON.stringify({ protocol, endpoint_mode, ...(id !== "local" && { auth }) });
  switch (id) {
    case "primary":
    case "secondary": {
      const name = id === "primary" ? "LLM_" : "SECONDARY_LLM_";
      return ["BASE_URL=", "CHAT_MODEL=", "API_KEY=", "EXTRA_MODELS=[]", "OPTIONS=" + chatOptions]
        .map((line) => name + line).join("\n");
    }
    case "local":
      return ["LOCAL_LLM_BASE_URL=" + (full ? "" : "http://127.0.0.1:8080/v1"),
        "LOCAL_LLM_MODELS=[]", "LOCAL_LLM_OPTIONS=" + chatOptions].join("\n");
    case "custom":
      return "CHAT_SERVICES=" + JSON.stringify([{
        id: "api-1", base_url: "", models: [""], api_key: "", options: { protocol, endpoint_mode, auth },
      }]);
    case "embedding":
      return ["EMBEDDING_BASE_URL=", "EMBEDDING_MODEL=", "EMBEDDING_API_KEY=", "EMBEDDING_AUTH=" + auth,
        "EMBEDDING_ENDPOINT_MODE=" + endpoint_mode, "EMBEDDING_DIMENSIONS=" + dimensions,
        "EMBEDDING_SEND_DIMENSIONS=" + requestDimensions].join("\n");
    case "rerank":
      return ["RAG_RERANK_MODE=api", "RAG_RERANK_URL=", "RAG_RERANK_MODEL=", "RAG_RERANK_API_KEY=",
        "RAG_RERANK_PROTOCOL=" + protocol, "RAG_RERANK_AUTH=" + auth].join("\n");
    case "search":
      return ["WEB_SEARCH_PROVIDER=" + protocol, "WEB_SEARCH_BASE_URL=", "WEB_SEARCH_API_KEY=",
        "WEB_SEARCH_AUTH=" + auth, "WEB_SEARCH_MAX_RESULTS=5", "WEB_SEARCH_TIMEOUT_SECONDS=10",
        "WEB_SEARCH_REQUIRE_CONFIRMATION=" + confirm, "WEB_SEARCH_REWRITE_QUERY=" + rewrite,
        "WEB_SEARCH_FETCH_RESULTS=" + fetch, "WEB_SEARCH_FETCH_MAX_PAGES=" + options.pages,
        "WEB_SEARCH_REWRITE_TIMEOUT_SECONDS=" + options.rewriteTimeout,
        "WEB_SEARCH_ALLOW_DOMAINS=", "WEB_SEARCH_BLOCK_DOMAINS="].join("\n");
    case "mcp":
      if (protocol === "off") return "MCP_CLIENT_ENABLED=false";
      return ["MCP_CLIENT_ENABLED=true", "MCP_CONFIG_PATH=../mcp.servers.json",
        ...(protocol === "fetch" ? ['MCP_SERVER_NAMES=["fetch"]'] : [])].join("\n");
  }
}

export function ServiceTemplate({ id, title }: { id: ServiceRole; title: string }) {
  const choices = protocols[id];
  const [options, set] = useState<Options>({
    protocol: choices[0][0], auth: "auto", full: false, dimensions: 1536, requestDimensions: false,
    confirm: true, fetch: true, rewrite: true, pages: 3, rewriteTimeout: 4,
  });
  const change = (patch: Partial<Options>) => set((o) => ({ ...o, ...patch }));
  const body = deploymentTemplate(id, options);
  const address = ["primary", "secondary", "local", "custom", "embedding"].includes(id);
  const path = options.protocol === "chat-completions" ? "chat/completions" : options.protocol;
  return (
    <div className="service-template">
      <div>
        <strong>部署模板 · backend/.env</strong>
        <CopyButton text={body} label={"复制" + title + "空白模板"} />
      </div>
      <fieldset className="template-options">
        <legend>仅生成空白模板，不改变当前设置</legend>
        {choices.length > 1 && (
          <label>{id === "mcp" ? "连接范围" : "协议"}
            <select value={options.protocol} onChange={(e) => change({ protocol: e.target.value })}>
              {choices.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
          </label>
        )}
        {id !== "local" && id !== "mcp" && (
          <label>鉴权
            <select value={options.auth} onChange={(e) => change({ auth: e.target.value })}>
              <option value="auto">按协议自动</option>
              <option value="bearer">Bearer</option>
              <option value="x-api-key">x-api-key</option>
              <option value="api-key">api-key</option>
            </select>
          </label>
        )}
        {address && (
          <label>地址
            <select value={options.full ? "full" : "base"} onChange={(e) => change({ full: e.target.value === "full" })}>
              <option value="base">根地址，追加 /{path}</option>
              <option value="full">使用完整地址</option>
            </select>
          </label>
        )}
        {id === "embedding" && (
          <>
            <label>维度
              <select value={options.dimensions} onChange={(e) => change({ dimensions: Number(e.target.value) })}>
                {[256, 384, 512, 768, 1024, 1536].map((n) => <option key={n}>{n}</option>)}
              </select>
            </label>
            <label><input type="checkbox" checked={options.requestDimensions}
              onChange={(e) => change({ requestDimensions: e.target.checked })} />请求时指定维度</label>
          </>
        )}
        {id === "search" && (
          <>
            <label><input type="checkbox" checked={options.confirm}
              onChange={(e) => change({ confirm: e.target.checked })} />搜索前确认</label>
            <label><input type="checkbox" checked={options.rewrite}
              onChange={(e) => change({ rewrite: e.target.checked })} />自动搜索时允许模型改写</label>
            <label><input type="checkbox" checked={options.fetch}
              onChange={(e) => change({ fetch: e.target.checked })} />申请读取结果原文</label>
            {options.fetch && <label>原文页数上限
              <select value={options.pages} onChange={(e) => change({ pages: Number(e.target.value) })}>
                {[1, 2, 3, 4, 5].map(n => <option key={n} value={n}>{n} 页</option>)}
              </select>
            </label>}
            {options.rewrite && !options.confirm && <label>改写超时
              <select value={options.rewriteTimeout} onChange={(e) => change({rewriteTimeout:Number(e.target.value)})}>
                {[1, 2, 4, 8, 12, 20].map(n => <option key={n} value={n}>{n} 秒</option>)}
              </select>
            </label>}
          </>
        )}
      </fieldset>
      <pre>{body}</pre>
    </div>
  );
}
