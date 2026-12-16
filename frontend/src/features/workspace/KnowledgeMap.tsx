import { useMemo, useRef, useState } from "react";
import {
  ArrowUpRight,
  BookOpen,
  BrainCircuit,
  ChevronRight,
  FilePlus2,
  Hash,
  ListFilter,
  MessageSquarePlus,
  Network,
  NotebookPen,
  Search,
  Tags,
  X,
} from "lucide-react";
import { useResource, useWorkspace } from "./Workspace";
import { Empty, SearchBox, Status } from "./Shared";
import { MapCanvas } from "./MapCanvas";
import { connections, type Connection } from "./mapConnections";
import {
  indexMap,
  names,
  related,
  sourceId,
  sourcePoint,
  type Projection,
  type TopicIndex,
  type MapSource,
} from "./mapData";
import { dateLabel, selectionOptions } from "./types";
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

function Evidence({
  index,
  focus,
  choose,
  space,
  similar,
  view,
  routes,
  path,
  connect,
}: {
  routes: Map<string, Connection>;
  path?: Connection;
  connect: (key: string) => void;
  index: TopicIndex;
  focus: string;
  choose: (id: string) => void;
  space: string;
  similar: boolean;
  view: string;
}) {
  const { navigate, open, options, compose, focusHistory } = useWorkspace();
  const [needle, setNeedle] = useState("");
  const [more, show] = useState(10);
  const current = index.nodes.get(focus);
  const source = index.bySource.get(sourceId(focus));
  const matches = path?.evidence ?? related(index, focus, similar);
  const filtered = needle.trim()
    ? matches.filter((s) => (s.title + " " + s.preview).toLowerCase().includes(needle.toLowerCase().trim()))
    : matches;
  const title = current?.label ?? source?.title;
  const anchor = source ?? (matches.length === 1 ? matches[0] : undefined);
  const place = anchor?.links.filter((l) => l.space_id && !l.inferred);
  const contextSpace = [current, path?.via, path?.end].find((t) => t?.kind === "space");
  const selectedSpace = contextSpace
    ? contextSpace.id.slice(2)
    : space || (place?.length === 1 ? place[0].space_id : "");
  const subject =
    source?.kind === "memory"
      ? (source.links.find((t) => t.kind === "project" || (t.kind === "space" && !t.inferred))?.label ?? "") +
        source.title
      : title;
  function ask() {
    if (source && source.kind !== "memory") {
      compose(selectionOptions(options, [source.id]), `请根据《${source.title}》梳理要点并标明来源。`);
      return;
    }
    let draft = subject
      ? source
        ? `${subject}的具体记录是什么？请列出依据。`
        : `关于「${subject}」，有哪些已确认的信息？请列出依据。`
      : "";
    if (path && current) {
      const endpoints = [current, path.end];
      const ownerIndex = endpoints.findIndex((t) => t.kind === "person");
      const other = ownerIndex === 0 ? 1 : 0;
      if (
        path.via &&
        ownerIndex >= 0 &&
        path.evidence.every((s) => s.kind === "memory") &&
        path.evidence[ownerIndex].title === "负责人" &&
        ["amount", "date", "entity"].includes(endpoints[other].kind)
      ) {
        draft = `${endpoints[ownerIndex].label}负责的项目${path.evidence[other].title}是什么？请列出两条依据。`;
      } else if (path.evidence.every((s) => s.kind !== "memory")) {
        compose(
          selectionOptions(
            options,
            path.evidence.map((s) => s.id),
          ),
          `「${current.label}」和「${path.end.label}」有什么联系？请列出原文。`,
        );
        return;
      } else {
        draft = `关于「${path.via?.label ?? current.label}」，${current.label}和${path.end.label}有什么联系？请列出原文。`;
      }
    }
    compose(
      {
        ...options,
        remember: false,
        semantic: false,
        scope: selectedSpace
          ? { mode: "spaces", space_ids: [selectedSpace], edition: "current" }
          : { mode: "universal", space_ids: [], edition: "current" },
      },
      draft,
    );
  }
  function inspect(item: MapSource) {
    if (item.kind === "memory") navigate("memories", item.id);
    else open({ type: "detail", id: item.id, version: item.revision, query: needle || current?.label });
  }
  function reason(row: MapSource) {
    if (path) {
      const i = path.evidence.indexOf(row);
      return `依据 ${i + 1} · ${path.points[i * 2].label} 与 ${path.points[i * 2 + 2].label}`;
    }
    if (current) return current.connections.get(row.id)?.relation;
    if (!source || source.id === row.id) return;
    const link = index.perSource.get(source.id)?.find((t) => t.kind !== "space" && t.connections.has(row.id));
    if (link) return "共同提及 " + link.label;
    const edge = index.data.similar.find(
      (s) => (s.left === source.id && s.right === row.id) || (s.right === source.id && s.left === row.id),
    );
    return edge && similar ? "语义相似 " + Math.round(edge.score * 100) + "%" : undefined;
  }
  return (
    <section className="map-inspector" aria-label="关联依据">
      <header>
        <div aria-live="polite">
          <span>{current ? names[current.kind] : source ? names[source.kind] : "探索"}</span>
          <h3>{title ?? "近期来源"}</h3>
        </div>
        {focus && (
          <button
            className="icon-button"
            title="取消筛选"
            aria-label="取消主题筛选"
            onClick={() => choose("")}
          >
            <X size={17} />
          </button>
        )}
      </header>
      {focus ? (
        <>
          <div className="map-ask">
            <button className="text-link" onClick={ask}>
              <MessageSquarePlus size={15} />
              {path
                ? "根据路径提问"
                : source && source.kind !== "memory"
                  ? "用这份资料提问"
                  : selectedSpace
                    ? "在该空间提问"
                    : "在通用中提问"}
            </button>
            {selectedSpace && current?.kind === "space" && (
              <button className="text-link" onClick={() => navigate("spaces", selectedSpace)}>
                打开空间
                <ArrowUpRight size={14} />
              </button>
            )}
          </div>
          {current && routes.size > 0 && (
            <label className="map-connect">
              查找关联
              <select
                aria-label="选择关联终点"
                value={path?.end.id ?? ""}
                onChange={(e) => connect(e.target.value)}
              >
                <option value="">选择关联终点</option>
                {index.all
                  .filter((t) => routes.has(t.id))
                  .map((t) => (
                    <option key={t.id} value={t.id}>
                      {names[t.kind]} · {t.label}
                    </option>
                  ))}
              </select>
            </label>
          )}
          {path ? (
            <div className="map-route" role="status">
              <strong>
                {path.points
                  .filter((_, i) => i % 2 === 0)
                  .map((p) => p.label)
                  .join(" → ")}
              </strong>
              <p>{path.via ? `两条来源都关联到“${path.via.label}”` : "同一条来源同时提及两者"}</p>
              <button className="text-link" onClick={() => connect("")}>
                退出路径
              </button>
            </div>
          ) : (
            <SearchBox label="在关联来源中搜索" value={needle} change={setNeedle} />
          )}
        </>
      ) : (
        <p className="muted">点击{view === "graph" ? "节点" : "主题"}查看依据，选择来源可定位到原文。</p>
      )}
      <p className="map-count" role="status">
        {focus ? "相关来源" : "全部来源"} · {filtered.length}
      </p>
      <div className="map-source-list">
        {filtered.slice(0, more).map((s) => {
          const why = reason(s);
          const pinned = source?.id === s.id;
          const topics = index.perSource.get(s.id) ?? [];
          return (
            <article key={s.id} data-pinned={pinned}>
              <button
                className="map-evidence"
                onClick={() => inspect(s)}
                aria-label={`打开${names[s.kind]} ${s.title}`}
              >
                <span>
                  {names[s.kind]} · {dateLabel(s.updated_at)}
                  <ChevronRight size={14} />
                </span>
                <strong>{s.kind === "memory" ? s.preview : s.title}</strong>
                {s.preview && s.kind !== "memory" && <small>{s.preview}</small>}
              </button>
              {why && <p className="muted">{why}</p>}
              {pinned && (
                <div className="map-link-list">
                  {topics.map((t) => (
                    <button key={t.id} onClick={() => choose(t.id)}>
                      <small>{t.connections.get(s.id)?.relation}</small> {t.label}
                    </button>
                  ))}
                </div>
              )}
              <div className="row-actions">
                {!pinned && (
                  <button className="text-link" onClick={() => choose(sourcePoint(s.id))}>
                    <Network size={14} />
                    查看关联
                  </button>
                )}
                {s.conversation_id && s.message_id && (
                  <button
                    className="text-link"
                    onClick={() => {
                      focusHistory({
                        id: s.conversation_id!,
                        first: s.message_id,
                        last: s.message_id,
                        query: "",
                      });
                      navigate("history");
                    }}
                  >
                    <BookOpen size={14} />
                    对话原文
                  </button>
                )}
                {s.kind === "memory" && (
                  <button className="text-link" onClick={() => inspect(s)}>
                    查看记忆
                  </button>
                )}
              </div>
            </article>
          );
        })}
        {filtered.length > more && (
          <button className="text-link" onClick={() => show(more + 15)}>
            显示更多来源
          </button>
        )}
        {!filtered.length && <p className="muted">未找到匹配的来源。</p>}
      </div>
    </section>
  );
}

