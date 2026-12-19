import { useRef, useState } from "react";
import { Archive, LoaderCircle } from "lucide-react";
import { workspaceApi } from "../../api";
import { Modal, Pages, SearchBox, Status } from "./Shared";
import { dateLabel } from "./types";
import { useAction, useWorkspace } from "./Workspace";
import { TranscriptReview, parseTranscriptFile } from "./TranscriptReview";
import type { Transcript } from "./transcript";

type PreviewRow = {
  index: number;
  title: string;
  platform: string;
  count: number;
  started: string | null;
  duplicate: boolean;
};
type ImportPlan = { stamp: string; items: PreviewRow[] };
const pageSize = 8;

export function ImportHistory() {
  const { open, refresh, navigate, notify, focusHistory, server } = useWorkspace();
  const picker = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File>();
  const [transcript, review] = useState<Transcript>();
  const [plan, setPlan] = useState<ImportPlan>();
  const [selection, setSelection] = useState(new Set<number>());
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const action = useAction();
  const rows = plan?.items ?? [];
  const available = rows.filter((r) => !r.duplicate);
  const matches = rows.filter((r) =>
    (r.title + " " + r.platform + " " + (r.started ?? "")).toLowerCase().includes(query.trim().toLowerCase()),
  );
  const eligible = matches.filter((r) => !r.duplicate);
  const selectedMessages = rows.reduce((total, r) => (selection.has(r.index) ? total + r.count : total), 0);

  function choose(next?: File) {
    setFile(undefined);
    setPlan(undefined);
    setQuery("");
    setOffset(0);
    setSelection(new Set());
    action.setError("");
    if (!next) return;
    if (next.size > 64 * 1024 * 1024) {
      action.setError("文件超过 64 MiB，请分批导入。");
      return;
    }
    void action.run(async () => {
      if (next.name.toLowerCase().endsWith(".jsonl")) {
        review(await parseTranscriptFile(next));
        return;
      }
      const body = new FormData();
      body.append("file", next);
      const preview = await workspaceApi<ImportPlan>("history/preview", "POST", body);
      const choices = preview.items.filter((r) => !r.duplicate);
      if (choices.length === 1) setSelection(new Set([choices[0].index]));
      setFile(next);
      review(undefined);
      setPlan(preview);
    });
  }
  function submit() {
    if (!file || !plan || !selection.size) return;
    void action.run(async () => {
      const body = new FormData();
      body.append("file", file);
      body.append("stamp", plan.stamp);
      body.append("selection", JSON.stringify(Array.from(selection).sort((a, b) => a - b)));
      const result = await workspaceApi<{ created: string[] }>("history/import/selected", "POST", body);
      refresh();
      focusHistory({ id: result.created.at(-1) ?? "", query: "", imported: true });
      navigate("history");
      notify(`已导入 ${result.created.length} 条对话，共 ${selectedMessages} 条消息`);
    });
  }
  if (transcript)
    return (
      <Modal title="检查导入文字" wide busy={action.busy} close={() => open(null)}>
        <div className="work-form">
          <Status error={action.error} />
          <TranscriptReview
            server={server}
            data={transcript}
            busy={action.busy}
            proceed={choose}
            cancel={() => {
              review(undefined);
              choose();
            }}
          />
        </div>
      </Modal>
    );
  return (
    <Modal title="导入对话历史" wide={!!plan} busy={action.busy} close={() => open(null)}>
      <div className="work-form">
        {!plan && (
          <p>
            选择 ChatGPT、Claude 或本应用导出的对话。也支持检查 Codex、Claude Code 的单会话
            JSONL。确认后才写入归档。
          </p>
        )}
        <div className={plan ? "archive-change" : "import-file"}>
          <button
            type="button"
            className={plan ? "text-link" : "secondary-action"}
            disabled={action.busy}
            onClick={() => picker.current?.click()}
          >
            {plan ? "重新选择文件" : "选择 ZIP、JSON 或 JSONL"}
          </button>
          <input
            ref={picker}
            hidden
            type="file"
            accept=".json,.zip,.jsonl"
            disabled={action.busy}
            onChange={(e) => {
              const selected = e.target.files?.[0];
              e.target.value = "";
              if (selected) choose(selected);
            }}
          />
        </div>
        {!plan && (
          <p className="muted">
            JSONL 先在浏览器检查文字，ZIP 和 JSON {server ? "直接上传到当前服务器预览" : "直接交给本地后端预览"}。ZIP 根目录需包含
            conversations.json。只导入当前分支中用户和助手的可见文本，跳过系统消息与附件。每批最大 64
            MiB，最多 5000 条对话、5 万条消息。
          </p>
        )}
        {action.busy && !plan && (
          <p role="status" className="busy-line">
            <LoaderCircle className="spin" size={16} />
            正在读取对话列表…
          </p>
        )}
        {plan && (
          <>
            <div className="archive-stats">
              <strong>
                <Archive size={16} />
                {file?.name}
              </strong>
              <span>
                共 {rows.length} 条 · 可导入 {available.length} 条 · 重复 {rows.length - available.length} 条
              </span>
            </div>
            {available.length > 0 ? (
              <>
                {rows.length > 1 && (
                  <>
                    <SearchBox
                      label="筛选标题、平台或日期"
                      value={query}
                      change={(v) => {
                        setOffset(0);
                        setQuery(v);
                      }}
                    />
                    <div className="row-actions">
                      <button
                        className="filter-chip"
                        disabled={action.busy || !eligible.length}
                        onClick={() => {
                          setSelection(new Set([...selection, ...eligible.map((r) => r.index)]));
                        }}
                      >
                        {query.trim() ? "全选匹配项" : "全选可导入对话"} · {eligible.length}
                      </button>
                      <button
                        className="text-link"
                        disabled={action.busy || !selection.size}
                        onClick={() => setSelection(new Set())}
                      >
                        清空已选
                      </button>
                    </div>
                  </>
                )}
                <div className="archive-list">
                  {!matches.length && <p className="muted">没有匹配的对话</p>}
                  {matches.slice(offset, offset + pageSize).map((row) => (
                    <label key={row.index} className="check-option" data-duplicate={row.duplicate}>
                      <input
                        type="checkbox"
                        disabled={action.busy || row.duplicate}
                        checked={selection.has(row.index)}
                        onChange={(e) => {
                          const next = new Set(selection);
                          if (e.target.checked) next.add(row.index);
                          else next.delete(row.index);
                          setSelection(next);
                        }}
                      />
                      <span>
                        {row.title}
                        <small>
                          {row.platform} · {row.count} 条消息{row.started && " · " + dateLabel(row.started)}
                          {row.duplicate && " · 已跳过重复项"}
                        </small>
                      </span>
                    </label>
                  ))}
                </div>
                <Pages total={matches.length} offset={offset} step={pageSize} change={setOffset} />
              </>
            ) : (
              <p role="status">文件中的对话已有归档，无需重复导入。</p>
            )}
            <p className="muted">
              续聊会生成独立副本。默认可检索本对话的早期原文和附件，不读取资料库，不生成摘要。
            </p>
          </>
        )}
        <Status error={action.error} />
        <div className="dialog-actions">
          {plan && !!available.length && (
            <span className="archive-count muted" role="status">
              已选 {selection.size} 条对话 · {selectedMessages} 条消息
            </span>
          )}
          <button className="secondary-action" onClick={() => open(null)} disabled={action.busy}>
            {plan && !available.length ? "完成" : "取消"}
          </button>
          {(!plan || !!available.length) && (
            <button className="primary-action" onClick={submit} disabled={!selection.size || action.busy}>
              {action.busy && plan ? "正在导入…" : "导入对话"}
            </button>
          )}
        </div>
      </div>
    </Modal>
  );
}
