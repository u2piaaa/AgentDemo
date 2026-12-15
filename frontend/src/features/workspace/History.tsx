import { useEffect, useRef, useState } from "react";
import {
  Archive,
  ArrowUpRight,
  BookmarkPlus,
  Check,
  Download,
  FileUp,
  GitFork,
  History as HistoryIcon,
  NotebookText,
  MessageCircle,
  Pencil,
  Search,
  Trash2,
  X,
} from "lucide-react";
import { deleteConversation, getMessages, updateConversationTitle, workspaceApi } from "../../api";
import type { Conversation, Message } from "../../types";
import { MessageContent } from "../chat/MessageContent";
import { PageHeading, SourceCard } from "./Library";
import { downloadText, Empty, Modal, Pages, SearchBox, Status } from "./Shared";
import { dateLabel, errorText, type Answer, type HistoryRow, type Item, type Paged } from "./types";
import { useAction, useResource, useWorkspace } from "./Workspace";

export function ImportHistory() {
  const { open, refresh, navigate, notify } = useWorkspace();
  const [file, setFile] = useState<File>();
  const action = useAction();
  function submit() {
    if (!file) return;
    void action.run(async () => {
      const body = new FormData();
      body.append("file", file);
      const result = await workspaceApi<{ created: string[]; skipped: number }>(
        "history/import",
        "POST",
        body,
      );
      refresh();
      navigate("history");
      notify(`已导入 ${result.created.length} 条对话，跳过 ${result.skipped} 条重复记录`);
    });
  }
  return (
    <Modal title="导入对话历史" busy={action.busy} close={() => open(null)}>
      <div className="work-form">
        <p>选择 ChatGPT 或 Claude 的会话导出文件，也可以使用本应用导出的对话 JSON。</p>
        <label className="import-file">
          选择 ZIP 或 JSON
          <input
            type="file"
            accept=".json,.zip"
            disabled={action.busy}
            onChange={(e) => setFile(e.target.files?.[0])}
          />
        </label>
        <p className="muted">
          ZIP 根目录需包含 conversations.json。只导入当前分支中用户与助手的可见文本，跳过系统消息和附件。
          同一份对话重复导入会自动跳过。文件最大 64 MiB，最多 5 万条消息。
        </p>
        <p className="muted">
          归档保留在本机。继续时会在独立副本中带入可见消息，默认只读本对话和附件，可在范围里关闭早期原文检索。默认不生成摘要。
        </p>
        <Status error={action.error} />
        <div className="dialog-actions">
          <button className="secondary-action" onClick={() => open(null)} disabled={action.busy}>
            取消
          </button>
          <button className="primary-action" onClick={submit} disabled={!file || action.busy}>
            {action.busy ? "解析中…" : "导入对话"}
          </button>
        </div>
      </div>
    </Modal>
  );
}

function HistoryButton({ row, active, onClick }: { row: HistoryRow; active?: boolean; onClick: () => void }) {
  return (
    <button className="history-row" aria-pressed={active} onClick={onClick}>
      <strong>{row.title}</strong>
      <span>{row.snippet || "暂无消息"}</span>
      <small>
        {row.archived ? <Archive size={13} /> : <MessageCircle size={13} />}
        {row.platform} · {dateLabel(row.updated_at)} · {row.count} 条
      </small>
    </button>
  );
}
export function History() {
  const { revision, open, historyFocus, focusHistory } = useWorkspace();
  const [query, setQuery] = useState(historyFocus?.query ?? "");
  const [platform, setPlatform] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState(historyFocus?.id ?? "");
  useEffect(() => {
    if (!historyFocus) return;
    setQuery(historyFocus.query);
    setPlatform("");
    setOffset(0);
    setSelected(historyFocus.id);
  }, [historyFocus]);
  const step = 20;
  const params = new URLSearchParams({ q: query, offset: String(offset), limit: String(step) });
  if (platform) params.set("platform", platform);
  if (historyFocus?.last) params.set("thread_id", historyFocus.id);
  const { data, loading, error } = useResource<Paged<HistoryRow>>(
    "history?" + params,
    revision,
    query ? 200 : 0,
  );
  const row = data?.items.find((t) => t.id === selected) ?? data?.items[0];
  function page(n: number) {
    if (historyFocus?.last) focusHistory(null);
    setOffset(n);
    setSelected("");
  }
  useEffect(() => {
    if (data && !data.items.length && offset) page(0);
  }, [offset, data]);
  return (
    <>
      <PageHeading title="对话历史" subtitle="按标题、原始标题或消息正文找回过去的讨论">
        <button className="primary-action" onClick={() => open({ type: "import" })}>
          <FileUp size={16} />
          导入对话
        </button>
      </PageHeading>
      <div className="library-filters">
        <SearchBox
          value={query}
          change={(s) => {
            setQuery(s);
            page(0);
          }}
          label="搜索历史对话"
        />
        <select
          value={platform}
          aria-label="来源平台"
          onChange={(e) => {
            setPlatform(e.target.value);
            page(0);
          }}
        >
          <option value="">全部平台</option>
          {["AgentDemo", "ChatGPT", "Claude", "JSON"].map((p) => (
            <option key={p}>{p}</option>
          ))}
        </select>
      </div>
      {historyFocus?.last && (
        <div className="source-focus">
          <span>正在查看引用的消息</span>
          <button className="text-link" onClick={() => focusHistory(null)}>
            查看全部历史
          </button>
        </div>
      )}
      <Status loading={loading} error={error} />
      {data &&
        (row ? (
          <div className="history-browser">
            <div className="history-results">
              <p className="muted">共 {data.total} 条对话</p>
              {data.items.map((t) => (
                <HistoryButton
                  key={t.id}
                  row={t}
                  active={t.id === row.id}
                  onClick={() => setSelected(t.id)}
                />
              ))}
              <Pages total={data.total} step={step} offset={offset} change={page} />
            </div>
            <Thread key={row.id + (historyFocus?.last ?? "")} row={row} query={query} />
          </div>
        ) : (
          <Empty icon={HistoryIcon} title={query || platform ? "没有符合条件的对话" : "还没有对话"}>
            <p>导入历史记录后，可以保留原件并在新对话中继续。</p>
          </Empty>
        ))}
    </>
  );
}

