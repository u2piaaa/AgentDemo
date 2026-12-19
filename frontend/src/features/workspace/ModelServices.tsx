import { useState } from "react";
import { McpServices } from "../runtime/ToolCatalog";
import {
  ArrowDownWideNarrow, Box, ChevronDown, Cpu, Database, Globe2, Layers3, MessagesSquare, Plug, ScanText,
} from "lucide-react";
import { inClient, ModelSettingsLink, onDevice } from "./LocalAccess";
import { ServiceTemplate, type ServiceRole } from "./ServiceTemplate";
import { useWorkspace } from "./Workspace";
import type { Catalog, Model } from "./types";

const roles = [
  {
    id: "primary", title: "主对话", icon: MessagesSquare, fallback: "生成回答和摘要",
    help: "发送问题、必要历史和你选中的上下文。可选择 Chat Completions、Responses 或 Messages，同一服务的多个模型可并排对照或按问题选择。",
  },
  {
    id: "secondary", title: "第二对话", icon: Box, fallback: "切换服务或对照回答",
    help: "使用独立的地址、协议、模型和密钥。选中后会收到问题和上下文。并排对照时，所选服务都会收到同一批资料。",
  },
  {
    id: "local", title: "本机模型", icon: Cpu, fallback: "接入本机推理服务",
    help: "先在运行后端的电脑上启动推理服务，按实际端口和路径填写地址。仅接受回环地址，不发送密钥。联网搜索和外部向量化可分别关闭。",
  },
  {
    id: "embedding", title: "向量化", icon: Database, fallback: "保留本地检索",
    help: "支持 1 至 1536 维。建立向量索引时发送资料分段，语义检索时发送问题。只有接口支持时才勾选指定维度。更换服务、模型或维度后需重新建立索引。",
  },
  {
    id: "rerank", title: "重排", icon: ArrowDownWideNarrow, fallback: "使用本地排序",
    help: "填写 Jina 或 Cohere 兼容服务的完整 POST 地址。启用语义检索后会发送问题和候选片段。停用时继续使用本地排序。",
  },
  {
    id: "custom", title: "更多对话", icon: Layers3, fallback: "按需添加独立服务",
    help: "在 Windows 设置中点击「＋ 对话服务」。源码部署可在数组中添加多项，每项使用独立标识、根地址或完整地址、模型列表和密钥。",
  },
  {
    id: "search", title: "联网搜索", icon: Globe2, fallback: "关闭时不向搜索引擎发送查询",
    help: "按需接入搜索 API。Tavily 和 Brave 可采用默认地址。自建接口或 SearXNG 需填写完整地址。搜索前确认、模型改写搜索词、用 Fetch MCP 读取原文可分别设置。",
  },
  {
    id: "mcp", title: "MCP 工具", icon: Plug, fallback: "控制网页读取和外部工具",
    help: "工具发现会联系允许的服务。实际执行按工具权限核对参数并记录。Windows 可添加远程 MCP，或仅允许指定服务。自行部署先准备私有 mcp.servers.json，凭据引用环境变量。",
  },
] as const;

const serverHelp: Record<ServiceRole, string> = {
  primary: "生成回答和摘要时，模型会收到问题、必要历史及选中的上下文。",
  secondary: "选中后会收到问题和上下文。并排对照时，所选服务都会收到同一批资料。",
  local: "由服务器上的推理服务生成回答。联网搜索和外部向量化会另行发送数据。",
  embedding: "建立向量索引时会发送资料分段，语义检索时会发送问题。",
  rerank: "启用语义检索后，重排服务会收到问题和候选片段。",
  custom: "选中后，模型会收到问题、必要历史及选中的上下文。",
  search: "每次搜索前都需要确认。搜索引擎会收到查询词，不自动读取网页正文。",
  mcp: "服务器工作区不连接 MCP 服务。可在资料库手动粘贴网页正文。",
};

const protocols: Record<string, string> = {
  "chat-completions": "Chat Completions", responses: "Responses", messages: "Messages",
  searxng: "SearXNG", tavily: "Tavily", brave: "Brave", "http-json": "HTTP JSON", mock: "测试服务",
};

function group(model: Model) {
  if (model.group) return model.group.split(":")[1] ? "custom" : model.group;
  if (model.id === "default" || model.id.startsWith("extra-")) return "primary";
  return model.id === "openai" ? "secondary" : model.id.startsWith("loop-") ? "local" : "extractive";
}

function detailsFor(id: ServiceRole, catalog: Catalog) {
  if (id === "embedding") {
    return catalog.embedding_host ? catalog.embedding_host + " · " + (catalog.embedding_dimensions ?? 1536) + " 维" : "";
  }
  if (id === "rerank") {
    return catalog.rerank_host ? catalog.rerank_host + " · " + (catalog.rerank_protocol ?? "jina") : "";
  }
  if (id === "search") {
    const search = catalog.search;
    return search?.configured ? [protocols[search.provider] || search.provider, search.host].filter(Boolean).join(" · ") : "";
  }
  if (id === "mcp") {
    if (!catalog.mcp_client) return "";
    return catalog.mcp_servers?.filter((s) => s.status !== "disabled").map((s) => s.name).join("、") ?? "";
  }
  const models = catalog.models.filter((model) => group(model) === id);
  if (!models.length) return "";
  if (id === "custom") return [...new Set(models.map((m) => m.group?.split(":")[1] + " · " + m.host))].join("、");
  const protocol = models[0].protocol;
  return [models.map((m) => m.name).join("、"), models[0].host, protocol && protocols[protocol]].filter(Boolean).join(" · ");
}

