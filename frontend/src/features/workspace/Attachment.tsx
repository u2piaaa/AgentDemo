import { useState } from "react";
import { Download, NotebookPen, Trash2 } from "lucide-react";
import { workspaceApi } from "../../api";
import { Modal, Status, downloadText } from "./Shared";
import { DocumentReader } from "./DocumentReader";
import { useAction, useResource, useWorkspace } from "./Workspace";
import type { Sheet } from "./types";

type Preview = { title: string; content: string; contiguous: boolean };
type AttachmentSheet = Extract<Sheet, { type: "attachment" }>;

export function Attachment({ sheet }: { sheet: AttachmentSheet }) {
  const { open, notify, detach } = useWorkspace();
  const [query, setQuery] = useState("");
  const [confirm, setConfirm] = useState(false);
  const action = useAction();
  const path = `attachments/${sheet.id}?conversation_id=${sheet.conversationId}`;
  const { data, loading, error } = useResource<Preview>(path);
  function remove() {
    void action.run(async () => {
      await workspaceApi(path, "DELETE");
      detach(sheet.id);
      open(null);
      notify("已移除对话附件和对应索引");
    });
  }
  return (
    <Modal
      title={confirm ? "移除对话附件" : "对话附件"}
      wide={!confirm}
      busy={action.busy}
      close={() => open(null)}
    >
      <div className="work-form">
        <Status loading={loading} error={action.error || error} />
        {data && (
          <>
            <strong className="attachment-name">{data.title}</strong>
            {confirm ? (
              <>
                <p>
                  将删除这份附件和检索索引。原文件、已保存的回答与引用、另存的资料仍会保留。需要这份资料的待审批操作可能失效。
                </p>
                <div className="dialog-actions">
                  <button
                    className="secondary-action"
                    onClick={() => setConfirm(false)}
                    disabled={action.busy}
                  >
                    取消
                  </button>
                  <button className="danger-action" onClick={remove} disabled={action.busy}>
                    确认移除
                  </button>
                </div>
              </>
            ) : (
              <>
                <p className="muted">
                  {data.contiguous
                    ? "以下是本对话中可检索的附件文字。"
                    : "旧附件缺少完整定位信息，按索引段展示，相邻段落可能重叠。"}{" "}
                  另存为笔记后可编辑内容、分配空间，保存的副本独立于原对话。
                </p>
                <DocumentReader
                  sheet={data.contiguous ? sheet : {}}
                  text={data.content}
                  query={query}
                  update={setQuery}
                />
                <div className="dialog-actions">
                  <button className="text-link destructive" onClick={() => setConfirm(true)}>
                    <Trash2 size={16} />
                    移除附件
                  </button>
                  <button
                    className="secondary-action"
                    onClick={() => downloadText(data.title + ".txt", data.content)}
                  >
                    <Download size={16} />
                    导出文字
                  </button>
                  <button
                    className="primary-action"
                    onClick={() =>
                      open({ type: "add", mode: "note", title: data.title, content: data.content })
                    }
                  >
                    <NotebookPen size={16} />
                    另存为笔记
                  </button>
                </div>
              </>
            )}
          </>
        )}
        {error && (
          <div className="dialog-actions">
            <button className="secondary-action" onClick={() => open(null)}>
              返回对话
            </button>
          </div>
        )}
      </div>
    </Modal>
  );
}
