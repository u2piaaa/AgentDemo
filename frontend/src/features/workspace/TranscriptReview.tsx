import { useMemo, useState } from "react";
import type { Transcript } from "./transcript";
import { Pages, SearchBox } from "./Shared";

export function parseTranscriptFile(file: File) {
  const reader = new Worker(new URL("./transcript.worker.ts", import.meta.url), { type: "module" });
  return new Promise<Transcript>((resolve, reject) => {
    reader.onmessage = (event: MessageEvent<{ error?: string; data?: Transcript }>) => {
      reader.terminate();
      if (event.data.data) resolve(event.data.data);
      else reject(new Error(event.data.error || "解析失败。"));
    };
    reader.onerror = () => {
      reader.terminate();
      reject(new Error("无法启动本地解析，请刷新后重试。"));
    };
    reader.postMessage(file);
  });
}

export function TranscriptReview({
  server,
  data,
  proceed,
  cancel,
  busy,
}: {
  server?: boolean;
  data: Transcript;
  proceed: (file: File) => void;
  cancel: () => void;
  busy: boolean;
}) {
  const [skip, setSkip] = useState(new Set<number>());
  const [edited, setEdited] = useState<Record<number, string>>({});
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [title, setTitle] = useState("");
  const step = 5;
  const text = (i: number) => edited[i] ?? data.messages[i].content;
  const indexes = useMemo(() => data.messages.map((_, i) => i), [data]);
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return q ? indexes.filter((i) => data.messages[i].content.toLowerCase().includes(q)) : indexes;
  }, [query, indexes, data]);
  const shownSet = useMemo(() => new Set(shown), [shown]);
  const picked = indexes.filter((i) => !skip.has(i) && text(i).trim());
  function preview() {
    const messages = picked.map((i) => ({ role: data.messages[i].role, content: text(i).trim() }));
    const payload = JSON.stringify({
      format: "agentdemo.visible.v1",
      title: title.trim(),
      platform: data.platform,
      created_at: data.created_at,
      messages,
    });
    proceed(new File([payload], "visible.json", { type: "application/json" }));
  }
  return (
    <>
      <div className="archive-stats">
        <strong>{data.platform} · 本机检查</strong>
        <span>
          已识别 {indexes.length} 条消息 · 选中 {picked.length} 条
        </span>
      </div>
      <p className="muted">
        原始 JSONL
        留在浏览器。请取消不需要的消息或修改敏感文字，确认预览后仅把选中的文字、来源平台、标题和日期交给{server ? "当前服务器" : "本地后端"}。工具、附件等未识别内容会跳过。
      </p>
      <label>
        对话标题
        <input
          value={title}
          placeholder="默认使用选中的第一条消息"
          disabled={busy}
          onChange={(e) => setTitle(e.target.value)}
          maxLength={200}
        />
      </label>
      <SearchBox
        label="筛选原始文字"
        value={query}
        change={(v) => {
          setOffset(0);
          setQuery(v);
        }}
      />
      <div className="row-actions">
        <button className="filter-chip" disabled={busy} onClick={() => setSkip(new Set(indexes))}>
          清空选择
        </button>
        <button
          className="filter-chip"
          disabled={busy}
          onClick={() => setSkip(new Set([...skip].filter((i) => !shownSet.has(i))))}
        >
          选择匹配消息
        </button>
      </div>
      <div className="review-log">
        {!shown.length && <p className="muted">没有匹配的消息</p>}
        {shown.slice(offset, offset + step).map((i) => (
          <div key={i}>
            <label className="check-option">
              <input
                type="checkbox"
                checked={!skip.has(i)}
                disabled={busy}
                onChange={(e) => {
                  const next = new Set(skip);
                  if (e.target.checked) next.delete(i);
                  else next.add(i);
                  setSkip(next);
                }}
              />
              第 {i + 1} 条 · {data.messages[i].role === "user" ? "提问" : "回答"}
            </label>
            <textarea
              aria-label={`编辑第 ${i + 1} 条文字`}
              value={text(i)}
              disabled={busy || skip.has(i)}
              rows={Math.min(7, Math.ceil(text(i).length / 60) + 1)}
              maxLength={1000000}
              onChange={(e) => setEdited({ ...edited, [i]: e.target.value })}
            />
          </div>
        ))}
      </div>
      <Pages total={shown.length} step={step} offset={offset} change={setOffset} />
      <div className="dialog-actions">
        <button className="secondary-action" onClick={cancel} disabled={busy}>
          返回
        </button>
        <button className="primary-action" disabled={busy || !picked.length} onClick={preview}>
          预览所选文字
        </button>
      </div>
    </>
  );
}