export function KnowledgeMap({ embedded = false, space = "" }: { embedded?: boolean; space?: string }) {
  const { revision, spaces, navigate, refresh, catalog } = useWorkspace();
  const [view, setView] = useState<"graph" | "cloud">(embedded ? "cloud" : "graph");
  const [q, search] = useState("");
  const [kind, changeKind] = useState("all");
  const [focus, choose] = useState("");
  const [similar, showSimilar] = useState(true);
  const [endpoint, setEndpoint] = useState("");
  const [list, showList] = useState(false);
  const section = useRef<HTMLElement>(null);
  const params = new URLSearchParams({ kind, q: q.trim() });
  if (space) params.set("space_id", space);
  const { data, loading, error } = useResource<Projection>("knowledge-map?" + params, revision, q ? 220 : 0);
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
  const selected = spaces.find((s) => s.id === space);
  if (embedded && data && !data.sources.length && !q && kind === "all" && !error) return null;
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
            <h2>知识图谱</h2>
            <p>从一个人、一个项目或一份资料，找到相关决定与原文。</p>
          </div>
          <div className="row-actions">
            <MapActions space={space} />
          </div>
        </div>
      ) : (
        <div className="section-heading">
          <h3>主题与关联</h3>
          <button className="text-link" onClick={() => navigate("map", space)}>
            打开知识图谱
            <ArrowUpRight size={16} />
          </button>
        </div>
      )}
      <div className="map-toolbar">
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
      </div>
      <Status loading={loading} error={error} />
      {error && (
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
                {count.memory} 条记忆 · {count.episode} 条片段 · {count.document} 份文档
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
                  ? "可拖动节点，放大后拖动画布。虚线表示语义近似，不会改变项目归属。"
                  : "选择主题筛选来源，可在关系图继续探索。"}{" "}
              {data.limited ? "每类仅取近期来源。" : ""}主题来自标题、标签、记忆和正文片段。
            </p>
          </>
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
              添加资料，或在{selected ? "这个空间" : "通用对话"}
              告诉我一个项目决定。主题与来源会在这里连接起来。
            </p>
            <button className="text-link" onClick={() => navigate("memories")}>
              <BrainCircuit size={16} />
              {data.memory_enabled ? "整理已有对话" : "管理已暂停的长期记忆"}
            </button>
          </Empty>
        ))}
      {!embedded && catalog && !catalog.local_encoder && (
        <p className="muted">本机语义模型不可用，仍可根据来源、标签和项目关系浏览。</p>
      )}
    </section>
  );
}
