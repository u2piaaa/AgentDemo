import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { BookOpen, Copy, MessageSquarePlus, Search } from "lucide-react";
import { currentSessionSignal, workspaceApi } from "../../api";
import type { ComparisonRequest, Edition, Preview } from "./ComparisonShelf";
import { ComparisonQuote, ComparisonSpot } from "./ComparisonSpot";
import { Modal, Status } from "./Shared";
import { errorText, toggle } from "./types";
import { useWorkspace } from "./Workspace";

type Passage = {
  role: "primary" | "match" | "context";
  passage: number;
  start: number;
  end: number;
  content: string;
  opening: boolean;
  matching?: "multilingual" | "semantic" | "hybrid" | null;
};
type Result = Preview & { passages: Passage[] };
const label = { primary: "主段", match: "其他匹配", context: "相邻上下文" };
const method = { multilingual: "多语匹配", semantic: "语义匹配", hybrid: "混合匹配" };
const keyOf = (row: Result, part: Passage) => row.slot + "-" + part.passage;

// Resolve only numbered slots from this exact request. Never infer the document
// from a title, since two materials can have the same name.
function valid(row: Result, i: number, request: ComparisonRequest, edition: Edition) {
  const parts = row.passages;
  return row.slot === i + 1 && typeof row.title === "string" && !!row.title &&
    row.version === (edition === "first" ? 1 : request.items[i].version) &&
    Array.isArray(parts) && parts.length >= 1 && parts.length <= 3 &&
    new Set(parts.map(p => p.passage)).size === parts.length &&
    parts.every((p, j) =>
      (j === 0 ? p.role === "primary" : p.role === "match" || p.role === "context") &&
      Number.isSafeInteger(p.passage) && p.passage > 0 &&
      Number.isSafeInteger(p.start) && Number.isSafeInteger(p.end) && p.start >= 0 && p.end > p.start &&
      typeof p.content === "string" && Array.from(p.content).length === p.end - p.start);
}

