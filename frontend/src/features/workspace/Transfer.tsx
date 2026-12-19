import { useEffect, useRef, useState } from "react";
import { ArchiveRestore, Database, Download, FileCheck2, Upload } from "lucide-react";
import { workspaceApi } from "../../api";
import { downloadText, Status } from "./Shared";
import { useAction, useWorkspace } from "./Workspace";

type Report = {
  spaces: string[];
  reused: string[];
  titles: string[];
  renamed: string[];
  skipped: string[];
  available_links?: string[];
  documents: number;
  episodes: number;
  detached: number;
  versions: number;
  presets: string[];
  traits: string[];
  skipped_traits: number;
  skipped_presets: number;
  stamp: string;
};

function Breakdown({ label, entries }: { label: string; entries: string[] }) {
  if (!entries.length) return null;
  return (
    <details>
      <summary>
        {label} · {entries.length}
      </summary>
      <ul>
        {entries.map((e, i) => (
          <li key={i}>{e}</li>
        ))}
      </ul>
    </details>
  );
}

function Preview({ report, restored }: { report: Report; restored: boolean }) {
  const { server } = useWorkspace();
  return (
    <>
      <strong role="status">
        <FileCheck2 size={17} /> {restored ? "迁入完成" : "迁入预览"} · {report.documents} 份文档 ·{" "}
        {report.episodes} 条片段 · 共 {report.versions} 个版本
      </strong>
      <Breakdown label="新增空间" entries={report.spaces} />
      <Breakdown label="沿用相同空间" entries={report.reused} />
      <Breakdown label="新增资料" entries={report.titles} />
      <Breakdown label="同名改名" entries={report.renamed} />
      <Breakdown label={server ? "保留服务器已有资料" : "保留本机已有资料"} entries={report.skipped} />
      <Breakdown label="新增画像或应用" entries={report.presets} />
      <Breakdown label="新增特征（默认关闭）" entries={report.traits} />
      {report.detached > 0 && <p>{report.detached} 条对话片段会独立保存，无法跳转回原始对话。</p>}
      {!!report.skipped_presets && <p>跳过 {report.skipped_presets} 个已有画像或应用。</p>}
      {!!report.skipped_traits && <p>跳过 {report.skipped_traits} 条重复或超出容量的全局特征。</p>}
    </>
  );
}

