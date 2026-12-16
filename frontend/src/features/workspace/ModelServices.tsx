import { ArrowDownWideNarrow, Box, ChevronDown, Cpu, Database, MessagesSquare, ScanText } from "lucide-react";
import { CopyButton } from "../chat/MessageContent";
import { inClient, ModelSettingsLink, onDevice } from "./LocalAccess";
import { useWorkspace } from "./Workspace";
import type { Catalog } from "./types";

// These are intentionally static, blank examples. Never reconstruct a configuration from a catalog.
const roles = [
  {
    id: "primary",
    title: "主对话",
    icon: MessagesSquare,
    fallback: "可选 · 生成回答与摘要",
    help: "使用支持 Chat Completions 的服务。填写根地址，保留服务要求的 /v1 等路径，程序会追加 /chat/completions。可用 JSON 数组添加同一服务的其他模型，供并排对照或按问题自动选择。",
    template: "LLM_BASE_URL=\nLLM_CHAT_MODEL=\nLLM_API_KEY=\nLLM_EXTRA_MODELS=[]",
  },
  {
    id: "secondary",
    title: "第二对话",
    icon: Box,
    fallback: "可选 · 切换服务或对照回答",
    help: "填写另一个兼容服务的根地址、模型名和独立密钥。只在你选择它时接收问题和上下文。并排对照时所选服务都会收到同一批资料。",
    template: "SECONDARY_LLM_BASE_URL=\nSECONDARY_LLM_CHAT_MODEL=\nSECONDARY_LLM_API_KEY=",
  },
  {
    id: "local",
    title: "本机模型",
    icon: Cpu,
    fallback: "可选 · 接入本机推理服务",
    help: "先在运行后端的电脑上启动兼容服务，按实际端口和路径填写根地址。模型名用 JSON 数组，按服务中已安装的名称填写。仅接受回环地址，始终不附带密钥。",
    template: "LOCAL_LLM_BASE_URL=http://127.0.0.1:8080/v1\nLOCAL_LLM_MODELS=[]",
  },
  {
    id: "embedding",
    title: "向量化",
    icon: Database,
    fallback: "保留本地检索",
    help: "需要支持 /embeddings 的根地址和 1536 维模型。勾选向量索引时会发送资料分段，启用语义检索时会发送问题。切换服务或模型后，可在资料详情中重新建立索引。",
    template: "EMBEDDING_BASE_URL=\nEMBEDDING_MODEL=\nEMBEDDING_API_KEY=",
  },
  {
    id: "rerank",
    title: "重排",
    icon: ArrowDownWideNarrow,
    fallback: "使用本地排序",
    help: "填写 Jina 兼容重排服务的完整 POST 地址，包含请求路径。启用语义检索后，服务会收到问题和候选片段。关闭后继续使用本地排序。",
    template: "RAG_RERANK_MODE=api\nRAG_RERANK_URL=\nRAG_RERANK_MODEL=\nRAG_RERANK_API_KEY=",
  },
] as const;

type Role = (typeof roles)[number]["id"];

function detailsFor(id: Role, catalog: Catalog) {
  if (id === "embedding") return catalog.embedding_host;
  if (id === "rerank") return catalog.rerank_host;
  const models = catalog.models.filter((model) => {
    if (id === "primary") return model.id === "default" || model.id.startsWith("extra-");
    return id === "secondary" ? model.id === "openai" : model.id.startsWith("loop-");
  });
  if (!models.length) return null;
  return models.map((m) => m.name).join("、") + " · " + models[0].host;
}

export function ModelServices() {
  const { identity, catalog } = useWorkspace();
  const native = inClient() || (onDevice() && !!identity);
  return (
    <section className="model-services" aria-labelledby="service-title">
      <div className="service-heading">
        <h3 id="service-title">
          <Box size={18} />
          模型与检索服务
        </h3>
        <ModelSettingsLink />
      </div>
      <div className="service-local">
        <ScanText size={18} />
        <span>
          <strong>本地摘录始终可用</strong>
          {catalog?.local_encoder ? " · 本机语义检索已就绪" : " · 无需配置 API"}
        </span>
      </div>
      <p>
        {native
          ? "在 Windows 窗口里分别设置服务、测试连接。保存后可立即重连或下次启动时生效。"
          : "按需展开下方服务，复制空白模板。在后端的私有 backend/.env 中填入自己的服务信息，再重启后端。"}
        浏览器不会收到密钥。
      </p>
      {!catalog ? (
        <p role="status">正在读取模型配置…</p>
      ) : (
        roles.map(({ id, title, icon: Icon, fallback, help, template }) => {
          const detail = detailsFor(id, catalog);
          const incomplete = catalog.incomplete_services?.includes(id);
          return (
            <details className="service-role" key={id}>
              <summary>
                <Icon size={17} />
                <strong>{title}</strong>
                <span className="service-destination">{detail || fallback}</span>
                <span className={"service-state" + (incomplete ? " invalid" : detail ? " active" : "")}>
                  {incomplete ? "检查配置" : detail ? "已配置" : "未接入"}
                </span>
                <ChevronDown className="service-chevron" size={16} />
              </summary>
              <div className="service-explanation">
                {incomplete && (
                  <p className="service-warning">
                    此项暂未启用。请核对地址、模型及密钥，远程地址需使用 HTTPS。
                  </p>
                )}
                <p>{help}</p>
                <div className="service-template">
                  <div>
                    <span>自行部署 · backend/.env</span>
                    <CopyButton text={template} label={"复制" + title + "空白模板"} />
                  </div>
                  <pre>{template}</pre>
                </div>
              </div>
            </details>
          );
        })
      )}
      <p className="service-note">
        “已配置”表示已读取设置。远程地址需使用 HTTPS。新部署可只接入一项，其余保持空白。
      </p>
    </section>
  );
}
