import { useEffect, useRef, useState } from "react";
import {
  ArrowUpRight,
  Bookmark,
  Check,
  Download,
  File,
  FileUp,
  FolderOpen,
  Globe2,
  LoaderCircle,
  MessageSquarePlus,
  NotebookPen,
  Pencil,
  RefreshCw,
  RotateCcw,
  Trash2,
  X,
} from "lucide-react";
import { workspaceApi, reindexDocument, RevisionRequired } from "../../api";
import { useAction, useResource, useWorkspace } from "./Workspace";
import {
  dateLabel,
  errorText,
  selectionOptions,
  splitTags,
  type Item,
  type ItemDetail,
  type Sheet,
} from "./types";
import { Modal, SpaceChecks, Status, downloadText } from "./Shared";

const accepted =
  ".txt,.md,.mdx,.markdown,.pdf,.docx,.json,.jsonl,.csv,.tsv,.log,.rst,.yaml,.yml,.xml,.tex,.toml,.py,.ts,.tsx,.js,.jsx,.sql,.java,.rs,.go,.css,.srt,.vtt";
type FileState = {
  file: File;
  state: "ready" | "reading" | "done" | "failed" | "changed";
  message: string;
  conflict?: RevisionRequired;
};
type AddSheet = Extract<Sheet, { type: "add" }>;
type DetailSheet = Extract<Sheet, { type: "detail" }>;

