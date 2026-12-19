import { useMemo, useRef, useState } from "react";
import {
  ArrowUpRight,
  ArrowLeft,
  BrainCircuit,
  FilePlus2,
  Hash,
  ListFilter,
  Network,
  NotebookPen,
  Pencil,
  Search,
  Tags,
} from "lucide-react";
import { useResource, useWorkspace } from "./Workspace";
import { Empty, SearchBox, Status } from "./Shared";
import { bodyLink, type BodyEntry } from "./bodyLink";
import { BodyPanel } from "./BodyPanel";
import { MapCanvas } from "./MapCanvas";
import { connections, type Connection } from "./mapConnections";
import { indexMap, sourceId, type Projection } from "./mapData";
import { Evidence } from "./MapEvidence";
import { MapDraft, useMapDraft } from "./MapDraft";
import "./map.css";

function MapActions({ space }: { space: string }) {
  const { open } = useWorkspace();
  const ids = space ? [space] : [];
  return (
    <>
      <button className="secondary-action" onClick={() => open({ type: "add", mode: "note", ids })}>
        <NotebookPen size={16} />
        写笔记
      </button>
      <button className="primary-action" onClick={() => open({ type: "add", mode: "upload", ids })}>
        <FilePlus2 size={16} />
        导入资料
      </button>
    </>
  );
}