export function ComparisonReader({ request, rows, close, draft, verifying, invalidate }: {
  request: ComparisonRequest; rows: Preview[]; close: () => void;
  draft: (edition: Edition, query: string) => void; verifying: boolean; invalidate: (reason: unknown) => void;
}) {
  const { sheet, open, server } = useWorkspace();
  const [edition, setEdition] = useState<Edition>("current");
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<Result[]>();
  const [selected, choose] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [copyStatus, setCopy] = useState<"done" | "manual">();
  const reading = useRef<AbortController | null>(null);
  const copyId = useRef(0);
  const content = useRef<HTMLDivElement>(null);
  const back = useRef<{ key: string; scroll: number } | null>(null);
  useLayoutEffect(() => () => {
    reading.current?.abort();
    copyId.current++;
  }, []);

  // The detail sheet owns the only active dialog. Restore its opener when the
  // comparison remounts, including a previously expanded secondary passage.
  useEffect(() => {
    if (sheet || !back.current) return;
    const { key, scroll } = back.current;
    back.current = null;
    const button = content.current?.querySelector<HTMLButtonElement>('[data-passage="' + key + '"]');
    if (!button) return;
    const details = button.closest("details");
    if (details) details.open = true;
    const dialog = button.closest("dialog");
    if (dialog) dialog.scrollTop = scroll;
    button.focus({ preventScroll: true });
    button.scrollIntoView?.({ block: "nearest" });
  }, [sheet]);

  function resetCopy() {
    copyId.current++;
    setCopy(undefined);
  }
  function reset() {
    reading.current?.abort();
    setResult(undefined);
    choose([]);
    setBusy(false);
    setError("");
    resetCopy();
  }
  async function extract() {
    reset();
    const controller = new AbortController();
    reading.current = controller;
    const signal = AbortSignal.any([controller.signal, currentSessionSignal()]);
    setBusy(true);
    try {
      const output = await workspaceApi<Result[]>("comparison/passages", "POST", {
        ...request, edition, query: query.trim(),
      }, signal);
      if (signal.aborted) return;
      if (!Array.isArray(output) || output.length !== rows.length ||
        output.some((row, i) => !valid(row, i, request, edition))) {
        throw new Error("返回的原文与对照清单不一致，请重新提取。");
      }
      setResult(output);
      choose(output.map(row => keyOf(row, row.passages[0])));
    } catch (e) {
      if (signal.aborted) return;
      if (e && typeof e === "object" && "status" in e && [401, 403, 404, 409].includes(Number(e.status))) {
        invalidate(e);
      } else setError(errorText(e));
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  }
  const text = result?.flatMap(row => row.passages
    .filter(part => selected.includes(keyOf(row, part))).map(part => part.content)).join("\n\n") ?? "";
  async function copy() {
    const id = ++copyId.current;
    try {
      await navigator.clipboard.writeText(text);
      if (id === copyId.current) setCopy("done");
    } catch {
      if (id === copyId.current) setCopy("manual");
    }
  }

  function passage(row: Result, part: Passage) {
    const key = keyOf(row, part);
    const name = "第 " + row.slot + " 份第 " + part.passage + " 段";
    const hint = part.role === "context" ? "" : part.opening ? "开头摘录"
      : part.matching ? method[part.matching] : "关键词匹配";
    return (
      <div className="comparison-passage" key={key}>
        <div>
          <label className="check-option">
            <input type="checkbox" aria-label={"勾选" + name} checked={selected.includes(key)}
              onChange={() => { choose(toggle(selected, key)); resetCopy(); }} />
            {label[part.role]}
          </label>
          {hint && <small>{hint}</small>}
          <button className="text-link" type="button" data-passage={key} aria-label={"打开" + name + "原文"}
            disabled={verifying} onClick={event => {
              back.current = { key, scroll: event.currentTarget.closest("dialog")?.scrollTop ?? 0 };
              open({ type: "detail", id: request.items[row.slot - 1].id,
                version: row.version, start: part.start, end: part.end });
            }}>
            <BookOpen size={14} />第 {part.passage} 段原文
          </button>
        </div>
        {part.role === "primary" && !part.opening && <ComparisonSpot content={part.content} query={query} />}
        <ComparisonQuote name={name} text={part.content} />
      </div>
    );
  }

  if (sheet) return null;
  return (
    <Modal title="对照阅读" wide close={close}>
      <div ref={content} className="comparison-reader">
        <form onSubmit={event => {
          event.preventDefault();
          if (!busy && !verifying) void extract();
        }}>
          <label className="comparison-question">
            对照问题
            <input data-focus placeholder="输入同一个问题或关键词" maxLength={512} value={query}
              disabled={verifying} autoComplete="off" spellCheck={false}
              onChange={e => { reset(); setQuery(e.target.value); }} />
          </label>
          <label>
            对照版本
            <select value={edition} onChange={e => { reset(); setEdition(e.target.value as Edition); }}
              disabled={verifying}>
              <option value="current">当前版本</option>
              <option value="first">初版</option>
            </select>
          </label>
          <button type="submit" className="primary-action" aria-disabled={busy} disabled={verifying}>
            <Search size={16} />提取原文
          </button>
        </form>
        <p className="muted">在{server ? "服务器" : "本机"}逐份查找。问题留空或未找到匹配时显示开头摘录。</p>
        <Status loading={busy} error={error} />
        {result && result.length > 1 && (
          <nav className="comparison-jumps" aria-label="跳转对照资料">
            {result.map(row => (
              <button type="button" className="filter-chip" key={row.slot}
                title={row.title} aria-label={"跳到第 " + row.slot + " 份 " + row.title} onClick={() => {
                  const target = content.current?.querySelector<HTMLElement>('[data-slot="' + row.slot + '"]');
                  target?.focus({ preventScroll: true });
                  target?.scrollIntoView?.({ block: "start" });
                }}>
                {row.slot}<span>{row.title}</span>
              </button>
            ))}
          </nav>
        )}
        <div className="comparison-grid">
          {rows.map((entry, i) => {
            const row = result?.[i];
            const title = row?.title ?? entry.title;
            const version = !row && edition === "first" ? "待读初版" : "第" + (row?.version ?? entry.version) + "版";
            return (
              <article key={entry.slot} tabIndex={-1} data-slot={entry.slot}
                aria-label={"第 " + entry.slot + " 份 " + title + " " + version}>
                <header>
                  <span className="comparison-index">{entry.slot}</span><h3>{title}</h3>
                  <small>{version}</small>
                </header>
                {row && passage(row, row.passages[0])}
                {row && row.passages.length > 1 && (
                  <details>
                    <summary>另有 {row.passages.length - 1} 段原文</summary>
                    {row.passages.slice(1).map(part => passage(row, part))}
                  </details>
                )}
              </article>
            );
          })}
        </div>
        {copyStatus === "manual" && (
          <label className="comparison-manual">
            剪贴板不可用，请手动复制下方勾选的原文。
            <textarea readOnly rows={4} value={text} onFocus={event => event.target.select()} />
          </label>
        )}
        <div className="comparison-actions">
          {result && <>
            <span className="muted" role="status">
              {copyStatus === "done" ? "已复制 " : "已勾选 "}{selected.length} 段。勾选即包含整段。仅复制正文，不附标题和版本。
            </span>
            <button className="secondary-action" type="button" disabled={!text || verifying} onClick={() => void copy()}>
              <Copy size={15} />复制勾选原文
            </button>
          </>}
          <button className="secondary-action" type="button" disabled={busy || verifying}
            title="按整个对照清单准备本地摘录提问，问题需手动发送。"
            onClick={() => draft(edition, query)}>
            <MessageSquarePlus size={15} />本地提问草稿
          </button>
        </div>
        <p className="muted">提问使用清单中的全部 {rows.length} 份文档，需手动发送。</p>
        {verifying && <p className="muted" role="status">正在核对资料和版本…</p>}
      </div>
    </Modal>
  );
}