function FileQueue({
  ids,
  embed,
  locked,
  setLocked,
}: {
  ids: string[];
  embed: boolean;
  locked: boolean;
  setLocked: (v: boolean) => void;
}) {
  const { refresh, open, notify } = useWorkspace();
  const picker = useRef<HTMLInputElement>(null);
  const folder = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<FileState[]>([]);
  const [hint, setHint] = useState("");
  const [dragging, setDragging] = useState(false);
  const stop = useRef(false);
  const mounted = useRef(true);
  useEffect(() => {
    folder.current?.setAttribute("webkitdirectory", "");
    mounted.current = true;
    return () => {
      mounted.current = false;
      stop.current = true;
    };
  }, []);
  function add(input: FileList | null) {
    if (locked || !input) return;
    const chosen = Array.from(input).filter((f) => {
      if (!f.webkitRelativePath) return true;
      return (
        !f.webkitRelativePath
          .split("/")
          .some(
            (p) => p.startsWith(".") || ["node_modules", "dist", "__pycache__"].includes(p.toLowerCase()),
          ) &&
        !/^(?:credentials?|secrets?|service[-_]?account|mcp\.servers)(?:[-_.]|$)/i.test(f.name) &&
        accepted.split(",").includes("." + f.name.split(".").pop()?.toLowerCase())
      );
    });
    const skipped = input.length - chosen.length;
    setHint(skipped ? `已跳过 ${skipped} 个隐藏、可能含凭据或不支持的文件。` : "");
    setFiles((old) => [
      ...old,
      ...chosen
        .filter(
          (f) =>
            !old.some(
              (x) =>
                (x.file.webkitRelativePath || x.file.name) === (f.webkitRelativePath || f.name) &&
                x.file.size === f.size &&
                x.file.lastModified === f.lastModified,
            ),
        )
        .map((file) => ({ file, state: "ready" as const, message: "待导入" })),
    ]);
    if (picker.current) picker.current.value = "";
    if (folder.current) folder.current.value = "";
  }
  async function upload(confirm?: FileState) {
    if (locked) return;
    stop.current = false;
    setLocked(true);
    let done = 0;
    const update = (file: File, state: FileState["state"], message: string, conflict?: RevisionRequired) => {
      if (mounted.current)
        setFiles((old) => old.map((x) => (x.file === file ? { file, state, message, conflict } : x)));
    };
    try {
      for (const entry of confirm ? [confirm] : files) {
        if (stop.current) break;
        if (entry.state === "done" || (entry.state === "changed" && !confirm)) continue;
        const file = entry.file;
        update(file, "reading", "解析并建立索引…");
        try {
          const data = new FormData();
          data.append("file", file);
          if (file.webkitRelativePath) data.append("relative_path", file.webkitRelativePath);
          if (confirm?.conflict) {
            data.append("expected_item", confirm.conflict.itemId);
            data.append("expected_version", String(confirm.conflict.version));
          }
          ids.forEach((id) => data.append("space_ids", id));
          data.append("embed", String(embed));
          const saved = await workspaceApi<Item>("upload", "POST", data);
          update(
            file,
            "done",
            `已入库 · v${saved.version} · ${saved.retrieval_mode === "hybrid" ? "混合索引" : "关键词索引"} · ${saved.space_ids.length} 个空间`,
          );
          done++;
        } catch (e) {
          if (e instanceof RevisionRequired) update(file, "changed", e.message, e);
          else update(file, "failed", errorText(e));
        }
      }
    } finally {
      if (mounted.current) {
        setLocked(false);
        refresh();
        if (done) notify(`${done} 份资料已可检索`);
      }
    }
  }
  const changed = files.filter((f) => f.state === "changed").length;
  const left = files.filter((f) => f.state !== "done" && f.state !== "changed").length;
  return (
    <>
      <input
        ref={picker}
        type="file"
        multiple
        hidden
        accept={accepted}
        onChange={(e) => add(e.target.files)}
      />
      <input ref={folder} type="file" multiple hidden onChange={(e) => add(e.target.files)} />
      <div
        className={`drop-zone${dragging ? " over" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          add(e.dataTransfer.files);
        }}
      >
        <FileUp size={27} />
        <strong>拖入文件，或从本机选择</strong>
        <p>文本、Markdown、DOCX、文字 PDF、表格文本和代码等，每个文件最多 16 MiB。</p>
        <div className="row-actions">
          <button
            type="button"
            className="secondary-action"
            disabled={locked}
            onClick={() => picker.current?.click()}
          >
            <File size={16} />
            选择文件
          </button>
          <button
            type="button"
            className="secondary-action"
            disabled={locked}
            onClick={() => folder.current?.click()}
          >
            <FolderOpen size={16} />
            选择文件夹
          </button>
        </div>
      </div>
      {hint && <p className="muted">{hint}</p>}
      {files.length > 0 && (
        <div className="file-queue" aria-live="polite">
          {files.map(({ file, state, message, conflict }, i) => (
            <div key={i} data-stage={state}>
              {state === "reading" ? (
                <LoaderCircle className="spin" size={16} />
              ) : state === "done" ? (
                <Check size={16} />
              ) : (
                <File size={16} />
              )}
              <span>
                {file.webkitRelativePath || file.name}
                <small>{message}</small>
                {conflict && (
                  <button
                    type="button"
                    className="text-link"
                    disabled={locked}
                    onClick={() => void upload(files[i])}
                  >
                    保留旧版，保存为 v{conflict.version + 1}
                  </button>
                )}
              </span>
              {state !== "done" && (
                <button
                  type="button"
                  className="icon-button"
                  disabled={locked}
                  aria-label="移出队列"
                  onClick={() => setFiles((old) => old.filter((x) => x.file !== file))}
                >
                  <X size={16} />
                </button>
              )}
            </div>
          ))}
        </div>
      )}
      <p className="muted">
        {changed
          ? `有 ${changed} 份文件内容变化。请逐项核对相对路径，关闭后未确认的文件会保留原版。`
          : "文件夹保留相对路径，不监视本机。重新选择时复用未变内容，变更须确认，不会删除缺失文件。导入前请移出私密文件。"}
      </p>
      <div className="dialog-actions">
        {locked ? (
          <button
            className="secondary-action"
            type="button"
            onClick={() => {
              stop.current = true;
              setHint("当前文件完成后将停止。");
            }}
          >
            停止后续导入
          </button>
        ) : (
          <button className="secondary-action" type="button" onClick={() => open(null)}>
            {files.length && !left && !changed ? "完成" : "关闭"}
          </button>
        )}
        {(!files.length || !!left) && (
          <button
            type="button"
            disabled={locked || !left}
            className="primary-action"
            onClick={() => void upload()}
          >
            {locked
              ? `处理中 ${files.length - left}/${files.length}`
              : files.some((f) => f.state === "failed")
                ? "重试未完成项"
                : left
                  ? `导入 ${left} 份`
                  : "开始导入"}
          </button>
        )}
      </div>
    </>
  );
}

export function AddSource({ sheet }: { sheet: AddSheet }) {
  const { open, refresh, notify, catalog, options, compose } = useWorkspace();
  const [mode, setMode] = useState(sheet.mode);
  const [title, setTitle] = useState(() => (sheet.url ? new URL(sheet.url).hostname.slice(0, 260) : ""));
  const [url, setUrl] = useState(sheet.url ?? "");
  const [content, setContent] = useState(sheet.content ?? "");
  const [tags, setTags] = useState("");
  const [ids, setIds] = useState(sheet.ids ?? []);
  const [locked, setLocked] = useState(false);
  const [embed, setEmbed] = useState(false);
  const action = useAction();
  const disabled = locked || action.busy;
  const addWeb = mode === "web" && !content.trim();
  function save() {
    void action.run(async () => {
      if (mode === "web") {
        let parsed: URL;
        try {
          parsed = new URL(url);
        } catch {
          throw new Error("请输入完整网页地址");
        }
        if (!["http:", "https:"].includes(parsed.protocol) || parsed.username || parsed.password)
          throw new Error("请选择不含凭据的 HTTP(S) 地址");
        if (addWeb) {
          if (options.model_ids.includes("local") || !catalog)
            throw new Error("读取网页需要选择对话模型，也可以直接粘贴正文。");
          compose(
            {
              ...options,
              remember: false,
              scope: { mode: ids.length ? "spaces" : "conversation", space_ids: ids, edition: "current" },
            },
            `请读取并总结这个网页，保留来源链接和关键事实。\n${parsed.href}`,
          );
          return;
        }
      }
      const saved = await workspaceApi<Item>("items", "POST", {
        title,
        content,
        tags: splitTags(tags),
        space_ids: ids,
        kind: mode === "episode" ? "episode" : "document",
        source_url: mode === "web" ? url : null,
        embed,
      });
      refresh();
      notify("内容已入库");
      open({ type: "detail", id: saved.id });
    });
  }
  return (
    <Modal title="添加资料" busy={disabled} close={() => open(null)}>
      <form
        className="work-form"
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
      >
        <fieldset disabled={disabled} className="form-group">
          <div className="work-tabs">
            {(
              [
                ["upload", "本机文件", FileUp],
                ["note", "笔记", NotebookPen],
                ["episode", "记忆片段", Bookmark],
                ["web", "网页", Globe2],
              ] as const
            ).map(([key, label, Icon]) => (
              <button
                type="button"
                key={key}
                aria-pressed={mode === key}
                onClick={() => {
                  setMode(key);
                  action.setError("");
                }}
              >
                <Icon size={16} />
                {label}
              </button>
            ))}
          </div>
          {mode === "web" && (
            <>
              <label>
                来源网址
                <input
                  required
                  type="url"
                  value={url}
                  placeholder="https://"
                  maxLength={2048}
                  onChange={(e) => setUrl(e.target.value)}
                />
              </label>
              <p className="muted">
                {sheet.content
                  ? "正文来自本次网页工具返回的段落，可能已截断。请检查链接参数与内容，保存时不会再次访问网页。"
                  : addWeb
                    ? "可粘贴正文直接入库。留空会在新对话中准备请求，发送并确认后才会读取网页。未选空间时仅使用本对话。"
                    : "将用这段正文和来源链接创建资料，不会访问网页。"}
              </p>
            </>
          )}
          {mode !== "upload" && (
            <>
              <label>
                标题
                <input
                  value={title}
                  required={!addWeb}
                  placeholder="给这份资料起个名字"
                  maxLength={260}
                  onChange={(e) => setTitle(e.target.value)}
                />
              </label>
              <label>
                正文
                <textarea
                  rows={6}
                  value={content}
                  required={mode !== "web"}
                  maxLength={1000000}
                  onChange={(e) => setContent(e.target.value)}
                />
              </label>
              <label>
                标签
                <input placeholder="用逗号分隔" value={tags} onChange={(e) => setTags(e.target.value)} />
              </label>
            </>
          )}
          <SpaceChecks ids={ids} change={setIds} />
          {catalog?.embedding_host && !addWeb && (
            <label className="check-option">
              <input type="checkbox" checked={embed} onChange={(e) => setEmbed(e.target.checked)} />
              同时建立向量索引，将正文分段发送至 {catalog.embedding_host}
            </label>
          )}
        </fieldset>
        {mode === "upload" ? (
          <FileQueue ids={ids} embed={embed} locked={locked} setLocked={setLocked} />
        ) : (
          <>
            <Status error={action.error} />
            <div className="dialog-actions">
              <button
                type="button"
                className="secondary-action"
                disabled={disabled}
                onClick={() => open(null)}
              >
                取消
              </button>
              <button className="primary-action" disabled={disabled}>
                {addWeb ? "准备读取请求" : disabled ? "正在保存…" : "保存"}
              </button>
            </div>
          </>
        )}
      </form>
    </Modal>
  );
}

type ClipPreview = { preview: string; length: number };
type ClipWindow = {
  messages: (ClipPreview & { id: string; role: string; created_at: string })[];
  answers: (ClipPreview & { index: number; name: string; primary: boolean })[];
};
export function BookmarkSource({ sheet }: { sheet: Extract<Sheet, { type: "bookmark" }> }) {
  const { open, notify, refresh, spaces } = useWorkspace();
  const { data, loading, error } = useResource<ClipWindow>(`bookmarks/${sheet.messageId}/context`);
  const [first, setFirst] = useState(sheet.messageId);
  const [answerIndex, setAnswerIndex] = useState<number | undefined>(sheet.answer);
  const answer = data?.answers.find((a) => a.index === answerIndex);
  const selected = data?.messages.slice(data.messages.findIndex((m) => m.id === first)) ?? [];
  const [ids, setIds] = useState(sheet.ids.filter((id) => spaces.some((s) => s.id === id)));
  const [title, setTitle] = useState(
    sheet.preview
      .replace(/[#*\n>]/g, " ")
      .trim()
      .slice(0, 46),
  );
  const [tags, setTags] = useState("");
  const action = useAction();
  return (
    <Modal title="保存为记忆片段" busy={action.busy} close={() => open(null)}>
      <form
        className="work-form"
        onSubmit={(e) => {
          e.preventDefault();
          void action.run(async () => {
            await workspaceApi("bookmarks", "POST", {
              message_id: sheet.messageId,
              first_message_id: first === sheet.messageId ? null : first,
              answer_index: answerIndex,
              title,
              space_ids: ids,
              tags: splitTags(tags),
            });
            notify("已保存到记忆片段");
            open(null);
            refresh();
          });
        }}
      >
        <label>
          标题
          <input value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={260} />
        </label>
        <Status loading={loading} error={error} />
        {data && data.messages.length > 1 && (
          <label>
            从哪条消息开始
            <select value={first} onChange={(e) => setFirst(e.target.value)}>
              {[...data.messages].reverse().map((m, i) => (
                <option value={m.id} key={m.id}>
                  {i === 0
                    ? "只保存当前消息"
                    : `共 ${i + 1} 条 · ${m.role === "user" ? "提问" : "回答"} · ${m.preview.slice(0, 32)}`}
                </option>
              ))}
            </select>
          </label>
        )}
        {data && data.answers.length > 1 && (
          <label>
            结束时采用的回答
            <select
              value={answerIndex ?? data.answers.find((a) => a.primary)?.index}
              onChange={(e) => setAnswerIndex(Number(e.target.value))}
            >
              {data.answers.map((a) => (
                <option value={a.index} key={a.index}>
                  {a.name}
                  {a.primary ? " · 主回答" : ""}
                </option>
              ))}
            </select>
          </label>
        )}
        {!!selected.length && (
          <div className="clip-preview" aria-label="片段预览" role="region" tabIndex={0}>
            {selected.map((m) => {
              const chosen = m.id === sheet.messageId && answer ? answer : m;
              return (
                <div key={m.id}>
                  <small>
                    {m.role === "user" ? "提问" : "回答"} · {dateLabel(m.created_at)}
                  </small>
                  <p>
                    {chosen.preview}
                    {chosen.length > chosen.preview.length ? "…" : ""}
                  </p>
                </div>
              );
            })}
          </div>
        )}
        <label>
          标签
          <input value={tags} onChange={(e) => setTags(e.target.value)} placeholder="用逗号分隔" />
        </label>
        <SpaceChecks ids={ids} change={setIds} />
        <p className="muted">
          将保存所选 {selected.length} 条消息的完整正文，前文以主回答为准。删除源对话时会一并删除片段。
        </p>
        <Status error={action.error} />
        <div className="dialog-actions">
          <button className="primary-action" disabled={action.busy || !data}>
            保存片段
          </button>
        </div>
      </form>
    </Modal>
  );
}

export function SourceDetail({ sheet }: { sheet: DetailSheet }) {
  const { open, revision } = useWorkspace();
  const [version, setVersion] = useState(sheet.version);
  const [busy, setBusy] = useState(false);
  const { data, loading, error } = useResource<ItemDetail>(
    `items/${sheet.id}${version ? "?version=" + version : ""}`,
    revision,
  );
  return (
    <Modal title="资料详情" wide busy={busy} close={() => open(null)}>
      <Status loading={loading} error={error} />
      {data && (
        <SourceEditor
          key={data.version + "." + revision}
          sheet={sheet}
          detail={data}
          select={setVersion}
          lock={setBusy}
        />
      )}
    </Modal>
  );
}

function SourceEditor({
  detail,
  sheet,
  select,
  lock,
}: {
  detail: ItemDetail;
  sheet: DetailSheet;
  select: (n?: number) => void;
  lock: (busy: boolean) => void;
}) {
  const { open, refresh, notify, spaces, catalog, navigate, focusHistory, local, compose, options } =
    useWorkspace();
  const { item, versions, content, version } = detail;
  const [title, setTitle] = useState(item.title);
  const [tags, setTags] = useState(item.tags.join("，"));
  const [ids, setIds] = useState(item.space_ids);
  const [body, setBody] = useState(content);
  const [embed, setEmbed] = useState(false);
  const [mode, setMode] = useState<"read" | "edit" | "delete" | "version" | "index">("read");
  const action = useAction();
  const mark = useRef<HTMLElement>(null);
  const locate = sheet.start != null && sheet.end != null && version === sheet.version;
  const chars = locate ? Array.from(content) : [];
  useEffect(() => {
    if (locate) mark.current?.scrollIntoView?.({ block: "center" });
  }, [locate]);
  const base = "items/" + item.id;
  function run(work: () => Promise<void>) {
    void action.run(async () => {
      lock(true);
      try {
        await work();
      } finally {
        lock(false);
      }
    });
  }
  function save() {
    run(async () => {
      if (mode === "delete") {
        await workspaceApi(base, "DELETE");
        open(null);
        notify("资料已删除");
      } else if (mode === "edit") {
        await workspaceApi(base, "PUT", { title, tags: splitTags(tags), space_ids: ids });
        notify("已更新资料信息");
      } else if (mode === "index") {
        const result = await reindexDocument(item.document_id, !local && embed && !!catalog?.embedding_host);
        if (embed && result.retrieval_mode !== "hybrid") {
          throw new Error("向量服务不可用，已保留关键词检索。");
        }
        notify("索引已更新");
      } else if (mode === "version") {
        await workspaceApi(base + "/versions", "POST", {
          content: body,
          expected_version: item.version,
          embed,
        });
        select();
        notify("新版本已生效");
      }
      refresh();
    });
  }
  return (
    <form
      className="work-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (mode !== "read") save();
      }}
    >
      <div className="detail-title">
        <h3>{item.title}</h3>
        {mode === "read" && (
          <select aria-label="查阅版本" value={version} onChange={(e) => select(Number(e.target.value))}>
            {versions.map((v) => (
              <option key={v.id} value={v.version}>
                v{v.version} {v.version === item.version ? "当前 · " : "· "}
                {dateLabel(v.created_at)}
              </option>
            ))}
          </select>
        )}
      </div>
      {mode === "read" && (
        <>
          <div className="source-meta">
            <span>
              {version === item.version
                ? item.retrieval_mode === "hybrid"
                  ? "混合索引"
                  : "关键词索引"
                : "历史版本"}
            </span>
            {version === item.version && (
              <button
                type="button"
                className="text-link"
                onClick={() => {
                  setEmbed(false);
                  setMode("index");
                }}
              >
                <RefreshCw size={14} /> 重建索引
              </button>
            )}
            {(version === item.version || version === 1) && (
              <button
                type="button"
                className="text-link"
                onClick={() =>
                  compose(
                    selectionOptions(options, [item.id], version === item.version ? "current" : "first"),
                  )
                }
              >
                <MessageSquarePlus size={14} /> 就这份资料提问
              </button>
            )}
            {item.source_uri?.startsWith("upload:") && item.source_uri.includes("/") && (
              <span className="folder-label">
                <FolderOpen size={15} />
                {item.source_uri.slice(7)}
              </span>
            )}
            {item.source_uri?.startsWith("http") && (
              <a href={item.source_uri} target="_blank" rel="noreferrer">
                网页原址
              </a>
            )}
            {item.conversation_id && (
              <button
                type="button"
                className="text-link"
                onClick={() => {
                  focusHistory({
                    query: "",
                    id: item.conversation_id!,
                    first: item.first_message_id,
                    last: item.message_id,
                    answer: item.answer_index,
                  });
                  navigate("history");
                }}
              >
                查看源对话
                <ArrowUpRight size={14} />
              </button>
            )}
            {item.tags.map((t) => (
              <span key={t}>#{t}</span>
            ))}
          </div>
          <div className="topic-line">
            <span>所属空间</span>
            {item.space_ids.length
              ? spaces
                  .filter((s) => item.space_ids.includes(s.id))
                  .map((s) => (
                    <span className="mini-label" key={s.id} data-hue={s.color}>
                      {s.name} · {item.automatic_ids.includes(s.id) ? "自动" : "手动"}
                    </span>
                  ))
              : "未分配"}
          </div>
          <pre className="document-text">
            {locate ? (
              <>
                {chars.slice(0, sheet.start).join("")}
                <mark ref={mark}>{chars.slice(sheet.start, sheet.end).join("")}</mark>
                {chars.slice(sheet.end).join("")}
              </>
            ) : (
              content
            )}
          </pre>
          <div className="dialog-actions split">
            <button
              type="button"
              className="icon-button destructive"
              aria-label="删除资料"
              onClick={() => setMode("delete")}
            >
              <Trash2 size={17} />
            </button>
            <button
              type="button"
              className="secondary-action"
              onClick={() => downloadText(item.title + ".v" + version + ".txt", content)}
            >
              <Download size={16} />
              导出
            </button>
            <button type="button" className="secondary-action" onClick={() => setMode("edit")}>
              <Pencil size={16} />
              编辑信息
            </button>
            <button
              type="button"
              className="primary-action"
              onClick={() => {
                setBody(content);
                setMode("version");
              }}
            >
              <RotateCcw size={16} />
              {version === item.version ? "新版本" : "恢复为新版本"}
            </button>
          </div>
        </>
      )}
      {mode === "edit" && (
        <>
          <label>
            标题
            <input required maxLength={260} value={title} onChange={(e) => setTitle(e.target.value)} />
          </label>
          <label>
            标签
            <input value={tags} onChange={(e) => setTags(e.target.value)} placeholder="用逗号分隔" />
          </label>
          <SpaceChecks ids={ids} change={setIds} />
          <p className="muted">取消已加入的空间会记为手动排除。以下空间已排除，可恢复自动匹配。</p>
          {spaces
            .filter((s) => item.excluded_ids.includes(s.id))
            .map((s) => (
              <button
                type="button"
                className="text-link"
                key={s.id}
                disabled={action.busy}
                onClick={() =>
                  run(async () => {
                    await workspaceApi("membership", "POST", {
                      item_ids: [item.id],
                      action: "reset",
                      space_id: s.id,
                    });
                    refresh();
                    notify("已恢复自动匹配");
                  })
                }
              >
                <RefreshCw size={14} />
                {s.name} · 恢复规则
              </button>
            ))}
        </>
      )}
      {mode === "index" && (
        <>
          <p>重建当前版本的标题和分段索引。默认在本机运行，保留已存在的向量和引用位置。</p>
          {!local && catalog?.embedding_host && (
            <label className="check-option">
              <input type="checkbox" checked={embed} onChange={(e) => setEmbed(e.target.checked)} />
              同时将正文发至 {catalog.embedding_host} 更新向量
            </label>
          )}
        </>
      )}
      {mode === "version" && (
        <>
          <p className="muted">
            保存为 v{item.version + 1}，已有版本仍可查阅。仅更新资料库中的文本，不修改本机原文件。
          </p>
          <label>
            新版本正文
            <textarea
              rows={12}
              value={body}
              required
              maxLength={1000000}
              onChange={(e) => setBody(e.target.value)}
            />
          </label>
          {catalog?.embedding_host && (
            <label className="check-option">
              <input type="checkbox" checked={embed} onChange={(e) => setEmbed(e.target.checked)} />
              同时将正文发送至 {catalog.embedding_host} 建立向量索引
            </label>
          )}
        </>
      )}
      {mode === "delete" && (
        <p>确定删除这份资料及所有版本、索引和空间映射？已有对话和引用快照会保留。此操作无法撤销。</p>
      )}
      <Status error={action.error} />
      {mode !== "read" && (
        <div className="dialog-actions">
          <button
            type="button"
            className="secondary-action"
            disabled={action.busy}
            onClick={() => {
              setMode("read");
              action.setError("");
            }}
          >
            返回
          </button>
          <button disabled={action.busy} className={mode === "delete" ? "danger-action" : "primary-action"}>
            {action.busy
              ? "处理中…"
              : mode === "delete"
                ? "确认删除"
                : mode === "index"
                  ? "重建索引"
                  : "保存更改"}
          </button>
        </div>
      )}
    </form>
  );
}
