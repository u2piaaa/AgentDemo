import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  BookOpen,
  BrainCircuit,
  Check,
  Clock3,
  History,
  LoaderCircle,
  Network,
  Pencil,
  RefreshCw,
  ScanText,
  Trash2,
} from "lucide-react";
import { workspaceApi } from "../../api";
import { useAction, useResource, useWorkspace } from "./Workspace";
import { Empty, Modal, Pages, SearchBox, Status, Emblem } from "./Shared";
import { dateLabel, toggle, type Paged } from "./types";
import "./memories.css";

type Fact = {
  id: string;
  label: string;
  content: string;
  quote: string;
  subject: string;
  conversation_id: string;
  message_id: string;
  space_id: string | null;
  revision: number;
  recorded_at: string;
  retired_at: string | null;
  updated_at: string;
  assignment: string;
};
type Review = {
  scanned: number;
  items: (Pick<Fact, "label" | "content" | "recorded_at" | "space_id"> & {
    key: string;
    replaces?: string | null;
  })[];
};
type IndexState = { total: number; missing: number; available: boolean };
const assignment: Record<string, string> = {
  name: "按项目名",
  keyword: "按关键词",
  semantic: "语义归类",
  selected: "指定空间",
  manual: "手动归类",
  general: "通用",
  ambiguous: "多个匹配",
};

function Backfill() {
  const { revision, refresh, notify, server } = useWorkspace();
  const destination = server ? "服务器" : "本机";
  const { data } = useResource<IndexState>("memories/index", revision);
  const [current, update] = useState<IndexState>();
  const action = useAction();
  const cancel = useRef(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      cancel.current = true;
      mounted.current = false;
    };
  }, []);
  const status = action.busy && current ? current : data;
  if (!status?.available || !status.missing) return null;
  function start() {
    cancel.current = false;
    void action.run(async () => {
      let next: IndexState;
      do {
        next = await workspaceApi<IndexState>("memories/index", "POST");
        if (!mounted.current) return;
        update(next);
      } while (!cancel.current && next.available && next.missing > 0);
      refresh();
      notify(next.missing ? "已保留完成的索引，可以稍后继续" : `${destination}语义索引已补齐`);
    });
  }
  return (
    <div className="memory-backfill">
      <div>
        <strong>还有 {status.missing} 段资料可以补建{destination}语义索引</strong>
        <p className="muted">只在{server ? "当前服务器" : "这台电脑"}运行，保留原文、历史版本与外部索引。</p>
        {action.busy && (
          <progress max={status.total} value={status.total - status.missing} aria-label="索引进度" />
        )}
        <Status error={action.error} />
      </div>
      <button
        className="secondary-action"
        onClick={
          action.busy
            ? () => {
                cancel.current = true;
              }
            : start
        }
      >
        {action.busy ? <LoaderCircle size={16} className="spin" /> : <ScanText size={16} />}
        {action.busy ? "完成本批后暂停" : `补建${destination}索引`}
      </button>
    </div>
  );
}

function ReviewHistory({ close }: { close: () => void }) {
  const { spaces, refresh, notify, server } = useWorkspace();
  const [preview, setPreview] = useState<Review>();
  const [chosen, select] = useState<string[]>([]);
  const [problem, setProblem] = useState("");
  const action = useAction();
  useEffect(() => {
    const controller = new AbortController();
    workspaceApi<Review>("memories/preview", "POST", undefined, controller.signal)
      .then((r) => {
        if (!controller.signal.aborted) setPreview(r);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setProblem(e.message);
      });
    return () => controller.abort();
  }, []);
  return (
    <Modal title="整理历史对话" close={close} busy={action.busy} wide>
      <div className="work-form">
        <p className="muted">
          在{server ? "服务器" : "本机"}检查最近 100
          条短消息，只提取你亲自说过的内容。跳过暂停、仅本对话、无记忆、归档与后台任务。只保存下方勾选的内容。
        </p>
        <Status loading={!problem && !preview} error={problem} />
        {preview && (
          <>
            <strong>
              已检查 {preview.scanned} 条 · 找到 {preview.items.length} 个候选
            </strong>
            {!preview.items.length && <p className="muted">目前没有需要补充的记忆。</p>}
            <div className="memory-review-list">
              {preview.items.map((item) => (
                <label className="check-option" key={item.key}>
                  <input
                    type="checkbox"
                    checked={chosen.includes(item.key)}
                    onChange={() => select(toggle(chosen, item.key))}
                  />
                  <span>
                    <small>
                      {spaces.find((s) => s.id === item.space_id)?.name ?? "未归类"} · {item.label} ·{" "}
                      {dateLabel(item.recorded_at)}
                    </small>
                    {item.content}
                    {item.replaces && <small>将更新原记录「{item.replaces}」</small>}
                  </span>
                </label>
              ))}
            </div>
          </>
        )}
        <Status error={action.error} />
        <div className="dialog-actions">
          <button className="secondary-action" disabled={action.busy} onClick={close}>
            取消
          </button>
          <button
            className="primary-action"
            disabled={!chosen.length || action.busy}
            onClick={() =>
              void action.run(async () => {
                const result = await workspaceApi<{ saved: unknown[] }>("memories/apply", "POST", {
                  keys: chosen,
                });
                notify(`已添加 ${result.saved.length} 条记忆`);
                refresh();
                close();
              })
            }
          >
            保存所选 {chosen.length} 条
          </button>
        </div>
      </div>
    </Modal>
  );
}

