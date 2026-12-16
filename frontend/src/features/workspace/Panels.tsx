import {
  ArrowLeft,
  ArrowUpRight,
  Box,
  CircleHelp,
  Files,
  FolderPlus,
  History as HistoryIcon,
  Menu,
  RefreshCw,
  Settings2,
  ShieldCheck,
  UserRound,
} from "lucide-react";
import { SpaceEditor, Catalog, PresetEditor } from "./Catalog";
import { KnowledgeMap } from "./KnowledgeMap";
import { Memories } from "./Memories";
import { GlobalSearch, History } from "./History";
import { ImportHistory } from "./ImportHistory";
import { AddSource, BookmarkSource, SourceDetail } from "./SourceDialogs";
import { Library, PageHeading, Spaces } from "./Library";
import { Status } from "./Shared";
import { SummaryManager } from "./SummaryManager";
import { Attachment } from "./Attachment";
import { Transfer } from "./Transfer";
import { FolderUpdates } from "./FolderUpdates";
import { GlobalTraits, NewChatDefaults, SavePreference } from "./Preferences";
import { LocalIdentitySettings } from "./LocalIdentity";
import { LocalAccess, ModelSettingsLink, onDevice } from "./LocalAccess";
import { labels, useWorkspace } from "./Workspace";
import { freshOptions } from "./types";

function SettingsPage() {
  const { catalog, refresh, navigate, open, compose } = useWorkspace();
  return (
    <>
      <PageHeading title="工作区设置" subtitle="模型服务、数据去向与本地使用方式">
        <button className="secondary-action" onClick={refresh}>
          <RefreshCw size={16} />
          刷新配置
        </button>
      </PageHeading>
      <div className="settings-stack">
        <LocalIdentitySettings />
        <section>
          <h3>
            <CircleHelp size={18} />
            快速开始
          </h3>
          <div className="guide-actions">
            <button onClick={() => open({ type: "space" })}>
              <FolderPlus size={17} />
              新建项目空间
            </button>
            <button onClick={() => open({ type: "add", mode: "upload" })}>
              <Files size={17} />
              导入项目文档
            </button>
            <button onClick={() => open({ type: "import" })}>
              <HistoryIcon size={17} />
              导入对话历史
            </button>
            <button onClick={() => navigate("personas")}>
              <UserRound size={17} />
              管理个人画像
            </button>
          </div>
        </section>
        <LocalAccess />
        <NewChatDefaults />
        <section>
          <h3>
            <Box size={18} />
            可选模型与检索服务
          </h3>
          <ModelSettingsLink />
          {catalog?.models.map((model) => (
            <div className="model-row" key={model.id}>
              <span>
                {model.name}
                <small>
                  {model.id === "local"
                    ? "直接返回原文"
                    : model.provider === "loopback"
                      ? "本机推理"
                      : model.provider}
                </small>
              </span>
              <span>{model.host}</span>
            </div>
          ))}
          {catalog?.embedding_host && (
            <div className="model-row">
              <span>向量化 · 可选</span>
              <span>{catalog.embedding_host}</span>
            </div>
          )}
          {catalog?.rerank_host && (
            <div className="model-row">
              <span>重排 · 可选</span>
              <span>{catalog.rerank_host}</span>
            </div>
          )}
          <p>
            这里列出已配置的服务，连通性以实际请求为准。{onDevice()
              ? "在客户端的托盘菜单里打开「模型设置」。保存时可以选择立即重新连接，或在下次启动时生效。"
              : "请在服务器的 backend/.env 调整模型并重启后端。"}密钥不传给浏览器。
          </p>
          <p>
            同一个服务配置两个及以上模型后，可在模型菜单开启自动选择，自己指定常用与深度分析模型。以本轮文本按规则选择，不用其他服务判断。模型选择记录可在回答下方查看。
          </p>
          <p>
            {onDevice()
              ? "已有本机推理服务时，在模型设置中选择「接入本机模型」，填写服务根地址和模型名称。"
              : "已有本机推理服务时，可设置 LOCAL_LLM_BASE_URL 和 LOCAL_LLM_MODELS。"}
            选择本机模型时默认关闭工具和外部语义检索。若同时选择远端模型，远端也会收到相同上下文。
          </p>
        </section>
        <section>
          <h3>
            <ShieldCheck size={18} />
            选择资料范围
          </h3>
          <p>
            通用会查找资料库和当前对话附件。「仅本对话」保留当前对话历史和附件，不查资料库。导入的归档默认以此方式续聊。可指定空间或从资料库选
            1 至 8 份资料。模型仍会收到当前会话的历史。切换范围会开始新对话，防止旧消息进入新项目。
          </p>
          <p>
            无记忆只向选择的模型发送当前问题，不读取历史、画像、文档或工具。记录仍保存在本机，可以在对话历史中删除。
          </p>
          <p>
            对话模型会收到问题、相关上下文和启用的画像。并排对照时每个模型都会收到同一批资料。外部工具依据各自权限运行。已保存的回答可能包含资料原文，即使原件后来被删除。
          </p>
          <button
            className="text-link"
            onClick={() => compose({ ...freshOptions(), model_ids: ["local"] }, "")}
          >
            使用本地摘录
            <ArrowUpRight size={15} />
          </button>
        </section>
        <Transfer />
      </div>
    </>
  );
}