function LiveSettings({ id, catalog }: { id: ServiceRole; catalog: Catalog }) {
  const { server } = useWorkspace();
  const search = catalog.search;
  if (id === "search" && search?.configured) return (
    <p className="service-current">
      当前每次最多 {search.max_results} 条，超时 {search.timeout} 秒。
      {search.require_confirmation ? "发送前确认。" : "允许自动发送。"}
      {search.rewrite && !search.require_confirmation ? "自动搜索可由模型改写。" : `发送前在${server ? "服务器" : "本机"}整理搜索词。`}
      {search.fetch && search.max_pages !== 0 && catalog.mcp_servers?.some((s) => s.name === "fetch" && s.status !== "disabled")
        ? `可申请读取最多 ${search.max_pages ?? 3} 页原文。` : "仅使用搜索摘要。"}
      {!!search.allowed_count && `只保留 ${search.allowed_count} 个域名及其子域名。`}
      {!!search.blocked_count && `已排除 ${search.blocked_count} 个域名及其子域名。`}
    </p>
  );
  if (id === "mcp") return (
    <div className="service-current">
      {catalog.mcp_client ? "已按工作区设置筛选服务。" : "MCP 客户端已关闭。"}
    </div>
  );
  return null;
}

export function ModelServices() {
  const { identity, catalog: cached, server, loadError } = useWorkspace();
  const catalog = server && loadError ? null : cached;
  const [showMcp, setShowMcp] = useState(false);
  const native = inClient() || (onDevice() && !!identity);
  return (
    <section className="model-services" aria-labelledby="service-title">
      <div className="service-heading">
        <h3 id="service-title"><Box size={18} />模型与外部服务</h3>
        {!server && <ModelSettingsLink />}
      </div>
      {(!server || catalog?.models.some((model) => model.id === "local")) && <div className="service-local">
        <ScanText size={18} />
        {server ? (
          <span><strong>原文摘录</strong> · 在服务器上查找原文，不调用对话模型。
            {catalog?.models.every((model) => model.id === "local") && "当前未配置对话模型。"}
          </span>
        ) : (
          <span><strong>本地摘录始终可用</strong>
            {catalog?.local_encoder ? " · 本机语义检索已就绪" : " · 无需配置 API"}
          </span>
        )}
      </div>}
      <p>
        {server ? "展开查看数据去向。需要增删服务或检查连接时，请联系部署者。" : native
          ? "打开模型设置，可增删服务、获取模型列表和测试连接。保存后可立即重连或下次启动时生效。"
          : "展开服务并选择协议，复制空白模板。在后端私有 backend/.env 填入服务信息后重启后端。"}
        浏览器不会收到密钥。
      </p>
      {!catalog ? <p role="status">{server && loadError ? "无法核对服务器的模型配置，请刷新重试。" : "正在读取服务配置…"}</p> : roles.map(({ id, title, icon: Icon, fallback, help }) => {
        const detail = detailsFor(id, catalog);
        const incomplete = catalog.incomplete_services?.includes(id);
        return (
          <details className="service-role" data-service={id} key={id}
            onToggle={id === "mcp" ? e => setShowMcp(e.currentTarget.open) : undefined}>
            <summary>
              <Icon size={17} />
              <strong>{server && id === "local" ? "服务端推理" : title}</strong>
              <span className="service-destination">{detail || (server ? "" : fallback)}</span>
              <span className={"service-state" + (incomplete ? " invalid" : detail ? " active" : "")}>
                {incomplete ? "检查配置" : detail ? "已配置" : id === "mcp" && !catalog.mcp_client ? "已停用" : "未接入"}
              </span>
              <ChevronDown className="service-chevron" size={16} />
            </summary>
            <div className="service-explanation">
              {incomplete && <p className="service-warning">{server ? "部分服务未启用，请联系部署者检查配置。" : id === "mcp"
                ? "部分服务未启用。检查服务名是否重复，是否允许此连接和传输方式。"
                : "部分配置未启用。请核对协议、地址、模型、维度及密钥。远程地址需使用 HTTPS。"}</p>}
              <LiveSettings id={id} catalog={catalog} />
              <p>{server ? serverHelp[id] : help}</p>
              {id === "mcp" && showMcp && catalog.mcp_client && <McpServices />}
              {!server && <ServiceTemplate id={id} title={title} />}
            </div>
          </details>
        );
      })}
      <p className="service-note">“已配置”表示已读取设置。{server ? "当前页面不测试连接。" : "实际可用性请用测试连接核对。"}外部服务仅按所选用途接收数据。</p>
    </section>
  );
}