export function Transfer() {
  const { spaces, refresh, navigate, server } = useWorkspace();
  const [scope, setScope] = useState("");
  const [profiles, setProfiles] = useState(false);
  const [file, setFile] = useState<File>();
  const [plan, setPlan] = useState<Report>();
  const [restored, setRestored] = useState(false);
  const [restoreLinks, setRestoreLinks] = useState(false);
  const links = plan?.available_links ?? [];
  const input = useRef<HTMLInputElement>(null);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  const { run, busy, error, setError } = useAction();
  const [progress, setProgress] = useState("");
  const changed =
    plan &&
    !!(
      plan.versions ||
      plan.spaces.length ||
      plan.presets.length ||
      plan.traits.length ||
      (restoreLinks && links.length)
    );
  function download() {
    run(async () => {
      setProgress(server ? "正在整理服务器资料与历史版本…" : "正在整理本机资料与历史版本…");
      const params = new URLSearchParams({ profiles: String(profiles) });
      if (scope) params.set("space_id", scope);
      const owner = new AbortController();
      controller.current = owner;
      const data = await workspaceApi<unknown>("transfer/export?" + params, "GET", undefined, owner.signal);
      if (!owner.signal.aborted)
        downloadText(
          "AgentDemo.memory-" + new Date().toISOString().slice(0, 10) + ".json",
          JSON.stringify(data),
          "application/json",
        );
    });
  }
  function preview(selected: File) {
    setFile(selected);
    setRestored(false);
    setRestoreLinks(false);
    setPlan(undefined);
    run(async () => {
      if (selected.size > 64 * 1024 * 1024) throw new Error("单份文件不能超过 64 MiB");
      setProgress("正在检查资料、来源与同名冲突…");
      const form = new FormData();
      form.append("file", selected);
      setPlan(await workspaceApi<Report>("transfer/preview", "POST", form));
    });
  }
  function restore() {
    if (!file || !plan || !changed || restored) return;
    run(async () => {
      setProgress(`正在迁入资料并重建${server ? "服务器" : "本机"}索引，请稍候…`);
      const form = new FormData();
      form.append("file", file);
      form.append("stamp", plan.stamp);
      if (restoreLinks && links.length) form.append("restore_links", "true");
      setPlan(await workspaceApi<Report>("transfer/import", "POST", form));
      setRestored(true);
      setFile(undefined);
      refresh();
    });
  }
  return (
    <section className="transfer">
      <h3>
        <Database size={18} />
        {server ? "工作区数据迁移" : "本机数据迁移"}
      </h3>
      <p>
        导出资料正文、全部版本、标签和空间归属。文件为<strong>未加密的 JSON 明文</strong>
        ，请妥善保管。原始附件、密钥配置、对话记录、任务和工具审批不随文件迁移。可在对话历史单独导出会话。
      </p>
      <div className="transfer-options">
        <select
          aria-label="导出范围"
          value={scope}
          disabled={busy}
          onChange={(e) => setScope(e.target.value)}
        >
          <option value="">整个资料库</option>
          {spaces.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
        <label>
          <input
            type="checkbox"
            disabled={busy}
            checked={profiles}
            onChange={(e) => setProfiles(e.target.checked)}
          />
          附带所有画像、全局特征与应用
        </label>
        <button
          className="secondary-action"
          disabled={busy || (!!scope && !spaces.some((s) => s.id === scope))}
          onClick={download}
        >
          <Download size={16} />
          导出明文文件
        </button>
      </div>
      {scope && <p>仅包含此空间及其资料，其他空间的归属关系不会导出。</p>}
      <p>
        {server && "选中文件后会立即上传到当前服务器预览，确认后才迁入。"}
        只迁入可信文件。迁入会追加新内容，跳过相同记录和目录路径。画像和应用需手动选择，当前偏好保持不变。迁入的资料可用于通用检索。
      </p>
      <input
        ref={input}
        type="file"
        hidden
        accept=".json,application/json"
        onChange={(e) => {
          const next = e.target.files?.[0];
          e.target.value = "";
          if (next) preview(next);
        }}
      />
      <div className="transfer-options">
        <button className="secondary-action" disabled={busy} onClick={() => input.current?.click()}>
          <Upload size={16} />
          选择迁移文件
        </button>
        {file && <span>{file.name}</span>}
        {file && error && (
          <button className="text-link" disabled={busy} onClick={() => preview(file)}>
            重新预览
          </button>
        )}
      </div>
      <Status error={error} />
      {busy && <p role="status">{progress}</p>}
      {plan && (
        <div className="transfer-preview">
          <Preview report={plan} restored={restored} />
          {links.length > 0 && (
            <>
              <Breakdown
                label={
                  restored ? (restoreLinks ? "已补齐的空间归属" : "未补齐的空间归属") : "可补齐的空间归属"
                }
                entries={links}
              />
              {!restored && (
                <>
                  <p>
                    分批导入的同一份资料可以加入其他空间。请先核对上方清单。补齐后，这些空间的提问也可以检索到它。现有归属与手动排除保持不变。
                  </p>
                  <div className="transfer-options">
                    <label>
                      <input
                        type="checkbox"
                        checked={restoreLinks}
                        disabled={busy}
                        onChange={(e) => setRestoreLinks(e.target.checked)}
                      />
                      补齐这 {links.length} 条空间归属
                    </label>
                  </div>
                </>
              )}
            </>
          )}
          <div className="transfer-options">
            {restored ? (
              <button className="text-link" onClick={() => navigate("library")}>
                查看资料库
              </button>
            ) : changed ? (
              <button className="primary-action" disabled={busy} onClick={restore}>
                <ArchiveRestore size={16} />
                确认迁入
              </button>
            ) : (
              <span>{links.length ? "仅有可选的空间归属" : "没有需要新增的内容"}</span>
            )}
            <button
              className="text-link"
              disabled={busy}
              onClick={() => {
                setPlan(undefined);
                setFile(undefined);
                setError("");
              }}
            >
              {restored ? "关闭" : "取消迁入"}
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
