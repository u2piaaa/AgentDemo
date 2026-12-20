import { useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import {
  ArrowLeft, ArrowRight, BookOpen, Box, CalendarDays, ChevronLeft, ChevronRight, Crosshair,
  FileSearch, Flag, Focus, Globe2, Landmark, ListFilter, MessageSquarePlus, MapPin, Minus, Plus, Search, UserRound, Users,
  Waypoints, type LucideIcon,
} from "lucide-react";
import {
  articleReadings, bodyCloud, bodyGraph, filterProjection, houseClues, officeNote, rankNames, relation, relationChoices,
  type BodyEdge, type BodyEvidence, type BodyNode, type BodyProjection, type CloudFragment,
} from "./bodyLayout";
import { findMatches } from "./passages";
import { validSource } from "./bodyLink";
import "./map.css";
import "./bodyAtlas.css";

export type { BodyEdge, BodyEvidence, BodyNode, BodyProjection } from "./bodyLayout";

type Browse = { kind: string; change: (kind: string) => void };
type Filters = {
  text: string;
  change: (value: string) => void;
  pending: boolean;
  failed: boolean;
  limited: boolean;
  explicit: boolean;
  setExplicit: (checked: boolean) => void;
};
type Props = {
  data: BodyProjection;
  fragments?: { query: string; sources: CloudFragment[] };
  view: "graph" | "cloud";
  focus: string;
  browse?: Browse;
  filters?: Filters;
  onAsk?: (sources: BodyEvidence[], labels: string[]) => void;
  onLimit?: (source: BodyEvidence, focus: string) => void;
  onFocus: (id: string) => void;
  onFollow?: (id: string, via?: BodyEdge) => void;
  onOpen: (evidence: BodyEvidence) => void;
};

const kinds: Record<BodyNode["kind"], [string, string, LucideIcon]> = {
  person: ["人物", "rose", UserRound],
  house: ["家族", "iris", Flag],
  place: ["地点", "blue", MapPin],
  region: ["地区", "green", Globe2],
  event: ["事件", "coral", CalendarDays],
  culture: ["文化", "amber", Landmark],
  object: ["器物", "teal", Box],
  group: ["组织", "iris", Users],
  topic: ["主题", "slate", Waypoints],
};

const allKinds = Object.keys(kinds) as BodyNode["kind"][];
export const bodyKindLabel = (kind: BodyNode["kind"]) => kinds[kind][0];

export function BodyKindSelect({ kind, change, focus, options = allKinds }: Browse & {
  focus?: string;
  options?: BodyNode["kind"][];
}) {
  return (
    <select aria-label="实体类别" value={kind} onChange={e => change(e.target.value)}>
      <option value="">{focus ? "全部邻居" : "全部类别"}</option>
      {options.map(k => <option key={k} value={k}>{kinds[k][0]}</option>)}
    </select>
  );
}

function neighborHint(search: Filters, count: number, hiddenBy?: string) {
  if (search.failed) return "查找未完成，请重试或修改名称。";
  if (search.pending) return "正在查找直接邻居…";
  if (hiddenBy) return hiddenBy;
  if (!search.text.trim() && !count && search.explicit) return "本图暂无明确关系，可更换类别或输入名称查找。";
  if (!search.text.trim()) return "输入名称，在当前来源和类别的全部直接邻居中查找。";
  if (!count) return "当前范围内未找到匹配的直接邻居。";
  if (search.limited) return "仅展示部分匹配，请输入更完整的名称。";
  return "匹配的直接邻居 · " + count;
}

function Catalogue({ nodes, onFocus, neighbors, center, hiddenBy }: {
  nodes: BodyNode[];
  onFocus: Props["onFocus"];
  neighbors?: Filters;
  center?: string;
  hiddenBy?: string;
}) {
  const [query, setQuery] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const heading = useId();
  const status = useId();
  const needle = query.trim().normalize("NFKC").toLowerCase();
  // For a focused search the server ranks direct neighbours before truncation.
  // Don't apply a second, subtly different case and whitespace comparison here.
  const matches = neighbors ? nodes : nodes.filter(n => n.label.normalize("NFKC").toLowerCase().includes(needle));
  const field = neighbors ? "查找直接邻居" : "在本图中查找实体";
  return (
    <div className="atlas-directory">
      {neighbors && <h3 id={heading}>{center}的直接邻居</h3>}
      <div className="atlas-directory-search">
        <label className="work-search">
          <Search size={16} aria-hidden="true" />
          <input ref={input} type="search" aria-label={field} placeholder={field} maxLength={neighbors ? 108 : undefined}
            autoComplete="off" spellCheck={false}
            aria-describedby={neighbors ? heading + " " + status : undefined} value={neighbors?.text ?? query}
            onChange={e => (neighbors?.change ?? setQuery)(e.target.value)} />
        </label>
        {neighbors?.text && (
          <button type="button" className="text-link" onClick={() => {
            neighbors.change("");
            input.current?.focus();
          }}>清除邻居搜索</button>
        )}
      </div>
      {neighbors && <p id={status} className="muted" role="status">
        {neighborHint(neighbors, matches.length, hiddenBy)}
      </p>}
      {!neighbors?.pending && <div className="map-topic-list">
        {matches.map(n => (
          <button type="button" key={n.id} className="filter-chip" data-hue={kinds[n.kind][1]}
            aria-label={"选择实体 " + n.label} onClick={() => onFocus(n.id)}>
            <small>{kinds[n.kind][0]}</small> {n.label}
          </button>
        ))}
        {!neighbors && !matches.length && <p className="muted" role="status">本图中没有匹配的实体。</p>}
      </div>}
    </div>
  );
}

function move(event: KeyboardEvent<HTMLDivElement>) {
  const target = event.target as HTMLElement;
  if (!target.hasAttribute("data-entity") || event.altKey || event.metaKey || event.ctrlKey) return;
  const items = [...event.currentTarget.querySelectorAll<HTMLButtonElement>("[data-entity]")];
  const i = items.indexOf(target as HTMLButtonElement);
  const keys: Record<string, number> = {
    Home: 0, End: items.length - 1, ArrowLeft: i - 1, ArrowUp: i - 1, ArrowRight: i + 1, ArrowDown: i + 1,
  };
  if (!(event.key in keys)) return;
  event.preventDefault();
  items[(keys[event.key] + items.length) % items.length]?.focus();
}

type CanvasProps = Omit<Props, "onOpen"> & {
  edge?: BodyEdge;
  select: (edge?: BodyEdge) => void;
  clear: () => void;
};

function Canvas({ data, focus, view, edge, select, onFocus, clear }: CanvasProps) {
  const frame = useRef<HTMLDivElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const [size, resize] = useState({ width: 640, height: 420 });
  const [page, setPage] = useState(0);
  const [zoom, setZoom] = useState(1);
  const [hover, setHover] = useState("");
  const marker = useId().replaceAll(":", "");
  const { width, height } = size;
  const graph = view === "graph";
  useLayoutEffect(() => {
    const element = frame.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([{ contentRect }]) => {
      const w = Math.floor(contentRect.width), h = Math.floor(contentRect.height);
      if (w && h) resize({ width: w, height: h });
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  useLayoutEffect(() => {
    const el = scroll.current;
    if (el) {
      el.scrollLeft = (el.scrollWidth - el.clientWidth) / 2;
      el.scrollTop = (el.scrollHeight - el.clientHeight) / 2;
    }
  }, [width, height, zoom, page, edge, focus]);
  const model = useMemo(() => graph ? bodyGraph(data, focus, edge, width, height, page) : null,
    [data, focus, graph, edge, width, height, page]);
  const words = useMemo(() => graph ? [] : bodyCloud(data.nodes, focus, width, height),
    [data.nodes, focus, graph, width, height]);
  const linked = new Set([hover]);
  for (const { edge: e } of model?.links ?? []) {
    if (e.left === hover || e.right === hover) linked.add(e.left).add(e.right);
  }
  function actions(node: BodyNode) {
    const text = kinds[node.kind][0] + " " + node.label + "，" + node.mentions + " 次提及，" + node.documents + " 份资料";
    return {
      "aria-label": text, "aria-pressed": focus === node.id, "data-entity": node.id,
      "data-hue": kinds[node.kind][1], "data-exact": node.exact || undefined, title: text,
      onClick: () => onFocus(node.id),
      onMouseEnter: () => setHover(node.id), onMouseLeave: () => setHover(""),
      onFocus: () => setHover(node.id), onBlur: () => setHover(""),
    };
  }
  function turn(next: number) {
    select();
    setPage(next);
    setZoom(1);
  }

  return (
    <div className="map-canvas">
      <div ref={frame} role="region" className="map-frame atlas-frame"
        aria-label={graph ? "正文实体关系图" : "正文词云"} onKeyDown={move}>
        {!data.nodes.length ? (
          <div className="work-empty">
            <p>此筛选下没有可显示的实体。</p>
            <button type="button" className="text-link" onClick={clear}>清除图内筛选</button>
          </div>
        ) : (
          <div ref={scroll} className="atlas-scroll">
            <div className="map-world" style={{ width, height, transform: "scale(" + zoom + ")" }}>
              {model && (
                <svg width={width} height={height} className="atlas-lines" aria-hidden="true">
                  <defs>
                    <marker id={marker} markerWidth="8" markerHeight="8" viewBox="0 0 10 10"
                      refX="9" refY="5" orient="auto" markerUnits="userSpaceOnUse">
                      <path d="M0 0 10 5 0 10Z" />
                    </marker>
                  </defs>
                  {model.links.map(({ edge: e, x1, x2, y1, y2, from, to }, i) => {
                    const lit = e === edge || hover === e.left || hover === e.right;
                    return (
                      <g key={i} data-state={lit ? "lit" : hover || edge ? "muted" : undefined}
                        onClick={() => select(e)}>
                        <title>{from.node.label} · {relation(e)} · {to.node.label}</title>
                        <line x1={x1} y1={y1} x2={x2} y2={y2} data-inferred={e.inferred}
                          markerEnd={!e.inferred ? "url(#" + marker + ")" : undefined} />
                        <line x1={x1} y1={y1} x2={x2} y2={y2} className="atlas-hit" />
                      </g>
                    );
                  })}
                </svg>
              )}
              {model?.links.map(({ edge: e, from, to, badge }, i) => badge && (
                <button type="button" key={i} className="atlas-badge"
                  aria-label={from.node.label + " · " + relation(e) + " · " + to.node.label}
                  aria-pressed={edge === e} data-inferred={e.inferred}
                  style={{ left: badge.x, top: badge.y, width: badge.w, height: badge.h }}
                  onClick={() => select(e)}>
                  {relation(e)}
                </button>
              ))}
              {model?.dots.map(({ node, radius, x, y, w, h }) => {
                const Icon = kinds[node.kind][2];
                return (
                  <button type="button" key={node.id} className="map-dot atlas-node"
                    data-dim={!!hover && !linked.has(node.id)}
                    data-endpoint={edge?.left === node.id || edge?.right === node.id}
                    style={{ left: x, top: y, width: w, height: h }} {...actions(node)}>
                    <span style={{ width: radius * 2, height: radius * 2 }}>
                      <Icon size={Math.max(15, radius)} aria-hidden="true" />
                    </span>
                    <strong>{node.label}</strong>
                  </button>
                );
              })}
              {words.map(({ node, label, font, x, y, w, h, caption }, i) => (
                <button type="button" key={node.id} className="map-word atlas-word"
                  aria-describedby={caption ? marker + "-hint-" + i : undefined}
                  style={{ left: x, top: y, width: w, height: h, fontSize: font }} {...actions(node)}>
                  <span>{label}</span>
                  {caption && <small className="atlas-house-hint" id={marker + "-hint-" + i}
                    data-predicate={caption.label}>{caption.label} · {caption.text}</small>}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
      <div className="map-footer">
        <div className="map-legend">
          {model ? (
            <>
              {model.links.some(l => !l.edge.inferred) && <span><i />明确陈述</span>}
              {model.links.some(l => l.edge.inferred) && <span><i className="inferred" />同段出现</span>}
            </>
          ) : <span>字号突出高频词和当前选择</span>}
          <span>实体 {model?.dots.length ?? words.length} / {data.nodes.length}</span>
        </div>
        {model && model.pages > 1 && (
          <div className="map-pages">
            <button type="button" aria-label="上一组邻居" disabled={!model.page} onClick={() => turn(model.page - 1)}>
              <ChevronLeft size={16} />
            </button>
            <span aria-live="polite">{model.page + 1} / {model.pages}</span>
            <button type="button" aria-label="下一组邻居" disabled={model.page + 1 === model.pages}
              onClick={() => turn(model.page + 1)}>
              <ChevronRight size={16} />
            </button>
          </div>
        )}
        {!!data.nodes.length && (
          <div className="map-zoom">
            <button type="button" aria-label="缩小" disabled={zoom <= 1} onClick={() => setZoom(zoom - 0.25)}>
              <Minus size={16} />
            </button>
            <output aria-label="缩放比例">{zoom * 100}%</output>
            <button type="button" aria-label="放大" disabled={zoom >= 2} onClick={() => setZoom(zoom + 0.25)}>
              <Plus size={16} />
            </button>
            <button type="button" aria-label="复位视图" title="复位视图" onClick={() => setZoom(1)}>
              <Focus size={16} />
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

function markedExcerpt(text: string, labels: string[]) {
  const hits = labels.flatMap(label => findMatches(text, label, 16))
    .sort((a, b) => a.start - b.start || b.end - a.end);
  const parts = [];
  let offset = 0;
  for (const { start, end } of hits) {
    if (start < offset) continue;
    parts.push(text.slice(offset, start), <mark key={start}>{text.slice(start, end)}</mark>);
    offset = end;
  }
  return [...parts, text.slice(offset)];
}

function Sources({ evidence, labels, onOpen, onAsk, onLimit, openLabel = "打开原文" }: {
  evidence: BodyEvidence[];
  labels: string[];
  openLabel?: string;
  onOpen: Props["onOpen"];
  onAsk?: Props["onAsk"];
  onLimit?: (source: BodyEvidence) => void;
}) {
  const base = useId();
  function source(e: BodyEvidence, i: number) {
    const id = base + "-" + i;
    const canLimit = onLimit && validSource(e);
    return (
      <article className="atlas-source" key={i}>
        <button id={id} type="button" onClick={() => onOpen(e)} aria-label={openLabel + " " + e.title + " 第" + e.version + "版"}>
          <BookOpen size={15} aria-hidden="true" />
          <strong>{e.title}</strong>
          <span>第{e.version}版</span>
        </button>
        {(!!e.tags.length || canLimit) && <div>
          {e.tags.map((tag, j) => <span key={j}>{tag}</span>)}
          {canLimit && (
            <button className="atlas-limit" type="button" aria-describedby={id} onClick={() => onLimit(e)}>
              <FileSearch size={14} aria-hidden="true" />只看此文
            </button>
          )}
        </div>}
        <blockquote>{markedExcerpt(e.excerpt, labels)}</blockquote>
      </article>
    );
  }
  return (
    <>
      {evidence.length ? source(evidence[0], 0) : <p className="muted">暂无可展示的原文片段。</p>}
      {evidence.length > 1 && (
        <details className="atlas-more">
          <summary>另有 {evidence.length - 1} 段原文</summary>
          {evidence.slice(1).map(source)}
        </details>
      )}
      {onAsk && evidence.length > 0 && (
        <button type="button" className="text-link" onClick={() => onAsk(evidence, labels)}
          title="用这些资料的当前版本准备提问，默认使用本地摘录。">
          <MessageSquarePlus size={15} /> 用这 {evidence.length} 份资料提问
        </button>
      )}
    </>
  );
}

function EntityLink({ node, onFocus, frequency }: {
  node: BodyNode;
  onFocus: Props["onFocus"];
  frequency?: boolean;
}) {
  const [kind, hue, Icon] = kinds[node.kind];
  return (
    <button type="button" data-hue={hue} className="atlas-entity-link"
      aria-label={"聚焦 " + node.label} onClick={() => onFocus(node.id)}>
      <Icon size={16} aria-hidden="true" />
      <strong>{node.label}</strong>
      <small>{node.exact ? "完整匹配" : frequency ? node.mentions + " 次" : kind}</small>
      <Crosshair size={15} aria-hidden="true" />
    </button>
  );
}

function HouseClues({ node, onOpen }: { node: BodyNode; onOpen: Props["onOpen"] }) {
  const base = useId();
  const clues = houseClues(node);
  if (!clues.length) return null;
  return (
    <section className="atlas-house-facts" aria-label="家族线索">
      <h4>家族线索</h4>
      {clues.map(({ predicate, readings, alternatives }, i) => (
        <div key={predicate} data-predicate={predicate}>
          <strong>{predicate}</strong>
          <div>
            {alternatives && <p className="muted">当前范围内有多种记述，最多展示两种。</p>}
            {readings.map(({ value, evidence: e }, j) => {
              const id = base + "-" + i + "-" + j;
              return (
                <button type="button" key={e.item_id + "/" + e.version + "/" + e.start + "/" + j}
                  aria-label={"查看" + predicate + "原文 " + e.title + " 第" + e.version + "版"}
                  aria-describedby={id} onClick={() => onOpen(e)}>
                  <span id={id}>{value}</span>
                  <small><BookOpen size={13} aria-hidden="true" />{e.title} · 第{e.version}版</small>
                </button>
              );
            })}
          </div>
        </div>
      ))}
    </section>
  );
}

function ArticlePassages({ node, onOpen }: { node: BodyNode; onOpen: Props["onOpen"] }) {
  const id = useId();
  const topics = useMemo(() => articleReadings(node), [node]);
  const [topic, setTopic] = useState("");
  useLayoutEffect(() => setTopic(""), [node.article_passages]);
  if (!topics.length) return null;
  const current = topics.find(t => t.topic === topic);
  return (
    <div className="atlas-articles">
      <button type="button" className="atlas-articles-toggle" aria-label="查同名条目"
        aria-describedby={id + "-topics"} aria-expanded={!!current} aria-controls={id}
        onClick={() => setTopic(current ? "" : topics[0].topic)}>
        查同名条目
        <ChevronRight size={16} aria-hidden="true" />
        <small id={id + "-topics"}>{topics.map(t => t.topic).join(" · ")}</small>
      </button>
      <div id={id} hidden={!current}>
        {current && <>
          <p className="muted">这些同名条目中的段落可能涉及传闻、其他对象或过往设定，未据此连线。</p>
          <label>主题
            <select aria-label="同名条目主题" value={topic} onChange={e => setTopic(e.target.value)}>
              {topics.map(t => <option key={t.topic} value={t.topic}>{t.topic} · {t.sources.length} 段</option>)}
            </select>
          </label>
          {current.sources.map(e => (
            <Sources key={[topic, e.item_id, e.version, e.start].join("/")} evidence={[e]}
              labels={[node.label, topic]} onOpen={onOpen} openLabel="查看同名条目原文" />
          ))}
        </>}
      </div>
    </div>
  );
}

function OtherFragments({ fragments, onOpen }: {
  fragments: NonNullable<Props["fragments"]>;
  onOpen: Props["onOpen"];
}) {
  const details = useRef<HTMLDetailsElement>(null);
  const [limit, setLimit] = useState(8);
  useLayoutEffect(() => {
    if (details.current) details.current.open = false;
    setLimit(8);
  }, [fragments]);
  const { query, sources } = fragments;
  return (
    <details ref={details} className="atlas-more atlas-context">
      <summary>{query ? "其他含此词的片段" : "待核对的名称片段"} · {sources.length}</summary>
      <p className="muted">这些片段可能包含罕见名称，请以原文为准。</p>
      {sources.slice(0, limit).map(({ evidence: e, labels }) => (
        <Sources key={[e.item_id, e.version, e.start, e.end].join("/")} evidence={[e]} labels={labels} onOpen={onOpen} />
      ))}
      {sources.length > limit && (
        <button type="button" className="text-link" onClick={() => setLimit(limit + 8)}>继续查看片段</button>
      )}
    </details>
  );
}

function Inspector({ data, focus, view, fragments, hiddenClues, edge, onOpen, onAsk, onLimit, select, onFocus }: Props & {
  hiddenClues: boolean;
  edge?: BodyEdge;
  select: (next?: BodyEdge) => void;
}) {
  const [limit, setLimit] = useState(12);
  const nodes = new Map(data.nodes.map(n => [n.id, n]));
  const subject = nodes.get(focus);
  const showEdges = !!data.edges.length && (!!subject || view === "graph");
  const equivalents = subject ? data.edges.filter(e => !e.inferred && e.predicate === "文中对译") : [];
  const list = showEdges ? data.edges : subject ? [] : view === "cloud"
    ? [...data.nodes].sort(rankNames) : data.nodes;
  const label = edge ? (edge.inferred ? "共同提及" : "明确陈述")
    : subject ? kinds[subject.kind][0] : "本图概览";
  const title = edge ? relation(edge) : subject?.label ??
    (showEdges ? "实体关系" : view === "cloud" ? "正文提及" : "独立实体");
  const origin = edge && nodes.get(edge.left)?.kind;
  const residents = edge && title === "居民参与" && (origin === "place" || origin === "region") &&
    nodes.get(edge.right)?.kind === "event";
  const note = residents ? "居民参与了这件事。具体参与者和发生地点需另查原文。" : edge && officeNote(title);
  return (
    <>
      <div aria-live="polite" className="atlas-caption">
        <span>{label}</span>
        <h3>{title}</h3>
        {edge ? (
          <p>{edge.documents} 份资料{edge.inferred ? " · 仅在同一段落提及，不能据此确定具体关系。"
            : edge.predicate === "文中对译" ? " · 名称在文中并列标注，两个名称各自保留来源。" : ""}</p>
        ) : subject ? (
          <p>{subject.mentions} 次提及 · {subject.documents} 份资料</p>
        ) : (
          <p>{showEdges ? "选中一条关系核对原文，或点击节点查看出处。" : "选择实体查看原文和出处。"}</p>
        )}
        {note && <p className="atlas-office-note">{note}</p>}
      </div>
      {!edge && equivalents.length > 0 && (
        <div className="atlas-translations">
          {equivalents.slice(0, 3).map(pair => {
            const name = nodes.get(pair.left === focus ? pair.right : pair.left)?.label;
            return <button key={pair.left + "/" + pair.right} className="text-link" type="button"
              onClick={() => select(pair)}>核对译名 · {name}</button>;
          })}
        </div>
      )}
      {edge ? (
        <>
          <button type="button" className="text-link" onClick={() => select()}>
            <ArrowLeft size={15} /> 返回关系列表
          </button>
          <div className="atlas-pair">
            <EntityLink node={nodes.get(edge.left)!} onFocus={onFocus} />
            <div>{edge.inferred ? "···" : <ArrowRight size={15} aria-hidden="true" />} {relation(edge)}</div>
            <EntityLink node={nodes.get(edge.right)!} onFocus={onFocus} />
          </div>
          <Sources evidence={edge.evidence} labels={[nodes.get(edge.left)!.label, nodes.get(edge.right)!.label]}
            onOpen={onOpen} onAsk={onAsk} onLimit={onLimit && (e => onLimit(e, focus || edge.left))} />
        </>
      ) : (
        <>
          {subject?.kind === "house" && <HouseClues node={subject} onOpen={onOpen} />}
          {!!subject?.article_passages?.length && <ArticlePassages node={subject} onOpen={onOpen} />}
          {subject && <Sources evidence={subject.evidence} labels={[subject.label]} onOpen={onOpen} onAsk={onAsk}
            onLimit={onLimit && (e => onLimit(e, subject.id))} />}
          {!focus && view === "cloud" && fragments && <OtherFragments fragments={fragments} onOpen={onOpen} />}
          {!!list.length && (
            <div className="atlas-links">
              <h4>{showEdges ? "关系" : "实体"} · {list.length}</h4>
              {list.slice(0, limit).map((row, i) => {
                if ("id" in row) return (
                  <EntityLink key={row.id} node={row} onFocus={onFocus} frequency={view === "cloud"} />
                );
                const from = nodes.get(row.left)!;
                const to = nodes.get(row.right)!;
                return (
                  <button type="button" className="atlas-relation" key={i}
                    aria-label={["查看关系依据", from.label, relation(row), to.label].join(" ")}
                    onClick={() => select(row)} data-inferred={row.inferred}>
                    <span>{from.label}</span>
                    <b>{relation(row)}{row.inferred ? " ···" : <ArrowRight size={14} aria-hidden="true" />}</b>
                    <span>{to.label}</span>
                    <ChevronRight size={14} aria-hidden="true" />
                  </button>
                );
              })}
              {list.length > limit && (
                <button type="button" className="text-link" onClick={() => setLimit(limit + 24)}>
                  继续查看{showEdges ? "关系" : "实体"}
                </button>
              )}
            </div>
          )}
          {subject && !showEdges && !hiddenClues && <p className="muted">当前范围内未找到相连的实体。</p>}
        </>
      )}
    </>
  );
}

export function BodyAtlas(props: Props) {
  const { data, view, focus, onFocus, browse, filters } = props;
  const graph = view === "graph";
  const [directory, setDirectory] = useState(false);
  const neighbors = focus ? filters : undefined;
  const expanded = directory || !!neighbors?.text;
  const pending = filters?.pending;
  const [kind, setKind] = useState("");
  const [predicate, setPredicate] = useState<{ name: string; grouped: boolean }>();
  const relationNote = useId();
  const clueNote = useId();
  const explicitBox = useRef<HTMLInputElement>(null);
  const [localExplicit, setLocalExplicit] = useState(false);
  const { explicit, setExplicit } = filters ?? { explicit: localExplicit, setExplicit: setLocalExplicit };
  const [picked, setPicked] = useState<BodyEdge>();
  const board = useRef<HTMLDivElement>(null);
  const inspector = useRef<HTMLElement>(null);
  const categories = browse ? allKinds : [...new Set(data.nodes.map(n => n.kind))];
  const only = (graph || !!neighbors) && explicit && data.edges.length > 0;
  // Corpus queries can include other kinds as connected endpoints.
  const category = browse ? "" : categories.find(k => k === kind) ?? "";
  // Count before hiding dotted edges, but after applying the current focus
  // and category. A loaded neighbourhood may be only part of the corpus.
  const scoped = useMemo(() => filterProjection(data, focus, category, "", false), [data, focus, category]);
  const cluesOnly = !pending && !filters?.failed && (graph || !!neighbors) && scoped.edges.length > 0 &&
    scoped.edges.every(e => e.inferred);
  const available = useMemo(() => only ? filterProjection(scoped, focus, "", "", true) : scoped,
    [scoped, focus, only]);
  const { names, groups } = useMemo(() => relationChoices(available), [available]);
  const filter = graph && predicate && names.includes(predicate.name) &&
    groups.has(predicate.name) === predicate.grouped ? predicate.name : "";
  const group = groups.get(filter);
  const projected = useMemo(() => {
    if (!filter) return available;
    if (group) return filterProjection({ ...available, edges: group.edges }, focus, "", "", true);
    return filterProjection(available, focus, "", filter, only);
  }, [available, focus, group, filter, only]);
  // Evidence belongs to a particular response, even when a later revision
  // uses the very same endpoint ids and predicate.
  const edge = (graph || focus) && picked && projected.edges.includes(picked) ? picked : undefined;
  const current = projected.nodes.find(n => n.id === focus);
  // A background refresh can replace every node without changing the reader's selection.
  const subject = pending ? undefined : current?.id;
  const showDetails = () => {
    const panel = inspector.current;
    if (!panel) return;
    panel.scrollTop = 0;
    panel.focus({ preventScroll: true });
    panel.scrollIntoView?.({ block: "nearest" });
  };
  // A predicate describes just this step. Keep the explicit-only preference
  // across visits, but don't hide the next step behind the previous predicate.
  useLayoutEffect(() => {
    setPredicate(undefined);
    setDirectory(false);
    setPicked(undefined);
  }, [focus]);
  // Don't restore a vanished group or reinterpret it as a same-named verb.
  useLayoutEffect(() => {
    if (predicate && !pending && !filter) {
      setPredicate(undefined);
      setPicked(undefined);
    }
  }, [predicate, pending, filter]);
  useLayoutEffect(() => {
    if (inspector.current) inspector.current.scrollTop = 0;
    const root = board.current;
    if (!root || (document.activeElement !== document.body && !root.contains(document.activeElement))) return;
    if (edge || (subject && root.clientWidth > 0 && root.clientWidth <= 830)) showDetails();
    else if (subject && document.activeElement === document.body) {
      root.querySelector<HTMLElement>('[data-entity][aria-pressed="true"]')?.focus({ preventScroll: true });
    }
  }, [edge, subject]);
  function changeExplicit(value: boolean) {
    setExplicit(value);
    setPredicate(undefined);
    setPicked(undefined);
  }
  function clearLocal() {
    setKind("");
    changeExplicit(false);
  }
  function clear() {
    clearLocal();
    browse?.change("");
  }
  function choose(id: string) {
    setPicked(undefined);
    setDirectory(false);
    if (id === focus && id) showDetails();
    else if (focus && id && props.onFollow) {
      // Never replace the inspected predicate with a different one between
      // the same nodes. Directory jumps may have no visible connecting edge.
      const connects = (e: BodyEdge) =>
        (e.left === focus && e.right === id) || (e.right === focus && e.left === id);
      props.onFollow(id, edge && connects(edge) ? edge : projected.edges.find(connects));
    } else onFocus(id);
  }
  function select(next?: BodyEdge) {
    setPicked(next);
    if (!next && edge) showDetails();
  }
  function backToCanvas() {
    const frame = board.current?.querySelector<HTMLElement>(".atlas-frame");
    const button = frame?.querySelector<HTMLElement>('[data-entity][aria-pressed="true"]') ??
      frame?.querySelector<HTMLElement>("[data-entity]");
    (button ?? frame)?.focus({ preventScroll: true });
    frame?.scrollIntoView?.({ block: "nearest" });
  }
  const kindSelect = (
    <BodyKindSelect kind={browse?.kind ?? category} focus={focus} options={categories}
      change={value => {
        setPicked(undefined);
        if (browse) browse.change(value);
        else setKind(value);
      }} />
  );
  if (!data.nodes.length || (focus && !current)) {
    const empty = (
      <div className="work-empty">
        <p>当前范围暂无可显示的实体。</p>
        {focus && <button className="text-link" type="button" onClick={() => choose("")}>返回总览</button>}
      </div>
    );
    return browse ? (
      <div className="body-atlas">
        <div className="atlas-tools">{kindSelect}</div>
        {empty}
      </div>
    ) : empty;
  }
  const filterKey = JSON.stringify([view, focus, browse?.kind ?? category, filter, explicit]);
  const peers = neighbors && (filter || explicit || neighbors.text.trim()) ? projected.nodes : data.nodes;
  const matches = neighbors ? peers.filter(n => n.id !== focus) : peers;
  const hiddenBy = !matches.length && data.edges.length > 0
    ? filter ? "该关系类型下没有匹配的邻居，请选择「全部关系」。"
      : only ? "仅找到同段出现的邻居，取消「只看明确关系」即可查看。" : undefined
    : undefined;

  return (
    <div className="body-atlas">
      <div className="atlas-tools">
        {current && (
          <button type="button" className="text-link" onClick={() => choose("")}>
            <ArrowLeft size={16} /> 返回总览
          </button>
        )}
        {kindSelect}
        {(neighbors || (graph && data.edges.length > 0)) && (
          <>
            {graph && <select aria-label="关系类型" disabled={pending || !data.edges.length} value={pending ? "" : filter}
              aria-describedby={!pending && group?.note ? relationNote : undefined}
              className={groups.size ? "atlas-group-select" : undefined}
              onChange={e => {
                const name = e.target.value;
                setPredicate(name ? { name, grouped: groups.has(name) } : undefined);
                setPicked(undefined);
              }}>
              <option value="">全部关系</option>
              {!pending && names.map(name => <option key={name} value={name}>{name}</option>)}
            </select>}
            <label className="check-option">
              <input ref={explicitBox} type="checkbox" checked={explicit}
                aria-describedby={cluesOnly ? clueNote : undefined}
                onChange={e => changeExplicit(e.target.checked)} /> 只看明确关系
            </label>
          </>
        )}
        <button className="text-link" type="button" disabled={pending && !neighbors} aria-expanded={expanded} onClick={() => {
          if (expanded && neighbors?.text) neighbors.change("");
          setDirectory(!expanded);
        }}>
          <ListFilter size={15} /> {neighbors ? "查找邻居" : "本图实体 · " + data.nodes.length}
        </button>
      </div>
      {!pending && group?.note && <p id={relationNote} className="muted atlas-group-note" role="status">{group.note}</p>}
      {cluesOnly && (
        <div className="atlas-clue-note">
          <p id={clueNote} role="status">{only
            ? "本图没有明确关系，已隐藏 " + scoped.edges.length + " 条同段线索。"
            : "本图仅有 " + scoped.edges.length + " 条同段线索，请核对原文。"}</p>
          {only && <button type="button" className="text-link" onClick={() => {
            changeExplicit(false);
            explicitBox.current?.focus({ preventScroll: true });
          }}>显示同段线索</button>}
        </div>
      )}
      {expanded && (!pending || neighbors) && <Catalogue nodes={matches} neighbors={neighbors} center={current?.label} hiddenBy={hiddenBy}
        onFocus={id => { if (!neighbors) setKind(""); choose(id); }} />}
      {!pending && <div className="map-board atlas-board" ref={board}>
        <Canvas key={filterKey} data={projected} focus={focus} view={view} onFocus={choose}
          edge={edge} select={select} clear={clear} />
        <section ref={inspector} tabIndex={-1} className="atlas-inspector" aria-label="正文依据">
          <button type="button" className="text-link atlas-back" onClick={backToCanvas}>
            <ArrowLeft size={15} /> 返回图中
          </button>
          {projected.nodes.length
            ? <Inspector key={filterKey} {...props} data={projected} onFocus={choose} edge={edge} select={select}
                hiddenClues={cluesOnly && only} />
            : <p className="muted">试试其他类别或关系。</p>}
        </section>
      </div>}
      {!pending && graph && !!projected.edges.length && (
        <p className="muted map-help">
          图中展示部分关联，选择实体查看邻居和原文。
          {projected.edges.some(e => e.inferred) && "虚线只表示同段出现，具体联系需核对原文。"}
        </p>
      )}
    </div>
  );
}
