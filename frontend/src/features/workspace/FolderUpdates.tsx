import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { FolderSync, LoaderCircle, Pause, Play, RefreshCw, X } from "lucide-react";
import { type Source, listDirectory, pickDirectory, supportsTracking } from "./folderFiles";
import { useWorkspace } from "./Workspace";
import { Modal, Pages, SearchBox, SpaceChecks, Status } from "./Shared";
import { errorText, toggle } from "./types";

export function TrackingButton({ ids }: { ids: string[] }) {
  const { open, tracker } = useWorkspace();
  const { rows, paused, checking } = useSyncExternalStore(tracker.subscribe, tracker.snapshot);
  if (!rows.length && !supportsTracking()) return null;
  const attention = rows.filter((row) => row.state === "failed" || row.state === "conflict").length;
  const title = !rows.length
    ? "跟踪文件更新"
    : checking
      ? "正在检查文件"
      : paused
        ? "跟踪暂停"
        : attention
          ? `${attention} 份待处理`
          : `跟踪中 · ${rows.length} 份`;
  return (
    <button className="secondary-action" onClick={() => open({ type: "folder", ids })}>
      <FolderSync size={16} />
      {title}
    </button>
  );
}

const step = 10;
export function FolderUpdates({ ids }: { ids: string[] }) {
  const { open, tracker, refresh, server } = useWorkspace();
  const { rows, paused, checked, checking } = useSyncExternalStore(tracker.subscribe, tracker.snapshot);
  const [spaces, setSpaces] = useState(ids);
  const [files, setFiles] = useState<Source[]>([]);
  const [selection, setSelection] = useState<string[]>([]);
  const [skipped, setSkipped] = useState(0);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState(false);
  const selectionController = useRef<AbortController | null>(null);
  useEffect(() => () => selectionController.current?.abort(), []);
  const active = rows.length > 0;
  const matches = (f: Source) => f.path.toLowerCase().includes(query.trim().toLowerCase());
  const visible = files.filter(matches);
  const chosen = rows.filter(matches);
  const count = active ? chosen.length : visible.length;
  const page = visible.slice(offset, offset + step);
  function reset() {
    setFiles([]);
    setSelection([]);
    setOffset(0);
    setQuery("");
    setError("");
    setSkipped(0);
  }
  async function pick() {
    const controller = new AbortController();
    selectionController.current = controller;
    setBusy(true);
    setError("");
    try {
      const root = await pickDirectory();
      controller.signal.throwIfAborted();
      const { files, skipped } = await listDirectory(root, controller.signal);
      if (controller.signal.aborted) return;
      reset();
      setFiles(files);
      setSkipped(skipped);
      if (!files.length) setError("没有符合条件的文件。可换一个目录，或从资料库单独导入。");
    } catch (e) {
      if (controller.signal.aborted || (e instanceof DOMException && e.name === "AbortError")) return;
      setError(e instanceof DOMException ? "读取失败，请检查浏览器的目录访问权限。" : errorText(e));
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  function begin() {
    const picked = new Set(selection);
    const approved = files.filter((f) => picked.has(f.path));
    reset();
    void tracker.start(approved, spaces);
  }
  return (
    <Modal
      title={active ? "文件更新" : "跟踪文件更新"}
      wide={!!files.length || active}
      close={() => open(null)}
    >
      <div className="work-form">
        {active ? (
          <>
            <div className="tracker-head">
              <strong>
                {checking ? "正在检查文件…" : paused ? "检查已暂停" : "正在跟踪"} · {rows.length} 份
              </strong>
              {checked && <span className="muted">最近检查 {checked.toLocaleTimeString("zh-CN")}</span>}
            </div>
            <div className="row-actions">
              <button className="secondary-action" disabled={checking} onClick={() => void tracker.check()}>
                <RefreshCw size={15} />
                立即检查
              </button>
              <button className="secondary-action" disabled={checking} onClick={() => tracker.pause()}>
                {paused ? <Play size={15} /> : <Pause size={15} />}
                {paused ? "继续跟踪" : "暂停跟踪"}
              </button>
            </div>
          </>
        ) : (
          <>
            <p>只读访问一个文件夹，选择要持续更新的资料。无需把完整目录交给后端，未选文件不会读取正文。</p>
            <div className="row-actions">
              <button type="button" className="secondary-action" disabled={busy} onClick={() => void pick()}>
                {busy ? <LoaderCircle size={16} className="spin" /> : <FolderSync size={16} />}
                {busy ? "正在列出文件…" : files.length ? "重新选目录" : "选择本机目录"}
              </button>
              {files.length > 0 && (
                <span className="muted">
                  可选 {files.length} 份 · 已选 {selection.length} 份
                </span>
              )}
            </div>
            {skipped > 0 && (
              <p className="muted">已跳过 {skipped} 个文件或目录，包括隐藏、含敏感名称或不支持的项目。</p>
            )}
            <Status error={error} />
          </>
        )}
        {(active || files.length > 0) && (
          <>
            <SearchBox
              label="筛选文件相对路径"
              value={query}
              change={(v) => {
                setQuery(v);
                setOffset(0);
              }}
            />
            {!count && <span className="muted">没有匹配的文件</span>}
            {active ? (
              <div className="tracker-list">
                {chosen.slice(offset, offset + step).map((row) => (
                  <div className="tracker-row" key={row.path}>
                    <span>
                      {row.path}
                      <small className={row.detail ? "inline-error" : "muted"}>
                        {row.state === "checking"
                          ? "正在核对…"
                          : row.state === "waiting"
                            ? "等待导入"
                            : (row.detail ?? `已同步 · v${row.version}`)}
                      </small>
                      {(row.state === "conflict" || row.state === "failed") && (
                        <button
                          className="text-link"
                          disabled={checking}
                          onClick={() => void tracker.check(true, row)}
                        >
                          {row.conflict ? `保留旧版，按文件保存为 v${row.conflict.version + 1}` : "重试此项"}
                        </button>
                      )}
                    </span>
                    <button
                      title="停止跟踪此文件"
                      aria-label={`停止跟踪 ${row.path}`}
                      disabled={checking}
                      className="icon-button"
                      onClick={() => {
                        tracker.forget(row);
                        if (count === 1 || offset === count - 1) reset();
                      }}
                    >
                      <X size={16} />
                    </button>
                  </div>
                ))}
              </div>
            ) : (
              <>
                <div className="row-actions">
                  <button
                    className="filter-chip"
                    disabled={!page.length}
                    onClick={() => setSelection([...new Set([...selection, ...page.map((f) => f.path)])])}
                  >
                    选择本页
                  </button>
                  <button className="text-link" disabled={!selection.length} onClick={() => setSelection([])}>
                    清空选择
                  </button>
                </div>
                <div className="archive-list">
                  {page.map((f) => (
                    <label key={f.path} className="check-option">
                      <input
                        type="checkbox"
                        checked={selection.includes(f.path)}
                        onChange={() => setSelection(toggle(selection, f.path))}
                      />
                      <span>{f.path}</span>
                    </label>
                  ))}
                </div>
                <SpaceChecks ids={spaces} change={setSpaces} />
              </>
            )}
            <Pages total={count} step={step} offset={offset} change={setOffset} />
          </>
        )}
        <p className="muted">
          {active ? "关闭此窗口可继续跟踪。" : server ? "请先排除敏感文件。选中的文件会立即上传到当前服务器。" : "请先排除敏感文件。选中的文件会立即导入本地资料库。"}
          当前页面可见时每分钟检查一次，{server ? "变更文件会自动上传到服务器，保留旧版并建立索引。" : "正文变化就保留旧版并建立本机索引。"}已有其他版本变动时暂停该文件，等待确认。
          不自动加入新文件，不删除缺失项。刷新页面或退出登录会停止跟踪，已入库的资料保留。
        </p>
        <div className="dialog-actions">
          {active && (
            <button
              className="text-link destructive"
              onClick={() => {
                tracker.stop();
                reset();
                refresh();
                open(null);
              }}
            >
              全部停止跟踪
            </button>
          )}
          <button className="secondary-action" onClick={() => open(null)}>
            {active ? "关闭" : "取消"}
          </button>
          {!active && (
            <button className="primary-action" disabled={!selection.length || busy} onClick={begin}>
              开始跟踪{selection.length ? ` ${selection.length} 份` : ""}
            </button>
          )}
        </div>
      </div>
    </Modal>
  );
}
