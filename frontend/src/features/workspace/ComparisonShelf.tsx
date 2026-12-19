import { useEffect, useLayoutEffect, useRef, useState, type Ref } from "react";
import { BookOpen, Columns2, MessageSquarePlus, RefreshCw, X } from "lucide-react";
import { currentSessionSignal, workspaceApi } from "../../api";
import { ComparisonReader } from "./ComparisonReader";
import { Status } from "./Shared";
import { errorText, freshOptions, selectionOptions, type Item } from "./types";
import { useWorkspace } from "./Workspace";
import "./comparisonShelf.css";

type Entry = Pick<Item, "id" | "version">;
export type ComparisonList = { items: Entry[]; change: (next: Entry[]) => void };
export type ComparisonRequest = { items: Entry[]; space_id?: string; unfiled?: boolean };
export type Preview = { slot: number; title: string; version: number };
export type Edition = "current" | "first";

export function AddComparison({ list, selected, disabled, clear }: {
  list: ComparisonList; selected: Item[]; disabled: boolean; clear: () => void;
}) {
  const entries = new Map(list.items.map(row => [row.id, row]));
  for (const { id, version } of selected) entries.set(id, { id, version });
  const issue = selected.some(row => row.kind !== "document")
    ? "对照仅支持文档，请先取消勾选记忆片段。"
    : entries.size > 8 ? "对照最多 8 份，本次未添加。请减少勾选或移出已有文档。" : "";
  return (
    <>
      <button type="button" className="text-link" disabled={disabled || !!issue} onClick={() => {
        list.change([...entries.values()]);
        clear();
      }}>
        <Columns2 size={16} /> 加入对照
      </button>
      {issue && <span role="status" className="comparison-issue">{issue}</span>}
    </>
  );
}

// The parent remounts this boundary on every change of account, scope, list or
// workspace revision. Only id + revision survive a recheck, never passages.
export function ComparisonShelf({ list, scope, element }: { list: ComparisonList; scope: string; element: Ref<HTMLElement> }) {
  const { compose } = useWorkspace();
  const [rows, setRows] = useState<Preview[]>();
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [reading, show] = useState(false);
  const active = useRef<AbortController | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const retry = useRef<HTMLButtonElement>(null);
  const returning = useRef(false);
  const request: ComparisonRequest = { items: list.items };
  if (scope === "unfiled") request.unfiled = true;
  else if (scope) request.space_id = scope;

  function invalidate(reason: unknown) {
    returning.current = reading;
    show(false);
    setRows(undefined);
    setError(errorText(reason));
  }
  async function verify(action: "list" | "read" | "draft", edition: Edition = "current", query = "") {
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    const signal = AbortSignal.any([currentSessionSignal(), controller.signal]);
    setBusy(true);
    setError("");
    try {
      const result = await workspaceApi<Preview[]>("comparison/preview", "POST", request, signal);
      if (signal.aborted) return;
      if (!Array.isArray(result) || result.length !== list.items.length || result.some((row, i) =>
        row.slot !== i + 1 || typeof row.title !== "string" || !row.title || row.version !== list.items[i].version)) {
        throw new Error("无法核对资料顺序和版本，请重新选择。");
      }
      setRows(result);
      if (action === "read") show(true);
      if (action === "draft") {
        const ids = list.items.map(row => row.id);
        compose({
          ...selectionOptions(freshOptions(), ids, edition),
          model_ids: ["local"], auto_route: false, tools_enabled: false, agent_mode: false,
          include_global: false, summaries_enabled: false, recall_earlier: false,
        }, query);
      }
    } catch (cause) {
      if (!signal.aborted) invalidate(cause);
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  }
  useLayoutEffect(() => {
    void verify("list");
    return () => active.current?.abort();
  }, []);
  useEffect(() => {
    if (reading || busy || !returning.current) return;
    returning.current = false;
    (retry.current ?? trigger.current)?.focus();
  }, [reading, busy]);
  function closeReader() {
    active.current?.abort();
    returning.current = true;
    setBusy(false);
    show(false);
  }

  return (
    <section aria-label="对照清单" ref={element} tabIndex={-1} className="comparison-shelf">
      <div className="comparison-head">
        <h3><Columns2 size={17} aria-hidden="true" /> 对照清单 <small>{list.items.length} / 8</small></h3>
        <button className="text-link" type="button" onClick={() => list.change([])}>清空对照</button>
      </div>
      <div className="comparison-list">
        {list.items.map(({ id, version }, i) => {
          const title = rows?.[i]?.title;
          return (
            <div key={id}>
              <span className="comparison-index">{i + 1}</span>
              <span title={title}>{title ?? "第 " + (i + 1) + " 份"}</span>
              {title && <small>第{version}版</small>}
              <button type="button" className="icon-button" aria-label={
                "移出对照 第 " + (i + 1) + " 份" + (title ? " " + title : "")
              } onClick={() => list.change(list.items.filter(row => row.id !== id))}>
                <X size={14} aria-hidden="true" />
              </button>
            </div>
          );
        })}
      </div>
      {busy && !reading && <p className="muted" role="status">正在核对资料和版本…</p>}
      {error && <div className="comparison-error">
        <Status error={error} />
        <button className="text-link" type="button" ref={retry} onClick={() => void verify("list")}>
          <RefreshCw size={14} />重新核对
        </button>
      </div>}
      <div className="comparison-actions">
        <span className="muted">可跨搜索和翻页保留。切换空间或离开列表即清空。</span>
        <button className="secondary-action" type="button" disabled={busy || !rows}
          onClick={() => void verify("draft")}>
          <MessageSquarePlus size={15} />本地提问草稿
        </button>
        <button className="primary-action" type="button" ref={trigger} disabled={busy || !rows}
          onClick={() => void verify("read")}>
          <BookOpen size={15} />对照阅读
        </button>
      </div>
      {reading && rows && <ComparisonReader request={request} rows={rows} verifying={busy}
        close={closeReader} invalidate={invalidate} draft={(edition, query) => void verify("draft", edition, query)} />}
    </section>
  );
}