function ChangeFact({
  fact,
  remove,
  close,
  finish,
}: {
  fact: Fact;
  remove: boolean;
  close: () => void;
  finish: () => void;
}) {
  const { spaces, refresh, notify } = useWorkspace();
  const [content, change] = useState(fact.content);
  const [space, select] = useState(fact.space_id ?? "");
  const action = useAction();
  return (
    <Modal title={remove ? "忘记这条记忆" : "更正记忆"} close={close} busy={action.busy}>
      <form
        className="work-form"
        onSubmit={(event) => {
          event.preventDefault();
          void action.run(async () => {
            const path = `memories/${fact.id}`;
            if (remove) await workspaceApi(`${path}?revision=${fact.revision}`, "DELETE");
            else
              await workspaceApi(path, "PATCH", {
                content: content.trim(),
                space_id: space || null,
                revision: fact.revision,
              });
            notify(remove ? "已忘记这条记忆" : "记忆已更正");
            refresh();
            finish();
          });
        }}
      >
        {remove ? (
          <>
            <blockquote className="memory-quote">{fact.content}</blockquote>
            <p>
              这条记录会从长期记忆和图谱中删除，无法撤销。原始对话、其他版本、已保存的片段与过去的回答仍会保留。
            </p>
          </>
        ) : (
          <>
            <label>
              当前内容
              <textarea
                data-focus
                rows={4}
                maxLength={400}
                required
                value={content}
                onChange={(e) => change(e.target.value)}
              />
            </label>
            <label>
              所属空间
              <select value={space} onChange={(e) => select(e.target.value)}>
                <option value="">未归类</option>
                {spaces.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </label>
            <p className="muted">
              保留原话和事项类别，今后查找时使用更正后的表述。只有通用范围会查找未归类的记忆。
            </p>
          </>
        )}
        <Status error={action.error} />
        <div className="dialog-actions">
          <button className="secondary-action" type="button" disabled={action.busy} onClick={close}>
            取消
          </button>
          <button
            className={remove ? "danger-action" : "primary-action"}
            disabled={action.busy || (!remove && !content.trim())}
          >
            {remove ? "确认忘记" : "保存更正"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

export function Memories({ focus = "" }: { focus?: string }) {
  const { navigate, spaces, revision, refresh, preferences, notify, focusHistory, catalog, server } = useWorkspace();
  const destination = server ? "服务器" : "本机";
  const [q, query] = useState("");
  const [filter, setFilter] = useState("");
  const [history, archive] = useState(false);
  const [offset, seek] = useState(0);
  const [review, showReview] = useState(false);
  const [editing, edit] = useState<{ fact: Fact; remove: boolean }>();
  const active = preferences.memory_enabled !== false;
  const params = new URLSearchParams({
    q: q.trim(),
    history: String(history),
    limit: "30",
    offset: String(offset),
  });
  if (filter === "unfiled") params.set("unfiled", "true");
  else if (filter) params.set("space_id", filter);
  if (focus) params.set("focus", focus);
  const { data, loading, error } = useResource<Paged<Fact>>("memories?" + params, revision, q ? 180 : 0);
  const action = useAction();
  const toggleActive = () =>
    void action.run(async () => {
      await workspaceApi("preferences", "PUT", { revision: preferences.revision, memory_enabled: !active });
      refresh();
      notify(active ? "已暂停自动记忆和跨对话调用" : "长期记忆已恢复");
    });
  return (
    <>
      <div className="page-heading">
        <div>
          <h2>长期记忆</h2>
          <p>管理跨对话使用的个人偏好、项目决定与变更。</p>
        </div>
        <div className="row-actions">
          <button
            className="secondary-action"
            onClick={() => navigate("map", filter === "unfiled" ? "" : filter)}
          >
            <Network size={16} />
            查看图谱
          </button>
          <button className="primary-action" disabled={!active} onClick={() => showReview(true)}>
            <History size={16} />
            整理历史对话
          </button>
        </div>
      </div>
      <div className="memory-status">
        <div className="memory-emblem">
          <BrainCircuit size={22} />
        </div>
        <div>
          <h3>{active ? "自动记忆已开启" : "自动记忆已暂停"}</h3>
          <p>
            {active
              ? `通用对话和单个空间会在${destination}整理你明确说出的信息。提问时，相关内容会随问题交给所选模型。`
              : "停止自动提取和跨对话调用，已存记录仍可管理。当前对话历史、手动保存的资料和片段不受影响。"}
          </p>
          <small>
            {destination}{catalog?.local_encoder ? "语义检索已就绪" : "关键词检索"} · 无记忆模式不读写长期记忆
          </small>
        </div>
        <button
          className="memory-switch"
          role="switch"
          aria-checked={active}
          aria-label="自动记忆"
          disabled={action.busy}
          onClick={toggleActive}
        >
          <span />
        </button>
      </div>
      <Status error={action.error} />
      <Backfill />
      {focus ? (
        <div className="section-heading">
          <h3>这项记忆的变更</h3>
          <button className="text-link" onClick={() => navigate("memories")}>
            <ArrowLeft size={15} />
            全部记忆
          </button>
        </div>
      ) : (
        <div className="library-filters memory-filters">
          <SearchBox
            label="搜索记忆、人物或项目"
            value={q}
            change={(v) => {
              query(v);
              seek(0);
            }}
          />
          <select
            aria-label="记忆所属空间"
            value={filter}
            onChange={(e) => {
              setFilter(e.target.value);
              seek(0);
            }}
          >
            <option value="">全部空间</option>
            <option value="unfiled">未归类</option>
            {spaces.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
          <label className="check-option">
            <input
              type="checkbox"
              checked={history}
              onChange={(e) => {
                archive(e.target.checked);
                seek(0);
              }}
            />
            包含历史
          </label>
        </div>
      )}
      <Status loading={loading} error={error} />
      {error && (
        <button className="text-link" onClick={refresh}>
          <RefreshCw size={15} />
          重新加载
        </button>
      )}
      {data && (
        <>
          <p className="muted memory-total" role="status">
            {data.total} 条记录 · 最近记录在前
          </p>
          {!data.total && (
            <Empty title={filter || q ? "没有找到匹配的记忆" : "这里还没有长期记忆"} icon={BrainCircuit}>
              {filter || q ? (
                <button
                  className="text-link"
                  onClick={() => {
                    query("");
                    setFilter("");
                    seek(0);
                  }}
                >
                  清除筛选
                </button>
              ) : (
                <p>在通用对话里试着说“青岚项目的负责人是周遥”，再新开对话问“青岚项目归谁管”。</p>
              )}
            </Empty>
          )}
          <div className="memory-ledger">
            {data.items.map((fact) => {
              const space = spaces.find((s) => s.id === fact.space_id);
              return (
                <article
                  key={fact.id}
                  className="memory-row"
                  data-history={!!fact.retired_at}
                  data-focus={focus === fact.id}
                >
                  <div className="memory-labels">
                    {space ? (
                      <button onClick={() => navigate("spaces", space.id)}>
                        <Emblem item={space} size={14} />
                        {space.name}
                      </button>
                    ) : (
                      <span>未归类</span>
                    )}
                    <span>{fact.label}</span>
                    {fact.retired_at ? (
                      <small>历史</small>
                    ) : (
                      <small>
                        <Check size={12} />
                        当前
                      </small>
                    )}
                    {fact.revision > 1 && <span>手动更正</span>}
                    <time dateTime={fact.recorded_at}>{dateLabel(fact.recorded_at)}</time>
                  </div>
                  <h3>{fact.content}</h3>
                  <div className="memory-tools">
                    <button
                      className="text-link"
                      onClick={() => {
                        focusHistory({
                          id: fact.conversation_id,
                          first: fact.message_id,
                          last: fact.message_id,
                          query: "",
                        });
                        navigate("history");
                      }}
                    >
                      <BookOpen size={14} />
                      对话原文
                    </button>
                    {!focus && (
                      <button className="text-link" onClick={() => navigate("memories", fact.id)}>
                        <Clock3 size={14} />
                        查看变更
                      </button>
                    )}
                    {!fact.retired_at && (
                      <button className="text-link" onClick={() => edit({ fact, remove: false })}>
                        <Pencil size={14} />
                        更正
                      </button>
                    )}
                    <button className="text-link forget" onClick={() => edit({ fact, remove: true })}>
                      <Trash2 size={14} />
                      忘记
                    </button>
                  </div>
                  <details open={!!focus || undefined}>
                    <summary>提取依据 · {assignment[fact.assignment] ?? "来源记录"}</summary>
                    <blockquote className="memory-quote">{fact.quote}</blockquote>
                    {fact.retired_at && (
                      <p className="muted">已于 {dateLabel(fact.retired_at)} 被后续决定替代</p>
                    )}
                  </details>
                </article>
              );
            })}
          </div>
          <Pages total={data.total} step={30} offset={offset} change={seek} />
        </>
      )}
      {review && <ReviewHistory close={() => showReview(false)} />}
      {editing && (
        <ChangeFact
          {...editing}
          close={() => edit(undefined)}
          finish={() => {
            if (focus && editing.remove) navigate("memories");
            if (offset && data?.items.length === 1) seek(Math.max(0, offset - 30));
            edit(undefined);
          }}
        />
      )}
    </>
  );
}
