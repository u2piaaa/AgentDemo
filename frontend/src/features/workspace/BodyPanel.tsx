import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { BookOpen, CirclePause, CirclePlay, FileSearch, Link2, RefreshCw, Search, X } from "lucide-react";
import { workspaceApi } from "../../api";
import { BodyAtlas, BodyKindSelect, type BodyEdge, type BodyEvidence, type BodyNode, type BodyProjection } from "./BodyAtlas";
import { BodyTrail, MAX_STEPS, type Visit } from "./BodyTrail";
import { cloudMatches } from "./bodyLayout";
import { bodyLink, validSource, type BodyEntry, type BodySource } from "./bodyLink";
import { Empty, Status } from "./Shared";
import { useWorkspace } from "./Workspace";
import { errorText, selectionOptions } from "./types";
import "./bodyPanel.css";

type Progress = { total: number; ready: number; redacted: number };
type Projection = BodyProjection & Progress & {
  tags: string[];
  limited: boolean;
  source?: BodySource & { title: string };
};
type Snapshot = { selection: string; run: string; focus: string; neighbor: string; value: Projection };
type Props = { space: string; view: "graph" | "cloud"; entry?: BodyEntry; onScope?: (entry: BodyEntry) => void };

function citations(row: BodyNode | BodyEdge) {
  if (!("kind" in row) || (!row.house_facts && !row.article_passages)) return row.evidence;
  return [...row.evidence, ...(row.house_facts ?? []).map(f => f.evidence),
    ...(row.article_passages ?? []).map(p => p.evidence)];
}

// Older servers ignore extra query parameters. Verify the echoed scope and
// every citation before displaying any title, graph, link or question action.
function verified(value: Projection, source: BodySource) {
  const doc = value.source;
  if (!doc || doc.item_id !== source.item_id || doc.version !== source.version ||
      !doc.title?.trim() || value.total !== 1 || value.ready !== 1) return false;
  const matches = (e: BodyEvidence) => e?.item_id === doc.item_id && e.version === doc.version && e.title === doc.title;
  return [...value.nodes, ...value.edges].every(row => row.documents === 1 && row.evidence.length > 0 &&
    citations(row).every(matches));
}

const unverified = new Error("未能核对单篇范围，结果已隐藏。请确认工作区服务已更新后重试。");
function sourceError(reason: unknown) {
  if (reason === unverified) return unverified.message;
  const status = reason && typeof reason === "object" && "status" in reason ? Number(reason.status) : 0;
  if ([401, 403, 404].includes(status)) return "此文档或版本已不可用，可能已更新或移出当前范围。";
  if (status === 409) return "此版本的正文索引尚未就绪。请稍后重试，或解除单篇限制后在原范围继续分析。";
  return "无法读取指定文档，单篇限制仍然有效。请检查连接后重试。";
}

function indexPath(scope: string, tag: string) {
  const params = new URLSearchParams();
  if (scope) params.set("space_id", scope);
  if (tag) params.set("tag", tag);
  return params;
}

function LocalLink({ space, entry }: { space: string; entry: BodyEntry }) {
  const { notify } = useWorkspace();
  const [manual, showManual] = useState("");
  const note = useId();
  const fragment = bodyLink(space, entry);
  if (!fragment || !["localhost", "127.0.0.1", "[::1]"].includes(location.hostname)) return null;
  const address = location.origin + "/" + fragment;
  async function copy() {
    try {
      await navigator.clipboard.writeText(address);
      showManual("");
      notify(entry.source
        ? "已复制本机链接，包含文档编号和版本，请勿外传。"
        : "已复制本机图谱链接，包含空间编号、名称与来源筛选。");
    } catch {
      showManual(address);
    }
  }
  return (
    <>
      <button type="button" className="text-link" onClick={copy} aria-describedby={entry.source ? note : undefined}
        title="链接含空间编号、实体名和来源标签。仅供本机同一账号定位，不会开放访问权限。">
        <Link2 size={14} aria-hidden="true" />复制本机定位链接
      </button>
      {entry.source && <small id={note}>含空间和文档编号、版本、实体名与来源筛选，请勿外传。</small>}
      {manual === address && <input className="atlas-link-manual" readOnly value={address}
        aria-label="本机定位链接，请手动复制" onFocus={e => e.target.select()} />}
    </>
  );
}