export function WorkspacePage({ showMenu, compact }: { showMenu: () => void; compact: boolean }) {
  const { page, spaceId, navigate, loadError, refresh } = useWorkspace();
  return (
    <section className="workspace work-section" inert={compact} aria-label={labels[page]}>
      <header className="topbar work-top">
        <button className="icon-button mobile-menu-button" aria-label="打开导航" onClick={showMenu}>
          <Menu size={20} />
        </button>
        <button className="back-to-chat" onClick={() => navigate("chat")}>
          <ArrowLeft size={16} />
          返回对话
        </button>
        <button
          className="icon-button"
          title="工作区设置"
          aria-label="工作区设置"
          onClick={() => navigate("settings")}
        >
          <Settings2 size={18} />
        </button>
      </header>
      <div className="work-scroll" key={page + spaceId}>
        <div className={`work-page page-${page}`}>
          {loadError && (
            <div className="load-warning">
              <Status error={loadError} />
              <button className="text-link" onClick={refresh}>
                重新加载
              </button>
            </div>
          )}
          {page === "library" && <Library />}
          {page === "history" && <History />}
          {page === "spaces" && <Spaces />}
          {page === "map" && <KnowledgeMap space={spaceId} />}
          {page === "memories" && <Memories focus={spaceId} />}
          {page === "personas" && <Catalog kind="persona" />}
          {page === "workflows" && <Catalog kind="workflow" />}
          {page === "settings" && <SettingsPage />}
        </div>
      </div>
    </section>
  );
}

export function Editor() {
  const { sheet } = useWorkspace();
  return (
    <>
      {sheet?.type === "traits" && <GlobalTraits />}
      {sheet?.type === "summaries" && <SummaryManager key={sheet.id} id={sheet.id} />}
      {sheet?.type === "preference" && <SavePreference sheet={sheet} />}
      {sheet?.type === "space" && <SpaceEditor space={sheet.space} />}
      {sheet?.type === "detail" && <SourceDetail sheet={sheet} />}
      {sheet?.type === "attachment" && <Attachment key={sheet.id} sheet={sheet} />}
      {sheet?.type === "preset" && <PresetEditor sheet={sheet} />}
      {sheet?.type === "add" && <AddSource sheet={sheet} />}
      {sheet?.type === "bookmark" && <BookmarkSource sheet={sheet} />}
      {sheet?.type === "folder" && <FolderUpdates ids={sheet.ids} />}
      {sheet?.type === "import" && <ImportHistory />}
      {sheet?.type === "search" && <GlobalSearch />}
    </>
  );
}