function Thread({ row, query }: { row: HistoryRow; query: string }) {
  const { resume, selectChat, refreshChats, refresh, notify, open, historyFocus, focusHistory } =
    useWorkspace();
  const [messages, setMessages] = useState<Message[]>();
  const [chosen, setChosen] = useState<Record<string, number>>(
    historyFocus?.last && historyFocus.answer != null ? { [historyFocus.last]: historyFocus.answer } : {},
  );
  const preview = useRef<HTMLDivElement>(null);
  const start = messages?.findIndex((m) => m.id === (historyFocus?.first ?? historyFocus?.last)) ?? -1;
  const end = messages?.findIndex((m) => m.id === historyFocus?.last) ?? -1;
  useEffect(() => {
    if (!messages) return;
    const match = preview.current?.querySelector("article.match");
    if (match) match.scrollIntoView?.({ block: "nearest" });
  }, [messages, start, query]);
  const [title, setTitle] = useState(row.title);
  const [mode, setMode] = useState<"read" | "rename" | "remove">("read");
  const [fetchError, setFetchError] = useState("");
  const action = useAction();
  useEffect(() => {
    let mounted = true;
    getMessages(row.id)
      .then((rows) => {
        if (mounted) setMessages(rows.filter((m) => m.content && m.role !== "system"));
      })
      .catch((e) => {
        if (mounted) setFetchError(errorText(e));
      });
    return () => {
      mounted = false;
    };
  }, [row.id]);
  function update() {
    void action.run(async () => {
      if (mode === "remove") {
        await deleteConversation(row.id);
        await refreshChats(row.id);
        if (historyFocus?.id === row.id) focusHistory(null);
        notify("对话已删除");
      } else {
        await updateConversationTitle(row.id, title.trim());
        await refreshChats();
      }
      setMode("read");
      refresh();
    });
  }
  function fork(message_id?: string, answer_index?: number) {
    void action.run(async () => {
      resume(
        await workspaceApi<Conversation>(`history/${row.id}/continue`, "POST", {
          message_id,
          answer_index,
        }),
      );
    });
  }
  function exportChat() {
    const thread = {
      title: row.original_title ?? row.title,
      messages: messages?.map(({ role, content }) => ({ role, content })),
    };
    downloadText(row.title + ".json", JSON.stringify(thread, null, 2), "application/json");
  }
  return (
    <section className="history-thread">
      <div className="history-head">
        <div>
          {mode === "rename" ? (
            <input
              aria-label="新标题"
              maxLength={200}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          ) : (
            <h3>{row.title}</h3>
          )}
          {row.original_title && row.original_title !== row.title && (
            <small>原标题 · {row.original_title}</small>
          )}
        </div>
        {mode === "read" && (
          <div className="row-actions">
            {!row.archived && (
              <button
                className="icon-button"
                aria-label="管理会话摘要"
                title="管理会话摘要"
                onClick={() => open({ type: "summaries", id: row.id })}
              >
                <NotebookText size={16} />
              </button>
            )}
            <button
              className="icon-button"
              onClick={() => setMode("rename")}
              aria-label="重命名"
              title="重命名"
            >
              <Pencil size={16} />
            </button>
            <button
              className="icon-button"
              aria-label="导出对话"
              title="导出对话 JSON"
              disabled={!messages?.length}
              onClick={exportChat}
            >
              <Download size={16} />
            </button>
            <button
              className="icon-button destructive"
              onClick={() => setMode("remove")}
              aria-label="删除对话"
              title="删除对话"
            >
              <Trash2 size={16} />
            </button>
          </div>
        )}
      </div>
      {mode !== "read" && (
        <div className="inline-confirm">
          {mode === "remove" && (
            <p>删除对话、附件、片段和定时计划，并停止关联任务？独立副本和运行审计会保留。</p>
          )}
          <button className="secondary-action" onClick={() => setMode("read")} disabled={action.busy}>
            <X size={14} />
            取消
          </button>
          <button
            className={mode === "remove" ? "danger-action" : "primary-action"}
            onClick={update}
            disabled={action.busy || (mode === "rename" && !title.trim())}
          >
            <Check size={14} />
            {mode === "remove" ? "确认删除" : "保存"}
          </button>
        </div>
      )}
      <Status error={action.error || fetchError} loading={!messages} />
      <div className="history-preview" ref={preview}>
        {messages?.map((m, i) => {
          const answers = ((m.metadata ?? m.metadata_)?.answers ?? []) as Answer[];
          const keyword = query.trim().toLocaleLowerCase();
          const found =
            keyword && !m.content.toLocaleLowerCase().includes(keyword)
              ? answers.findIndex((a) => a.content.toLocaleLowerCase().includes(keyword))
              : -1;
          const selected = chosen[m.id] ?? (found >= 0 ? found : answers.findIndex((a) => a.primary));
          const answerIndex = selected >= 0 ? selected : undefined;
          const content = answers[selected]?.content || m.content;
          const match =
            (start >= 0 && i >= start && i <= end) ||
            (query.trim() && content.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
          return (
            <article key={m.id} className={match ? "match" : ""}>
              <div className="history-msg-actions">
                <strong>{m.role === "user" ? "你" : "助手"}</strong>
                <button
                  className="text-link"
                  onClick={() =>
                    open({
                      type: "bookmark",
                      messageId: m.id,
                      preview: content,
                      ids: [],
                      answer: answerIndex,
                    })
                  }
                >
                  <BookmarkPlus size={14} />
                  摘录
                </button>
                <button className="text-link" onClick={() => fork(m.id, answerIndex)} disabled={action.busy}>
                  <GitFork size={14} />
                  从这里续聊
                </button>
              </div>
              {answers.length > 1 && (
                <div className="chip-group answer-choices">
                  {answers.map((a, idx) => (
                    <button
                      className="filter-chip"
                      key={a.id}
                      aria-pressed={idx === selected}
                      disabled={!!a.error || !a.content}
                      onClick={() => setChosen({ ...chosen, [m.id]: idx })}
                    >
                      {a.name}
                      {a.error ? " · 失败" : ""}
                    </button>
                  ))}
                </div>
              )}
              {m.role === "user" ? <p>{content}</p> : <MessageContent text={content} />}
            </article>
          );
        })}
      </div>
      <div className="history-footer">
        {row.archived && <span className="muted">原件保留 · 新对话可回查早期消息</span>}
        <button
          className="primary-action"
          disabled={action.busy || (!messages?.length && row.archived)}
          onClick={() => (row.archived ? fork() : selectChat(row.id))}
        >
          {row.archived ? "继续对话" : "打开对话"}
          <ArrowUpRight size={16} />
        </button>
      </div>
    </section>
  );
}

export function GlobalSearch() {
  const { open, spaces, navigate, selectChat, focusHistory } = useWorkspace();
  const [q, setQ] = useState("");
  const search = q.trim() ? "?limit=5&q=" + encodeURIComponent(q.trim()) : "";
  const items = useResource<Paged<Item>>(search && "items" + search, 0, 180);
  const history = useResource<Paged<HistoryRow>>(search && "history" + search, 0, 180);
  const projects = spaces.filter((s) =>
    (s.name + s.description).toLowerCase().includes(q.trim().toLowerCase()),
  );
  return (
    <Modal title="搜索工作区" wide close={() => open(null)}>
      <div className="work-form">
        <SearchBox focus value={q} change={setQ} label="搜索空间、资料和对话" />
        <Status error={items.error || history.error} loading={items.loading || history.loading} />
        {!search && <p className="muted">按 Ctrl + K 随时查找。输入标题、关键词或正文中的编号。</p>}
        {!!projects.length && (
          <div className="chip-group">
            {projects.slice(0, 8).map((s) => (
              <button key={s.id} className="filter-chip" onClick={() => navigate("spaces", s.id)}>
                {s.name}
              </button>
            ))}
          </div>
        )}
        {!!items.data?.total && (
          <div className="source-grid">
            {items.data.items.map((item) => (
              <SourceCard key={item.id} item={item} query={q} />
            ))}
          </div>
        )}
        {history.data?.items.map((t) => (
          <HistoryButton
            key={t.id}
            row={t}
            onClick={() => {
              if (!t.archived) selectChat(t.id);
              else {
                focusHistory({ query: q.trim(), id: t.id });
                navigate("history");
              }
            }}
          />
        ))}
        {history.data?.total === 0 && items.data?.total === 0 && !projects.length && (
          <Empty icon={Search} title="未找到结果" />
        )}
      </div>
    </Modal>
  );
}
