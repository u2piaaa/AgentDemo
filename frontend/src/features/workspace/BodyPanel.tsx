import { useEffect, useMemo, useState } from "react";
import { BookOpen, CirclePause, CirclePlay, RefreshCw, Search } from "lucide-react";
import { workspaceApi } from "../../api";
import { BodyAtlas, BodyKindSelect, type BodyProjection } from "./BodyAtlas";
import { Empty, Status } from "./Shared";
import { useWorkspace } from "./Workspace";
import { errorText, selectionOptions } from "./types";
import "./bodyPanel.css";

type Progress = { total: number; ready: number; redacted: number };
type Projection = BodyProjection & Progress & { tags: string[]; limited: boolean };
type Snapshot = { selection: string; focus: string; value: Projection };
type Props = { space: string; view: "graph" | "cloud" };

function indexPath(scope: string, tag: string) {
  const params = new URLSearchParams();
  if (scope) params.set("space_id", scope);
  if (tag) params.set("tag", tag);
  return params;
}

export function BodyPanel({ space, view }: Props) {
  const { revision, open, options, compose } = useWorkspace();
  const [tag, setTag] = useState("");
  const [input, setInput] = useState("");
  const [focus, setFocus] = useState("");
  const [anchorKind, setAnchorKind] = useState("");
  const [neighborKind, setNeighborKind] = useState("");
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
  const scope = JSON.stringify([space, tag, revision]);
  const selection = JSON.stringify([scope, query, kind]);
  const progress = count?.scope === scope ? count : undefined;
  const building = !!progress && progress.ready < progress.total;
  // Retain a visible selection during a refresh, never during a change of corpus.
  const current = snapshot?.selection === selection ? snapshot : undefined;
  const data = current?.value;
  const loading = current?.focus !== focus;

  useEffect(() => {
    const controller = new AbortController();
    const params = indexPath(space, tag);
    if (query) params.set("q", query);
    if (focus) params.set("focus", focus);
    if (kind) params.set("kind", kind);
    const id = window.setTimeout(async () => {
      try {
        const value = await workspaceApi<Projection>("body-map?" + params, "GET", undefined, controller.signal);
        if (controller.signal.aborted) return;
        setTags(value.tags);
        setSnapshot({ selection, focus, value });
        const { total, ready, redacted } = value;
        // A projection can finish after the next indexing transaction.
        setCount(old => old?.scope === scope && old.ready > ready && old.total === total
          ? old : { total, ready, redacted, scope });
      } catch (e) {
        if (!controller.signal.aborted) setReadError(errorText(e));
      }
    }, query && !focus ? 240 : 0);
    setReadError("");
    return () => {
      controller.abort();
      window.clearTimeout(id);
    };
  }, [space, tag, scope, query, kind, selection, focus, refresh, retry]);

  useEffect(() => {
    if (!building || paused) return;
    const controller = new AbortController();
    const url = "body-index?" + indexPath(space, tag);
    let lastRefresh = 0;
    let id = 0;
    let idle = 0;
    async function step() {
      try {
        const result = await workspaceApi<Progress & { processed: number }>(url, "POST", undefined, controller.signal);
        if (controller.signal.aborted) return;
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
        if (!controller.signal.aborted) setWriteError(errorText(e));
      }
    }
    setWriteError("");
    id = window.setTimeout(step, 0);
    return () => {
      controller.abort();
      window.clearTimeout(id);
    };
  }, [building, space, scope, tag, paused, retry]);

  function choose(value: string) {
    setNeighborKind("");
    setFocus(value);
  }

  function search(value: string) {
    choose("");
    setInput(value);
  }

  function changeTag(value: string) {
    setWriteError("");
    setTag(value);
  }

  function reset() {
    search("");
    setAnchorKind("");
    changeTag("");
  }

  const browse = { kind, change: focus ? setNeighborKind : setAnchorKind };
  // A category search includes related endpoints for navigation in the graph.
  // The cloud shows only matching entries until a reader follows one of them.
  const projection = useMemo(() => {
    if (!data || view === "graph" || focus || !(kind || query)) return data;
    return { nodes: data.nodes.filter(n => n.matched !== false && (!kind || n.kind === kind)), edges: [] };
  }, [data, view, focus, kind, query]);

  const error = readError || writeError;

  return (
    <div className="body-panel">
      <div className="map-toolbar body-search">
        <label className="work-search">
          <Search size={16} aria-hidden="true" />
          <input type="search" aria-label="查找正文实体" placeholder="查找人物、家族、地区或事件…"
            maxLength={108} value={input} onChange={e => search(e.target.value)} />
        </label>
        <select aria-label="按来源标签筛选" value={tag} onChange={e => changeTag(e.target.value)}>
          <option value="">全部来源标签</option>
          {tag && !tags.includes(tag) && <option value={tag}>{tag}</option>}
          {tags.map(t => <option key={t} value={t}>{t}</option>)}
        </select>
        {(query || tag || focus || kind) && (
          <button type="button" className="text-link" onClick={reset}>清除筛选</button>
        )}
      </div>
      {progress && (
        <div className="map-meta body-count">
          <span>
            {building ? paused || writeError ? "已暂停" : "正在本地提取" : "已分析正文"}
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
          {progress.redacted > 0 &&
            <span title="疑似敏感的标题或段落已跳过，包括网址和凭据等。">有 {progress.redacted.toLocaleString()} 份跳过了疑似敏感内容</span>}
        </div>
      )}
      {error && (
        <div className="body-failure">
          <Status error={error} />
          <button className="text-link" type="button" onClick={() => {
            setPaused(false);
            setRetry(i => i + 1);
          }}><RefreshCw size={15} /> 重试</button>
        </div>
      )}
      {!error && <Status loading={loading} />}
      {!data && !!kind && <div className="atlas-tools"><BodyKindSelect {...browse} focus={focus} /></div>}
      {data && projection && (data.total === 0 ? (
        <Empty icon={BookOpen} title={tag ? "此标签下没有可分析的文档" : "还没有已入库的文档"}>
          <p>{tag ? "切换来源标签，或清除筛选查看整个范围。" : "添加一份文档，或切换到来源与记忆。"}</p>
        </Empty>
      ) : data.ready === 0 ? (
        <p className="muted map-help">首次打开会分批分析正文。离开后保留进度，重新打开即可继续。</p>
      ) : (
        <>
          <BodyAtlas data={projection} view={view} focus={focus} onFocus={choose} browse={browse}
            onAsk={(sources, labels) => {
              const ids = [...new Set(sources.map(e => e.item_id))];
              const subject = labels.map(s => "「" + s + "」").join("和");
              const question = labels.length > 1
                ? subject + "之间有什么联系？请按来源分别列出依据，标明有分歧或无法确定的地方。"
                : "关于" + subject + "，各份资料分别提到了什么？请标明来源和时间。";
              compose({
                ...selectionOptions(options, ids), model_ids: ["local"], auto_route: false, semantic: false,
                persona_id: null, include_global: false, agent_mode: false, tools_enabled: false, effort: null,
              }, question);
            }}
            onOpen={({ item_id, version, start, end }) => open({ type: "detail", id: item_id, version, start, end })} />
          <p className="muted map-help">
            {data.limited && "这里显示部分结果，可搜索全部已分析的实体。"}
            {view === "cloud"
              ? "按文档数、词频与类型排序，兼顾不同文字的名称。选择词语可查看原文与关联。"
              : "实线来自语句匹配，可能误读同名、时间或立场。可按来源标签分开核对。"}
          </p>
        </>
      ))}
    </div>
  );
}