export function BodyPanel({ space, view, entry, onScope }: Props) {
  const { revision, open, options, compose, server, sheet } = useWorkspace();
  const readerTrigger = useRef<HTMLButtonElement>(null);
  const [source, setSource] = useState(entry?.source);
  const banner = useRef<HTMLElement>(null);
  const toolbar = useRef<HTMLDivElement>(null);
  const changedSource = useRef(false);
  const [tag, setTag] = useState(entry?.tag ?? "");
  const [input, setInput] = useState("");
  const [focus, setFocus] = useState(entry?.focus ?? "");
  const [anchorKind, setAnchorKind] = useState(!entry?.focus ? entry?.kind ?? "" : "");
  const [neighborKind, setNeighborKind] = useState(entry?.focus ? entry.kind : "");
  const [neighborInput, setNeighborInput] = useState<{ scope: string; text: string }>();
  const [explicit, setExplicit] = useState(false);
  const kind = focus ? neighborKind : anchorKind;
  const [tags, setTags] = useState<string[]>([]);
  const [snapshot, setSnapshot] = useState<Snapshot>();
  const [count, setCount] = useState<Progress & { scope: string }>();
  const [retry, setRetry] = useState(0);
  const [paused, setPaused] = useState(false);
  const [readError, setReadError] = useState("");
  const [writeError, setWriteError] = useState("");
  const [refresh, bump] = useState(0);
  const query = input.trim();
  const scope = JSON.stringify([space, tag, revision, source?.item_id, source?.version]);
  // A permission failure on a batch also invalidates any in-flight map read.
  const access = useMemo(() => new AbortController(), [scope, retry]);
  const text = focus && neighborInput?.scope === scope ? neighborInput.text : "";
  const neighbor = text.trim();
  const selection = JSON.stringify([scope, query, kind]);
  // Neighbour filters can change from step to step. Never carry observations
  // across a different query, source scope, revision or index refresh.
  const run = JSON.stringify([scope, query, refresh]);
  const [trail, setTrail] = useState<{ run: string; entries: Visit[] }>();
  const entries = trail?.run === run ? trail.entries : [];
  const progress = count?.scope === scope ? count : undefined;
  const documentTitle = progress && snapshot?.value.source?.title;
  const building = !source && !!progress && progress.ready < progress.total;
  // Retain a visible selection during a refresh, never during a change of corpus.
  const current = snapshot?.selection === selection ? snapshot : undefined;
  const data = current?.value;
  const switching = current?.focus !== focus || current?.run !== run;
  // Keep the input and the verified path mounted while replacing the neighbourhood.
  const pending = current?.neighbor !== neighbor;
  const neighborLookup = pending && current?.focus === focus;
  const loading = switching || pending;
  const target = data?.nodes.find(n => n.id === focus);

  useLayoutEffect(() => {
    if (!changedSource.current) return;
    changedSource.current = false;
    const element = source ? banner.current : toolbar.current;
    element?.focus({ preventScroll: true });
    element?.scrollIntoView?.({ block: "nearest" });
  }, [source]);

  // The surrounding map can switch between article and memory views. Retain
  // only the location, never a title, excerpt or free-form search.
  useEffect(() => {
    if (source) onScope?.({ view, focus, kind, tag, source });
  }, [source, view, focus, kind, tag, onScope]);

  function discardIfDenied(reason: unknown) {
    if (source || (reason && typeof reason === "object" && "status" in reason && [401, 403, 404].includes(Number(reason.status)))) {
      access.abort();
      setSnapshot(undefined);
      setTrail(undefined);
      setCount(undefined);
      setTags([]);
    }
  }

  useEffect(() => {
    if (access.signal.aborted) return;
    const controller = new AbortController();
    const signal = AbortSignal.any([access.signal, controller.signal]);
    const params = indexPath(space, tag);
    if (source) {
      if (!validSource(source)) {
        setReadError(unverified.message);
        return;
      }
      params.set("item_id", source.item_id);
      params.set("item_version", String(source.version));
    }
    if (query) params.set("q", query);
    if (focus) params.set("focus", focus);
    if (kind) params.set("kind", kind);
    if (neighbor) params.set("neighbor", neighbor);
    const id = window.setTimeout(async () => {
      try {
        if (signal.aborted) return;
        const value = await workspaceApi<Projection>("body-map?" + params, "GET", undefined, signal);
        if (signal.aborted) return;
        if (source && !verified(value, source)) throw unverified;
        setTags(value.tags);
        setSnapshot({ selection, run, focus, neighbor, value });
        // A second window can update an item before the workspace revision arrives.
        setTrail(old => {
          if (old?.run !== run) return undefined;
          const versions = new Map([...value.nodes, ...value.edges].flatMap(row =>
            citations(row).filter(Boolean).map(e => [e.item_id, e.version] as const)));
          return old.entries.some(step => {
            const evidence = step.via?.evidence[0];
            return evidence && versions.has(evidence.item_id) && versions.get(evidence.item_id) !== evidence.version;
          }) ? undefined : old;
        });
        const { total, ready, redacted } = value;
        // A projection can finish after the next indexing transaction.
        setCount(old => old?.scope === scope && old.ready > ready && old.total === total
          ? old : { total, ready, redacted, scope });
      } catch (e) {
        if (signal.aborted) return;
        discardIfDenied(e);
        setReadError(source ? sourceError(e) : errorText(e));
      }
    }, neighbor || (query && !focus) ? 240 : 0);
    setReadError("");
    return () => {
      controller.abort();
      window.clearTimeout(id);
    };
  }, [space, tag, scope, source, query, kind, selection, focus, run, neighbor, access]);

  useEffect(() => {
    if (!building || paused || access.signal.aborted) return;
    const controller = new AbortController();
    const signal = AbortSignal.any([access.signal, controller.signal]);
    const url = "body-index?" + indexPath(space, tag);
    let lastRefresh = 0;
    let id = 0;
    let idle = 0;
    async function step() {
      try {
        if (signal.aborted) return;
        const result = await workspaceApi<Progress & { processed: number }>(url, "POST", undefined, signal);
        if (signal.aborted) return;
        setCount({ scope, ...result });
        const done = result.ready >= result.total;
        // Refresh on the first batch, occasionally as more material arrives, and on completion.
        if (done || Date.now() - lastRefresh > 20000) {
          lastRefresh = Date.now();
          bump(i => i + 1);
        }
        if (done) return;
        // A second tab may hold this batch. Back off and read its committed work.
        idle = result.processed ? 0 : Math.min(idle + 1, 5);
        id = window.setTimeout(step, idle ? 200 * 2 ** idle : 40);
      } catch (e) {
        if (signal.aborted) return;
        discardIfDenied(e);
        setWriteError(errorText(e));
      }
    }
    setWriteError("");
    id = window.setTimeout(step, 0);
    return () => {
      controller.abort();
      window.clearTimeout(id);
    };
  }, [building, space, scope, tag, paused, access]);

  function visit(index: number) {
    setNeighborInput(undefined);
    setFocus(entries[index].id);
    setNeighborKind(entries[index].neighbors);
    setTrail({ run, entries: entries.slice(0, index) });
  }

  function choose(value: string, via?: BodyEdge) {
    const seen = entries.findIndex(step => step.id === value);
    if (value && seen !== -1) {
      visit(seen);
      return;
    }
    if (value && target && !loading && !readError && !writeError) {
      const item = { id: target.id, label: target.label, kind: target.kind, neighbors: neighborKind, via };
      setTrail({ run, entries: [...entries, item].slice(-MAX_STEPS) });
    } else setTrail(undefined);
    setNeighborInput(undefined);
    setNeighborKind("");
    setFocus(value);
  }

  useEffect(() => {
    const trigger = readerTrigger.current;
    if (sheet || !trigger) return;
    readerTrigger.current = null;
    if (trigger.isConnected && document.activeElement === document.body) trigger.focus({ preventScroll: true });
  }, [sheet]);

  function openEvidence({ item_id, version, start, end }: BodyEvidence) {
    const trigger = document.activeElement;
    if (trigger instanceof HTMLButtonElement && trigger.closest(".atlas-inspector")) readerTrigger.current = trigger;
    open({ type: "detail", id: item_id, version, start, end });
  }

  function search(value: string) {
    choose("");
    setInput(value);
  }

  function changeTag(value: string) {
    setTrail(undefined);
    setNeighborInput(undefined);
    setWriteError("");
    setTag(value);
  }

  function changeSource(next?: BodySource, center = focus) {
    access.abort();
    setSnapshot(undefined);
    setTrail(undefined);
    setCount(undefined);
    setTags([]);
    setReadError("");
    setWriteError("");
    setNeighborInput(undefined);
    setFocus(center);
    changedSource.current = true;
    setSource(next);
    if (!next) onScope?.({ view, focus: center, kind, tag });
  }

  function reset() {
    search("");
    setExplicit(false);
    setAnchorKind("");
    if (!source) changeTag("");
  }

  const browse = { kind, change: focus ? setNeighborKind : setAnchorKind };
  // A category search includes related endpoints for navigation in the graph.
  // The cloud shows only matching entries until a reader follows one of them.
  const { projection, fragments } = useMemo(() => {
    if (!data || view === "graph" || focus || !(kind || query)) return { projection: data };
    const matches = data.nodes.filter(n => n.matched !== false && (!kind || n.kind === kind));
    const { nodes, fragments } = cloudMatches(matches, query, kind);
    return { projection: { nodes, edges: [] }, fragments };
  }, [data, view, focus, kind, query]);

  const error = readError || writeError;

  return (
    <div className="body-panel">
      {source && (
        <section ref={banner} tabIndex={-1} className="body-source" aria-label="单篇范围">
          <div>
            <strong aria-live="polite">
              <FileSearch size={16} aria-hidden="true" />
              {documentTitle ? "只看「" + documentTitle + "」" : error ? "单篇范围未核实" : "正在核对单篇范围"}
              {" · 第"}{source.version}版
            </strong>
            <button type="button" className="text-link" onClick={() => changeSource()}>
              <X size={15} aria-hidden="true" />解除单篇限制
            </button>
          </div>
          <p>{tag && "来源标签「" + tag + "」。"}同名人物仍可能不同，请核对原文。</p>
        </section>
      )}
      <div ref={toolbar} tabIndex={-1} role="group" aria-label="正文查找与筛选" className="map-toolbar body-search">
        <label className="work-search">
          <Search size={16} aria-hidden="true" />
          <input type="search" aria-label="查找正文实体" placeholder="查找人物、家族、地区或事件…"
            maxLength={108} value={input} onChange={e => search(e.target.value)} />
        </label>
        {!source && <select aria-label="按来源标签筛选" value={tag} onChange={e => changeTag(e.target.value)}>
          <option value="">全部来源标签</option>
          {tag && !tags.includes(tag) && <option value={tag}>{tag}</option>}
          {tags.map(t => <option key={t} value={t}>{t}</option>)}
        </select>}
        {(query || (!source && tag) || focus || kind) && (
          <button type="button" className="text-link" onClick={reset}>清除筛选</button>
        )}
      </div>
      {progress && (
        <div className="map-meta body-count">
          <span>
            {building ? paused || writeError ? "已暂停" : server ? "正在服务器提取" : "正在本地提取" : "已分析正文"}
            {" · "}{progress.ready.toLocaleString()} / {progress.total.toLocaleString()} 份文档
          </span>
          {building && <>
            <progress max={progress.total} value={progress.ready} aria-label="正文分析进度" />
            {!writeError && (
              <button className="text-link" type="button" onClick={() => {
                setPaused(value => !value);
                bump(i => i + 1);
              }}>
                {paused ? <CirclePlay size={15} /> : <CirclePause size={15} />}
                {paused ? "继续分析" : "暂停分析"}
              </button>
            )}
          </>}
          {!server && data && !neighbor && !loading && !error && !!data.nodes.length && (!query || focus) &&
            <LocalLink space={space} entry={{ view, focus, tag, kind, source }} />}
          {progress.redacted > 0 &&
            <span title="疑似敏感的标题或段落已跳过，包括网址和凭据等。">有 {progress.redacted.toLocaleString()} 份跳过了疑似敏感内容</span>}
        </div>
      )}
      {!!entries.length && !!focus && !switching && !writeError && (!readError || neighborLookup) && (
        <BodyTrail entries={entries} target={target} visit={visit} onOpen={openEvidence} />
      )}
      {error && (
        <div className="body-failure">
          <Status error={error} />
          <button className="text-link" type="button" onClick={() => {
            setPaused(false);
            setWriteError("");
            if (!neighborLookup || writeError) bump(i => i + 1);
            setRetry(i => i + 1);
          }}><RefreshCw size={15} /> 重试</button>
        </div>
      )}
      {!error && <Status loading={loading && !(neighborLookup && neighbor)} />}
      {!data && !!kind && <div className="atlas-tools"><BodyKindSelect {...browse} focus={focus} /></div>}
      {data && projection && (data.total === 0 ? (
        <Empty icon={BookOpen} title={tag ? "此标签下没有可分析的文档" : "还没有已入库的文档"}>
          <p>{tag ? "切换来源标签，或清除筛选查看整个范围。" : "添加一份文档，或切换到来源与记忆。"}</p>
        </Empty>
      ) : data.ready === 0 ? (
        <p className="muted map-help">首次打开会分批分析正文。离开后保留进度，重新打开即可继续。</p>
      ) : (
        <>
          <BodyAtlas data={projection} fragments={fragments} view={view} focus={focus} onFocus={choose} onFollow={choose} browse={browse}
            onLimit={source ? undefined : ({ item_id, version }, center) => changeSource({ item_id, version }, center)}
            filters={{ text, change: value => setNeighborInput({ scope, text: value }), pending, failed: !!readError,
              limited: data.limited, explicit, setExplicit }}
            onAsk={source && loading ? undefined : (sources, labels) => {
              const ids = [...new Set(sources.map(e => e.item_id))];
              const subject = labels.map(s => "「" + s + "」").join("和");
              const question = source
                ? "这份资料中" + subject + (labels.length > 1 ? "之间有什么联系？" : "有哪些记载？") +
                  "请列出原文依据，注意区分同名对象和不同时期。"
                : labels.length > 1
                ? subject + "之间有什么联系？请按来源分别列出依据，标明有分歧或无法确定的地方。"
                : "关于" + subject + "，各份资料分别提到了什么？请标明来源和时间。";
              compose({
                ...selectionOptions(options, ids), model_ids: ["local"], auto_route: false, semantic: false,
                persona_id: null, include_global: false, agent_mode: false, tools_enabled: false, effort: null,
              }, question);
            }}
            onOpen={openEvidence} />
          {!pending && <p className="muted map-help">
            {data.limited && "这里显示部分结果，可搜索全部已分析的实体。"}
            {view === "cloud"
              ? "按文档数、词频与类型排序，兼顾不同文字的名称。选择词语可查看原文与关联。"
              : "实线来自语句匹配，可能误读同名、时间或立场。" + (source ? "" : "可按来源标签分开核对。")}
          </p>}
        </>
      ))}
    </div>
  );
}
