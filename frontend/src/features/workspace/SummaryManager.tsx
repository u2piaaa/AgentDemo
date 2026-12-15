import { useEffect, useState } from "react";
import { NotebookText, Pencil, RefreshCw, ShieldOff, Trash2 } from "lucide-react";
import { changeSummary, getSummaries, type ConversationSummary } from "../../api";
import { Empty, Modal, Status } from "./Shared";
import { dateLabel, errorText } from "./types";
import { useAction, useWorkspace } from "./Workspace";

type Mode = "edit" | "disable" | "delete";
const labels = { edit: "保存纠正", disable: "确认停用", delete: "确认删除" };

export function SummaryManager({ id }: { id: string }) {
  const { open, notify } = useWorkspace();
  const [rows, setRows] = useState<ConversationSummary[]>();
  const [reload, setReload] = useState(0);
  const [target, setTarget] = useState<{ row: ConversationSummary; mode: Mode }>();
  const [body, setBody] = useState("");
  const { busy, error, run, setError } = useAction();
  useEffect(() => {
    const controller = new AbortController();
    getSummaries(id, controller.signal)
      .then((items) => {
        if (!controller.signal.aborted) setRows(items);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(errorText(e));
      });
    return () => controller.abort();
  }, [id, reload, setError]);
  function refresh() {
    setRows(undefined);
    setError("");
    setTarget(undefined);
    setReload((n) => n + 1);
  }
  function select(row: ConversationSummary, mode: Mode) {
    setTarget({ row, mode });
    setBody(row.summary);
    setError("");
  }
  function commit() {
    if (!target) return;
    run(async () => {
      await changeSummary(target.row, target.mode, body.trim());
      notify({ edit: "已纠正摘要", disable: "此摘要已停用", delete: "已删除摘要" }[target.mode]);
      refresh();
    });
  }
  return (
    <Modal busy={busy} wide title="会话摘要" close={() => open(null)}>
      <div className="work-form summary-review">
        <p className="muted">
          这里仅显示这段对话的自动摘要。纠正会影响后续使用，模型可能依据新消息继续更新。停用或删除不会改写既有消息，也不影响已另存的片段。
        </p>
        <div className="row-actions">
          <button
            type="button"
            className="text-link"
            disabled={busy || (!!target && !error)}
            onClick={refresh}
          >
            <RefreshCw size={15} />
            {target && error ? "放弃修改并重新加载" : "重新加载摘要"}
          </button>
        </div>
        <Status loading={!rows} error={error} />
        {rows && !rows.length && (
          <Empty icon={NotebookText} title="还没有会话摘要">
            <p>对话较长且启用了摘要后，模型会尝试整理较早的消息。</p>
          </Empty>
        )}
        {rows
          ?.filter((row) => !target || target.row.id === row.id)
          .map((row) => (
            <section key={row.id} className="summary-row">
              <div className="section-heading">
                <strong>{row.disabled ? "已停用" : "生效中"}</strong>
                <small>更新于 {dateLabel(row.updated_at)}</small>
              </div>
              {target?.mode === "edit" ? (
                <label>
                  纠正摘要
                  <textarea
                    aria-label="纠正摘要"
                    rows={8}
                    maxLength={8000}
                    value={body}
                    onChange={(e) => setBody(e.target.value)}
                  />
                </label>
              ) : (
                <pre className="document-text" tabIndex={0} role="region" aria-label="会话摘要原文">
                  {row.summary}
                </pre>
              )}
              {!target ? (
                <div className="row-actions">
                  {!row.disabled && (
                    <>
                      <button className="secondary-action" type="button" onClick={() => select(row, "edit")}>
                        <Pencil size={15} />
                        纠正
                      </button>
                      <button
                        className="secondary-action"
                        type="button"
                        onClick={() => select(row, "disable")}
                      >
                        <ShieldOff size={15} />
                        停用
                      </button>
                    </>
                  )}
                  <button
                    className="text-link destructive"
                    type="button"
                    onClick={() => select(row, "delete")}
                  >
                    <Trash2 size={15} />
                    删除摘要
                  </button>
                </div>
              ) : (
                <>
                  {target.mode !== "edit" && (
                    <p>
                      {target.mode === "disable"
                        ? "停用后仍可在此查看，不能重新启用本条摘要。"
                        : "此摘要将被永久删除。"}
                      后续新消息仍可能生成其他摘要。
                    </p>
                  )}
                  <div className="dialog-actions">
                    <button
                      type="button"
                      className="secondary-action"
                      disabled={busy}
                      onClick={() => {
                        setError("");
                        setTarget(undefined);
                      }}
                    >
                      取消
                    </button>
                    <button
                      type="button"
                      className={target.mode === "delete" ? "danger-action" : "primary-action"}
                      disabled={
                        busy || (target.mode === "edit" && (!body.trim() || body.trim() === row.summary))
                      }
                      onClick={commit}
                    >
                      {labels[target.mode]}
                    </button>
                  </div>
                </>
              )}
            </section>
          ))}
      </div>
    </Modal>
  );
}
