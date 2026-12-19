import { useRef, useState } from "react";
import { Check, Copy, Download, FileOutput } from "lucide-react";
import { workspaceApi } from "../../api";
import { useAction, useWorkspace } from "./Workspace";
import { downloadText, Modal, Status } from "./Shared";
import { contextMarkdown, type ContextPassage } from "./contextMarkdown";

export function ContextExport({ ids, disabled }: { ids: string[]; disabled: boolean }) {
  const [visible, show] = useState(false);
  return (
    <>
      <button
        className="text-link"
        disabled={disabled || ids.length > 8}
        onClick={() => show(true)}
        title="从最多 8 份资料中提取可编辑的原文"
      >
        <FileOutput size={15} />
        导出上下文
      </button>
      {visible && <ContextEditor ids={ids} close={() => show(false)} />}
    </>
  );
}

function ContextEditor({ ids, close }: { ids: string[]; close: () => void }) {
  const { server } = useWorkspace();
  const action = useAction();
  const [filter, search] = useState("");
  const [first, original] = useState(false);
  const [anonymous, hide] = useState(false);
  const [draft, write] = useState<string>();
  const [copied, mark] = useState(false);
  const editor = useRef<HTMLTextAreaElement>(null);
  function extract() {
    void action.run(async () => {
      const items = await workspaceApi<ContextPassage[]>("passages", "POST", {
        item_ids: ids,
        edition: first ? "first" : "current",
        query: filter.trim(),
      });
      mark(false);
      write(contextMarkdown(items, !anonymous));
    });
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(draft!);
      action.setError("");
      mark(true);
    } catch {
      editor.current?.focus();
      editor.current?.select();
      action.setError("浏览器未允许复制。已选中正文，请手动复制或下载文件。");
    }
  }
  return (
    <Modal title="导出上下文" wide={draft !== undefined} busy={action.busy} close={close}>
      <form
        className="work-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (draft === undefined) extract();
        }}
      >
        {draft === undefined ? (
          <>
            <p>
              从所选 {ids.length}{" "}
              份资料中各取一段。用关键词或问题在{server ? "服务器" : "本地"}查找，可用中文查询已选的英文资料。留空或未命中时取开头。问题不会写入导出文本。
            </p>
            <label>
              检索关键词
              <input
                data-focus
                placeholder="例如 验收日期、交付范围"
                value={filter}
                maxLength={512}
                onChange={(e) => search(e.target.value)}
                disabled={action.busy}
              />
            </label>
            <div>
              <label className="check-option">
                <input
                  type="checkbox"
                  checked={first}
                  onChange={(e) => original(e.target.checked)}
                  disabled={action.busy}
                />
                提取初版，默认使用当前版本
              </label>
              <label className="check-option">
                <input
                  type="checkbox"
                  checked={anonymous}
                  onChange={(e) => hide(e.target.checked)}
                  disabled={action.busy}
                />
                隐藏资料标题
              </label>
            </div>
            <p className="muted">{server ? "检索请求会发送到当前服务器" : "只在本机检索和预览"}，不调用远程模型。不会额外附加路径、对话、画像或工具记录。</p>
            <Status error={action.error} />
            <div className="dialog-actions">
              <button type="button" className="secondary-action" disabled={action.busy} onClick={close}>
                取消
              </button>
              <button className="primary-action" disabled={action.busy}>
                {action.busy ? "提取中…" : "生成预览"}
              </button>
            </div>
          </>
        ) : (
          <>
            <label>
              导出文字 · 可编辑
              <textarea
                ref={editor}
                className="context-editor"
                rows={15}
                value={draft}
                onChange={(e) => {
                  write(e.target.value);
                  mark(false);
                }}
                spellCheck={false}
              />
            </label>
            <p className="muted">
              共 {Array.from(draft).length}{" "}
              字符。请移除敏感内容，核对来源与版本。只复制或下载上方文字，修改不影响资料库。
            </p>
            <Status error={action.error} />
            <div className="dialog-actions">
              <button
                type="button"
                className="text-link"
                onClick={() => {
                  write(undefined);
                  action.setError("");
                }}
              >
                重新提取
              </button>
              <button
                type="button"
                className="secondary-action"
                disabled={!draft.trim()}
                onClick={() => downloadText("AgentDemo-context.md", draft, "text/markdown")}
              >
                <Download size={15} />
                下载 Markdown
              </button>
              <button
                type="button"
                className="primary-action"
                disabled={!draft.trim()}
                onClick={() => void copy()}
              >
                {copied ? (
                  <>
                    <Check size={15} />
                    已复制
                  </>
                ) : (
                  <>
                    <Copy size={15} />
                    复制文字
                  </>
                )}
              </button>
            </div>
          </>
        )}
      </form>
    </Modal>
  );
}
