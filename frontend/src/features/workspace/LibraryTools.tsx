import { ContextExport } from "./ContextExport";
import { useState } from "react";
import { ChevronRight, Folder, FolderOpen, Tags, Trash2 } from "lucide-react";
import { workspaceApi } from "../../api";
import { Modal, Status } from "./Shared";
import { splitTags } from "./types";
import { useWorkspace, useAction } from "./Workspace";

export type Facets = { folders: Record<string, number>; tags: Record<string, number> };

export function FolderPath({
  path,
  folders,
  go,
}: {
  path: string;
  folders?: Record<string, number>;
  go: (path: string) => void;
}) {
  const segments = path ? path.split("/") : [];
  const entries = Object.entries(folders ?? {});
  if (!path && !entries.length) return null;
  return (
    <nav className="folder-path" aria-label="目录导航">
      {!!path && (
        <div className="folder-trail">
          <button className="text-link" onClick={() => go("")}>
            <FolderOpen size={16} />
            全部目录
          </button>
          {segments.map((name, i) => (
            <span key={i}>
              <ChevronRight size={14} />
              <button
                className="text-link"
                aria-current={i === segments.length - 1 ? "location" : undefined}
                onClick={() => go(segments.slice(0, i + 1).join("/"))}
              >
                {name}
              </button>
            </span>
          ))}
        </div>
      )}
      {!!entries.length && (
        <div className="folder-options">
          {entries.map(([name, count]) => (
            <button key={name} title={name} onClick={() => go(path ? path + "/" + name : name)}>
              <Folder size={16} /> <span>{name}</span> <small>{count}</small>
            </button>
          ))}
        </div>
      )}
    </nav>
  );
}

export function ManageSelection({
  ids,
  clear,
  disabled,
}: {
  ids: string[];
  clear: () => void;
  disabled: boolean;
}) {
  const [mode, setMode] = useState<"tags" | "delete" | null>(null);
  const [tags, setTags] = useState("");
  const [remove, setRemove] = useState(false);
  const action = useAction();
  const { refresh, notify } = useWorkspace();
  const close = () => {
    setMode(null);
    setTags("");
    setRemove(false);
    action.setError("");
  };
  const words = splitTags(tags);
  return (
    <>
      <ContextExport ids={ids} disabled={disabled} />
      <button disabled={disabled} className="text-link" onClick={() => setMode("tags")}>
        <Tags size={15} /> 标签
      </button>
      <button disabled={disabled} className="text-link destructive" onClick={() => setMode("delete")}>
        <Trash2 size={15} /> 删除
      </button>
      {mode && (
        <Modal
          title={mode === "delete" ? `删除 ${ids.length} 项资料` : `修改 ${ids.length} 项资料的标签`}
          busy={action.busy}
          close={close}
        >
          <form
            className="work-form"
            onSubmit={(event) => {
              event.preventDefault();
              void action.run(async () => {
                await workspaceApi("batch", "POST", {
                  action: mode === "delete" ? "delete" : remove ? "remove_tags" : "add_tags",
                  item_ids: ids,
                  tags: mode === "delete" ? [] : words,
                });
                notify(mode === "delete" ? `已删除 ${ids.length} 项资料` : "已更新标签和空间归属");
                close();
                clear();
                refresh();
              });
            }}
          >
            {mode === "delete" ? (
              <p className="muted">
                将永久删除所选资料的全部版本、索引和空间关联。本机原文件、来源对话和已保存的回答仍会保留。
              </p>
            ) : (
              <>
                <div className="chip-group">
                  <button
                    type="button"
                    className="filter-chip"
                    aria-pressed={!remove}
                    onClick={() => setRemove(false)}
                  >
                    添加标签
                  </button>
                  <button
                    type="button"
                    className="filter-chip"
                    aria-pressed={remove}
                    onClick={() => setRemove(true)}
                  >
                    移除标签
                  </button>
                </div>
                <label>
                  标签名称
                  <input
                    value={tags}
                    placeholder="用逗号分隔"
                    required
                    onChange={(e) => setTags(e.target.value)}
                  />
                </label>
                <p className="muted">
                  每份资料最多 20 个标签。修改后会重新匹配项目空间，已手动排除的空间保持不变。
                </p>
              </>
            )}
            <Status error={action.error} />
            <div className="dialog-actions">
              <button type="button" disabled={action.busy} className="secondary-action" onClick={close}>
                取消
              </button>
              <button
                disabled={action.busy || (mode === "tags" && !words.length)}
                className={mode === "delete" ? "danger-action" : "primary-action"}
              >
                {mode === "delete" ? "永久删除" : "保存修改"}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}