export function KnowledgeMap({ embedded = false, space = "", entry }: {
  embedded?: boolean; space?: string; entry?: BodyEntry;
}) {
  const { revision, spaces, navigate, refresh, catalog, server } = useWorkspace();
  const [view, setView] = useState<"graph" | "cloud">(entry?.view ?? (embedded ? "cloud" : "graph"));
  const [bodyEntry, setBodyEntry] = useState(entry);
  const [q, search] = useState("");
  const [kind, changeKind] = useState("all");
  const [focus, choose] = useState("");
  const [similar, showSimilar] = useState(true);
  const [endpoint, setEndpoint] = useState("");
  const [list, showList] = useState(false);
  const section = useRef<HTMLElement>(null);
  const params = new URLSearchParams({ kind, q: q.trim() });
  if (space) params.set("space_id", space);
  const draft = useMapDraft();
  const trying = !!draft.state;
  const selected = spaces.find((s) => s.id === space);
  const [choice, prefer] = useState<{ space: string; body: boolean }>();
  const documentsOnly = !!selected?.documents && !selected.facts && !selected.episodes;
  const body = !trying && (choice?.space === space ? choice.body : !!bodyEntry || documentsOnly);
  const restricted = body && !!bodyEntry?.source;
  const localHash = restricted ? bodyLink(space, bodyEntry) : "";
  const personal = useResource<Projection>(trying || body ? null : "knowledge-map?" + params, revision, q ? 220 : 0);
  const { data, loading, error } = draft.state ?? personal;
  function clear() {
    choose("");
    setEndpoint("");
    showList(false);
    setView("graph");
  }
  function toggleDraft() {
    clear();
    if (trying) draft.close();
    else draft.example();
    section.current?.scrollIntoView({ block: "start" });
  }
  const index = useMemo(() => data && indexMap(data), [data]);
  const active = index && (index.nodes.has(focus) || index.bySource.has(sourceId(focus))) ? focus : "";
  const routes = useMemo(
    () => (index ? connections(index, active) : new Map<string, Connection>()),
    [index, active],
  );
  const path = active ? routes.get(endpoint) : undefined;
  function connect(key: string) {
    if (key) setView("graph");
    setEndpoint(key);
  }
  const count = data?.counts;
  const empty = !trying && !q && kind === "all" && data?.sources.length === 0;
  if (!body && embedded && data && !data.sources.length && !q && kind === "all" && !error) return null;
  function select(key: string) {
    setEndpoint("");
    if (sourceId(key)) setView("graph");
    choose(active === key ? "" : key);
    if (section.current && section.current.clientWidth < 830) {
      requestAnimationFrame(() => {
        const panel = key && key !== active ? ".map-inspector" : ".map-toolbar";
        section.current?.querySelector(panel)?.scrollIntoView({ block: "nearest" });
      });
    }
  }
  return (
    <section
      ref={section}
      aria-label="知识图谱浏览器"
      className={`map-explorer${embedded ? " map-embedded" : ""}`}
    >
      {!embedded ? (
        <div className="page-heading">
          <div>
            <h2>{trying ? "试画图谱" : "知识图谱"}</h2>
            <p>
              {trying
                ? "试画内容只在本页使用，退出后清空。"
                : body
                  ? "从正文探索人物、地点、事件和它们的联系。"
                  : "从一个人、一个项目或一份资料，找到相关决定与原文。"}
            </p>
          </div>
          <div className="row-actions">
            {trying ? (
              <>
                {!draft.editing && !!data?.sources.length && (
                  <button className="text-link" onClick={draft.expand}>
                    <Pencil size={15} /> 编辑试画内容
                  </button>
                )}
                <button className="secondary-action" onClick={toggleDraft}>
                  <ArrowLeft size={16} /> 返回我的图谱
                </button>
              </>
            ) : (
              <>
                {!empty && (
                  <button className="text-link" onClick={toggleDraft}>
                    <Network size={16} />
                    试画图谱
                  </button>
                )}
                <MapActions space={space} />
              </>
            )}
          </div>
        </div>
      ) : (
        <div className="section-heading">
          <h3>主题与关联</h3>
          <button className="text-link" disabled={restricted && !localHash}
            title={restricted ? localHash ? "链接包含空间和文档编号、版本、实体名与来源筛选。" : "请先解除单篇限制。" : undefined}
            onClick={() => {
              if (localHash) location.hash = localHash;
              else if (!restricted) navigate("map", space);
            }}>
            打开知识图谱
            <ArrowUpRight size={16} />
          </button>
        </div>
      )}
      {trying && draft.editing && <MapDraft draft={draft} clear={clear} />}
      {(!trying || !!data?.sources.length) && (
        <div className={body ? "map-toolbar map-body-bar" : "map-toolbar"}>
          <div className="map-modes" role="group" aria-label="图谱视图">
            <button
              aria-pressed={view === "cloud"}
              onClick={() => {
                setView("cloud");
                setEndpoint("");
                if (sourceId(focus)) choose("");
              }}
            >
              <Tags size={16} />
              主题词云
            </button>
            <button aria-pressed={view === "graph"} onClick={() => setView("graph")}>
              <Network size={16} />
              关系图
            </button>
          </div>
          {trying && !draft.editing && !path && !active && (
            <span className="map-trial-hint">
              {view === "graph" ? draft.hint : "选择主题，查看关联的原话。"}
            </span>
          )}
          {!trying && (
            <>
              <div className="map-modes" role="group" aria-label="图谱内容">
                <button type="button" aria-label="文章正文" aria-pressed={body} onClick={() => prefer({ space, body: true })}>
                  <span className="body-label-full">文章正文</span><span className="body-label-short" aria-hidden="true">正文</span>
                </button>
                <button type="button" aria-label="来源与记忆" aria-pressed={!body} onClick={() => prefer({ space, body: false })}>
                  <span className="body-label-full">来源与记忆</span><span className="body-label-short" aria-hidden="true">记忆</span>
                </button>
              </div>
              {!embedded && (
                <select aria-label="图谱空间" value={space} onChange={(e) => navigate("map", e.target.value)}>
                  <option value="">全部空间</option>
                  {spaces.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              )}
              {!body && (
                <>
                  <select
                    aria-label="图谱来源"
                    value={kind}
                    onChange={(e) => {
                      changeKind(e.target.value);
                      setEndpoint("");
                      choose("");
                    }}
                  >
                    <option value="all">全部类型</option>
                    <option value="memory">长期记忆</option>
                    <option value="document">文档</option>
                    <option value="episode">记忆片段</option>
                  </select>
                  <SearchBox
                    label="搜索图谱与原文"
                    value={q}
                    change={(value) => {
                      search(value);
                      setEndpoint("");
                      choose("");
                    }}
                  />
                </>
              )}
            </>
          )}
        </div>
      )}
      {body ? (
        <BodyPanel key={space} space={space} view={view} entry={bodyEntry} onScope={setBodyEntry} />
      ) : (
        <>
          <Status loading={loading} error={error} />
          {error && !trying && (
            <button className="text-link" onClick={space ? () => navigate("map") : refresh}>
              {space ? "查看全部空间" : "重试"}
            </button>
          )}
          {data &&
            index &&
            count &&
            (data.sources.length ? (
              <>
                <div className="map-meta">
                  <span>
                    {trying
                      ? `试画结果 · ${count.memory} 条，仅本次可见`
                      : `${count.memory} 条记忆 · ${count.episode} 条片段 · ${count.document} 份文档`}
                  </span>
                  {view === "graph" && !path && !!data.similar.length && (
                    <label className="check-option">
                      <input type="checkbox" checked={similar} onChange={(e) => showSimilar(e.target.checked)} />
                      显示相似连线
                    </label>
                  )}
                  <button className="text-link" aria-expanded={list} onClick={() => showList(!list)}>
                    <ListFilter size={15} />
                    {list ? "收起主题" : "所有主题"} · {index.all.length}
                  </button>
                </div>
                {list && (
                  <div className="map-topic-list">
                    {index.all.map((t) => (
                      <button
                        className="filter-chip"
                        key={t.id}
                        aria-pressed={active === t.id}
                        onClick={() => select(t.id)}
                      >
                        <Hash size={13} />
                        {t.label} · {t.connections.size}
                      </button>
                    ))}
                  </div>
                )}
                {!data.memory_enabled && (
                  <p className="muted">长期记忆已暂停，图中只展示手动保存的资料与片段。</p>
                )}
                {data.limited && (
                  <p className="muted">每类展示最近更新的 {data.window} 条。搜索会先查全部原文。</p>
                )}
                <div className="map-board">
                  {view === "cloud" && !index.all.length ? (
                    <div className="work-empty">
                      <p>暂时没有可显示的主题，给资料加标签后再试。</p>
                    </div>
                  ) : (
                    <MapCanvas
                      path={path}
                      index={index}
                      focus={active}
                      choose={select}
                      view={view}
                      similar={similar}
                    />
                  )}
                  <Evidence
                    draft={trying}
                    key={active + "|" + endpoint}
                    path={path}
                    routes={routes}
                    connect={connect}
                    space={space}
                    view={view}
                    index={index}
                    focus={active}
                    choose={select}
                    similar={similar}
                  />
                </div>
                <p className="map-help muted">
                  {path
                    ? "路径仅使用同一条来源或同一项目的两条来源，不含语义推测。"
                    : view === "graph"
                      ? trying
                        ? "可拖动节点，放大后拖动画布。"
                        : "可拖动节点，放大后拖动画布。虚线表示语义近似，不会改变项目归属。"
                      : "选择主题筛选来源，可在关系图继续探索。"}{" "}
                  {trying ? "试画不调用对话模型，也不参与今后的检索。" : "主题来自标题、标签、记忆和正文片段。"}
                </p>
              </>
            ) : trying ? (
              <Empty icon={Network} title="没有识别出可以关联的陈述">
                <p>试着写明项目、负责人或具体日期。问句、假设和疑似敏感内容会被跳过。</p>
              </Empty>
            ) : q || kind !== "all" ? (
              <Empty icon={Search} title="没有符合条件的来源">
                <button
                  className="text-link"
                  onClick={() => {
                    search("");
                    changeKind("all");
                    choose("");
                  }}
                >
                  清除筛选
                </button>
              </Empty>
            ) : (
              <Empty icon={Network} title={selected ? "这个空间还没有可关联的内容" : "从第一条记忆开始"}>
                <p>
                  添加资料，或在{selected ? "这个空间" : "通用对话"}里说一句项目安排。
                  <br />
                  也可以先试画一张图，体验人物、项目与预算之间的关联。
                </p>
                <button className="primary-action" onClick={toggleDraft}>
                  <Network size={16} />
                  试画图谱
                </button>
                <button className="text-link" onClick={() => navigate("memories")}>
                  <BrainCircuit size={16} />
                  {data.memory_enabled ? "整理已有对话" : "管理已暂停的长期记忆"}
                </button>
              </Empty>
            ))}
          {!trying && !embedded && catalog && !catalog.local_encoder && (
            <p className="muted">{server ? "服务器" : "本机"}语义模型不可用，仍可根据来源、标签和项目关系浏览。</p>
          )}
        </>
      )}
    </section>
  );
}
