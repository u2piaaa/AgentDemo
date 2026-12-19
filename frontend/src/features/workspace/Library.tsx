import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  Archive,
  ArrowRight,
  Bookmark,
  Check,
  ChevronRight,
  Clock3,
  LayoutGrid,
  CirclePlus,
  FilePlus2,
  Files,
  FileText,
  FolderOpen,
  FolderPlus,
  Globe2,
  History,
  Layers3,
  MessageSquarePlus,
  NotebookPen,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  SquarePen,
  Tags,
  type LucideIcon,
} from "lucide-react";
import { currentSessionSignal, workspaceApi } from "../../api";
import { AddComparison, ComparisonShelf, type ComparisonList } from "./ComparisonShelf";
import { SearchPreview } from "./DocumentReader";
import { Timeline } from "./SpaceTopics";
import { KnowledgeMap } from "./KnowledgeMap";
import { TrackingButton } from "./FolderUpdates";
import { FolderPath, ManageSelection, type Facets } from "./LibraryTools";
import { dateLabel, selectionOptions, toggle, type Item, type Kind, type Paged, type Space } from "./types";
import { useAction, useResource, useWorkspace } from "./Workspace";
import { Emblem, Empty, Pages, SearchBox, Status } from "./Shared";

export function PageHeading({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: string;
  children?: React.ReactNode;
}) {
  return (
    <div className="page-heading">
      <div>
        <h2>{title}</h2>
        {subtitle && <p>{subtitle}</p>}
      </div>
      <div className="row-actions">{children}</div>
    </div>
  );
}
export function SourceActions({ ids = [] }: { ids?: string[] }) {
  const { open } = useWorkspace();
  return (
    <>
      <button className="secondary-action" onClick={() => open({ type: "add", mode: "note", ids })}>
        <NotebookPen size={16} />
        写笔记
      </button>
      <button className="primary-action" onClick={() => open({ type: "add", mode: "upload", ids })}>
        <Plus size={17} />
        导入资料
      </button>
    </>
  );
}

const typeLabels: Record<string, string> = {
  note: "笔记",
  text: "TXT",
  markdown: "Markdown",
  conversation: "对话收藏",
  excerpt: "对话摘录",
  dialogue: "问答",
  web: "网页",
  import: "导入",
};
export function SourceCard({
  item,
  query = "",
  checked,
  select,
}: {
  item: Item;
  query?: string;
  checked?: boolean;
  select?: () => void;
}) {
  const { open, spaces, server } = useWorkspace();
  const Icon = item.kind === "episode" ? Bookmark : item.source_type === "web" ? Globe2 : FileText;
  return (
    <article className={`source-card${checked ? " selected" : ""}`}>
      {select && (
        <label className="pick-source">
          <input type="checkbox" checked={!!checked} onChange={select} aria-label={`选择 ${item.title}`} />
        </label>
      )}
      <button
        className="source-open"
        onClick={() => open({ type: "detail", id: item.id, query: query.trim() })}
      >
        <span className="source-heading">
          <span className={`file-icon ${item.kind}`}>
            <Icon size={19} />
          </span>
          <span className="file-name">
            <strong>{item.title}</strong>
            <small>
              {typeLabels[item.source_type] ?? item.source_type.toUpperCase()} · {dateLabel(item.updated_at)}
            </small>
          </span>
          <ChevronRight size={16} />
        </span>
        {item.source_uri?.startsWith("upload:") && item.source_uri.includes("/") && (
          <span className="folder-label" title={item.source_uri.slice(7)}>
            <FolderOpen size={14} />
            <span>{item.source_uri.slice(7, item.source_uri.lastIndexOf("/"))}</span>
          </span>
        )}
        <span className="excerpt">
          <SearchPreview text={item.preview} query={query} />
        </span>
        <span className="source-tags">
          {spaces
            .filter((s) => item.space_ids.includes(s.id))
            .map((s) => (
              <span key={s.id} className="mini-label" data-hue={s.color}>
                {item.automatic_ids.includes(s.id) && <Tags size={12} />}
                {s.name}
              </span>
            ))}
          {item.tags.map((t) => (
            <span key={t} className="mini-label">
              #{t}
            </span>
          ))}
        </span>
        <span className="source-tail">
          <span>
            <Check size={13} />
            {item.retrieval_mode === "hybrid" ? "混合索引" : item.local_index ? (server ? "服务器语义" : "本机语义") : "可检索"}
          </span>
          {item.chunk_count} 段 · v{item.version}
        </span>
      </button>
    </article>
  );
}

const filters: { value: "" | Kind; title: string; icon: LucideIcon }[] = [
  { value: "", title: "全部资料", icon: Layers3 },
  { value: "document", title: "文档", icon: Files },
  { value: "episode", title: "记忆片段", icon: Bookmark },
];
const step = 24;
type LibraryProps = {
  space?: Space;
  initialKind?: Kind | "";
  initialQuery?: string;
};

export function Library(props: LibraryProps) {
  const session = currentSessionSignal();
  const [generation, reset] = useState(0);
  useLayoutEffect(() => {
    const leave = () => reset(i => i + 1);
    session.addEventListener("abort", leave, { once: true });
    return () => session.removeEventListener("abort", leave);
  }, [session]);
  if (session.aborted) return null;
  return <ScopedLibrary key={generation + "/" + (props.space?.id ?? "")} {...props} />;
}

function ScopedLibrary(props: LibraryProps) {
  // Keep only document references across tabs. Page selections are deliberately
  // separate because they also drive bulk membership, tag and deletion actions.
  const [items, change] = useState<ComparisonList["items"]>([]);
  return <LibraryPage key={JSON.stringify([props.initialKind, props.initialQuery])}
    {...props} comparison={{ items, change }} />;
}

function LibraryPage({ space, initialKind = "", initialQuery = "", comparison }: LibraryProps & {
  comparison: ComparisonList;
}) {
  const { revision, refresh, spaces, notify, open, options, compose } = useWorkspace();
  const [kind, setKind] = useState<Kind | "">(initialKind);
  const [query, setQuery] = useState(initialQuery);
  const [scope, setScope] = useState(space?.id ?? "");
  const [checked, mark] = useState<{ revision: number; ids: string[] }>();
  const [target, setTarget] = useState(space?.id ?? "");
  const [folder, setFolder] = useState("");
  const [tag, setTag] = useState("");
  const [offset, setOffset] = useState(0);
  const shelf = useRef<HTMLElement>(null);
  const adding = useRef(false);
  useLayoutEffect(() => {
    if (adding.current) shelf.current?.focus();
    adding.current = false;
  }, [comparison.items]);
  const action = useAction();
  const params = new URLSearchParams({ q: query, limit: String(step), offset: String(offset) });
  params.set("facets", "true");
  if (folder) params.set("folder", folder);
  if (tag) params.set("tag", tag);
  if (kind) params.set("kind", kind);
  if (scope === "unfiled") params.set("unfiled", "true");
  else if (scope) params.set("space_id", scope);
  const { data, loading, error } = useResource<Paged<Item> & Facets>(
    "items?" + params,
    revision,
    query ? 220 : 0,
  );
  const selected = data && !loading && !error && checked?.revision === revision
    ? checked.ids.filter(id => data.items.some(row => row.id === id)) : [];
  const pick = (ids: string[]) => mark(ids.length ? { revision, ids } : undefined);
  const page = (value: number) => {
    setOffset(value);
    pick([]);
    action.setError("");
  };
  useEffect(() => {
    if (!data || error) mark(undefined);
    if (data && !data.items.length && offset) page(0);
  }, [data, error, offset]);
  function bulk(mode: "exclude" | "link" | "reset") {
    void action.run(async () => {
      await workspaceApi("membership", "POST", { item_ids: selected, space_id: target, action: mode });
      notify(`已更新 ${selected.length} 份资料的归属`);
      pick([]);
      refresh();
    });
  }
  return (
    <>
      {!space && (
        <PageHeading title="资料库" subtitle="文档、笔记和对话中保存的片段">
          <TrackingButton ids={scope && scope !== "unfiled" ? [scope] : []} />
          <SourceActions ids={scope && scope !== "unfiled" ? [scope] : []} />
        </PageHeading>
      )}
      <div className="library-filters">
        <SearchBox
          label="搜索标题、正文和标签"
          value={query}
          change={(s) => {
            setQuery(s);
            page(0);
          }}
        />
        {!space && (
          <select
            aria-label="按空间筛选"
            value={scope}
            onChange={(e) => {
              comparison.change([]);
              setScope(e.target.value);
              setFolder("");
              setTag("");
              page(0);
            }}
          >
            <option value="">所有空间</option>
            <option value="unfiled">未分配</option>
            {spaces.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
        )}
        <button className="icon-button" title="刷新" aria-label="刷新" onClick={refresh}>
          <RefreshCw size={16} />
        </button>
      </div>
      <div className="list-toolbar">
        {!space && (
          <div className="chip-group">
            {filters.map((f) => (
              <button
                key={f.value}
                className="filter-chip"
                aria-pressed={kind === f.value}
                onClick={() => {
                  setKind(f.value);
                  if (f.value === "episode") setFolder("");
                  page(0);
                }}
              >
                <f.icon size={15} />
                {f.title}
              </button>
            ))}
          </div>
        )}
        {(tag || (data?.tags && Object.keys(data.tags).length > 0)) && (
          <select
            aria-label="按标签筛选"
            className="tag-select"
            value={tag}
            onChange={(e) => {
              setTag(e.target.value);
              page(0);
            }}
          >
            <option value="">所有标签</option>
            {tag && (!data || !Object.hasOwn(data.tags, tag)) && <option value={tag}>{tag}</option>}
            {Object.entries(data?.tags ?? {}).map(([name, count]) => (
              <option value={name} key={name}>
                #{name} · {count}
              </option>
            ))}
          </select>
        )}
        {data && <span className="muted">{data.total} 项</span>}
        {!!data?.items.length && (
          <button
            className="text-link"
            onClick={() => pick(selected.length ? [] : data.items.map((i) => i.id))}
          >
            {selected.length ? "取消选择" : "全选本页"}
          </button>
        )}
        {kind === "episode" && (
          <button
            className="text-link"
            onClick={() =>
              open({ type: "add", mode: "episode", ids: scope && scope !== "unfiled" ? [scope] : [] })
            }
          >
            <Plus size={15} />
            手写片段
          </button>
        )}
      </div>
      {kind !== "episode" && (
        <FolderPath
          path={folder}
          folders={data?.folders}
          go={(value) => {
            setFolder(value);
            page(0);
          }}
        />
      )}
      {!!comparison.items.length && (
        <ComparisonShelf key={JSON.stringify([scope, revision, comparison.items])}
          list={comparison} scope={scope} element={shelf} />
      )}
      {!!selected.length && data && (
        <div className="selection-bar">
          <strong>已选 {selected.length} 项</strong>
          <AddComparison key={JSON.stringify(selected)} list={comparison}
            selected={selected.map(id => data.items.find(row => row.id === id)!)}
            disabled={action.busy} clear={() => { adding.current = true; pick([]); }} />
          <button
            className="text-link"
            disabled={action.busy || selected.length > 8}
            onClick={() => compose(selectionOptions(options, selected), "")}
          >
            <MessageSquarePlus size={16} /> {selected.length > 8 ? "提问最多选 8 份" : "就选中资料提问"}
          </button>
          {spaces.length ? (
            <>
              <select aria-label="目标空间" value={target} onChange={(e) => setTarget(e.target.value)}>
                <option value="" disabled>
                  选择空间
                </option>
                {spaces.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
              <button className="text-link" disabled={!target || action.busy} onClick={() => bulk("link")}>
                加入
              </button>
              <button className="text-link" disabled={!target || action.busy} onClick={() => bulk("exclude")}>
                排除
              </button>
              <button className="text-link" disabled={!target || action.busy} onClick={() => bulk("reset")}>
                恢复自动匹配
              </button>
            </>
          ) : (
            <button className="text-link" onClick={() => open({ type: "space" })}>
              新建空间
            </button>
          )}
          <ManageSelection ids={selected} disabled={action.busy} clear={() => pick([])} />
        </div>
      )}
      <Status loading={loading} error={error || action.error} />
      {data &&
        (data.items.length ? (
          <div className="source-grid">
            {data.items.map((item) => (
              <SourceCard
                key={item.id}
                item={item}
                query={query}
                checked={selected.includes(item.id)}
                select={() => pick(toggle(selected, item.id))}
              />
            ))}
          </div>
        ) : (
          <Empty
            icon={query || tag || folder ? Search : kind === "episode" ? Bookmark : Archive}
            title={
              query || tag || folder
                ? "没有匹配的资料"
                : kind === "episode"
                  ? "还没有记忆片段"
                  : "这里还没有资料"
            }
          >
            <p>
              {query || tag || folder
                ? "试试其他关键词、标签或目录。"
                : kind === "episode"
                  ? "在回答下方点收藏，或直接写下需要记住的事。"
                  : "导入本地文件或写一份笔记，就可以在新对话中查找原文。"}
            </p>
            {!query && (
              <button
                className="secondary-action"
                onClick={() =>
                  open({
                    type: "add",
                    mode: kind === "episode" ? "episode" : "upload",
                    ids: scope && scope !== "unfiled" ? [scope] : [],
                  })
                }
              >
                <CirclePlus size={16} />
                {kind === "episode" ? "新建片段" : "添加资料"}
              </button>
            )}
          </Empty>
        ))}
      {data && <Pages total={data.total} step={step} offset={offset} change={page} />}
    </>
  );
}

function Overview({ space, filter }: { space: Space; filter: (query: string) => void }) {
  const { revision } = useWorkspace();
  const [timeline, setTimeline] = useState(false);
  const { data, error, loading } = useResource<Paged<Item>>(`items?space_id=${space.id}&limit=60`, revision);
  const tags = new Map<string, number>();
  data?.items.flatMap((item) => item.tags).forEach((tag) => tags.set(tag, (tags.get(tag) ?? 0) + 1));
  return (
    <>
      <div className="space-summary">
        <div>
          <Files size={19} />
          <span>文档</span>
          <strong>{space.documents}</strong>
        </div>
        <div>
          <Bookmark size={19} />
          <span>记忆与片段</span>
          <strong>{(space.facts ?? 0) + space.episodes}</strong>
        </div>
        <div>
          <History size={19} />
          <span>最近更新</span>
          <strong>{dateLabel(space.updated_at)}</strong>
        </div>
      </div>
      {!!space.keywords.length && (
        <div className="topic-line">
          <span>匹配关键词</span>
          {space.keywords.map((k) => (
            <button key={k} className="filter-chip" onClick={() => filter(k)}>
              {k}
            </button>
          ))}
        </div>
      )}
      {!!tags.size && (
        <div className="topic-line">
          <span>近期标签</span>
          {[...tags]
            .sort((a, b) => b[1] - a[1])
            .slice(0, 14)
            .map(([t, count]) => (
              <button key={t} className="filter-chip" onClick={() => filter(t)}>
                #{t} · {count}
              </button>
            ))}
        </div>
      )}
      <KnowledgeMap key={space.id} embedded space={space.id} />
      <div className="section-heading">
        <h3>最近更新</h3>
        {!!data?.total && (
          <button className="text-link timeline-toggle" onClick={() => setTimeline(!timeline)}>
            {timeline ? (
              <>
                <LayoutGrid size={16} />
                卡片视图
              </>
            ) : (
              <>
                <Clock3 size={16} />
                时间线
              </>
            )}
          </button>
        )}
        <SourceActions ids={[space.id]} />
      </div>
      <Status loading={loading} error={error} />
      {data &&
        (data.total ? (
          timeline ? (
            <Timeline items={data.items} />
          ) : (
            <div className="source-grid">
              {data.items.slice(0, 12).map((item) => (
                <SourceCard item={item} key={item.id} />
              ))}
            </div>
          )
        ) : (
          <Empty title="往这个空间添加第一份资料" icon={FolderOpen}>
            <p>也可以在资料库中选择已有内容，加入这个空间。</p>

          </Empty>
        ))}
      {data && data.total > (timeline ? 60 : 12) && (
        <button className="text-link more-sources" onClick={() => filter("")}>
          查看全部 {data.total} 项 <ArrowRight size={15} />
        </button>
      )}
    </>
  );
}

export function Spaces() {
  const { spaces, spaceId, open, compose, options, navigate, catalog } = useWorkspace();
  const space = spaces.find((s) => s.id === spaceId);
  const [tab, setTab] = useState<"overview" | Kind | "">("overview");
  const [query, setQuery] = useState("");
  if (!space)
    return (
      <>
        <PageHeading title="我的空间" subtitle="按项目管理资料，提问时可以单选或多选">
          <button className="primary-action" onClick={() => open({ type: "space" })}>
            <FolderPlus size={17} />
            新建空间
          </button>
        </PageHeading>
        {spaceId && catalog && <p className="inline-error">原空间不可用，请选择其他空间。</p>}
        {!spaceId && <KnowledgeMap embedded />}
        <div className="section-heading"><h3>项目空间</h3></div>
        <div className="catalog-grid">
          {spaces.map((s) => (
            <article className="catalog-card" key={s.id}>
              <button className="catalog-main" onClick={() => navigate("spaces", s.id)}>
                <Emblem item={s} size={22} />
                <strong>{s.name}</strong>
                <span>{s.description || "未填写描述"}</span>
                <small>
                  {s.documents} 份文档 · {s.episodes} 条片段 · {s.facts ?? 0} 条记忆
                </small>
              </button>
              <button
                className="icon-button edit-option"
                aria-label={"编辑 " + s.name}
                onClick={() => open({ type: "space", space: s })}
              >
                <Pencil size={16} />
              </button>
            </article>
          ))}
          {!spaces.length && <p className="muted">新建项目空间后，可按名称和关键词自动归类。</p>}
        </div>
      </>
    );
  return (
    <>
      <button className="text-link breadcrumb" onClick={() => navigate("spaces")}>
        我的空间 <ChevronRight size={14} />
      </button>
      <div className="active-space">
        <Emblem item={space} size={24} />
        <PageHeading title={space.name} subtitle={space.description}>
          <button className="secondary-action" onClick={() => open({ type: "space", space })}>
            <SquarePen size={16} />
            编辑空间
          </button>
          <button
            className="primary-action"
            onClick={() =>
              compose(
                {
                  ...options,
                  remember: false,
                  scope: { mode: "spaces", space_ids: [space.id], edition: "current" },
                },
                "",
              )
            }
          >
            <MessageSquarePlus size={16} />
            在这里提问
          </button>
        </PageHeading>
      </div>
      <div className="work-tabs">
        {([{ value: "overview", title: "概览", icon: ArrowRight }, ...filters] as const).map((t) => (
          <button
            key={t.value}
            aria-pressed={tab === t.value}
            onClick={() => {
              setTab(t.value);
              setQuery("");
            }}
          >
            {t.title}
            {t.value === "document"
              ? ` ${space.documents}`
              : t.value === "episode"
                ? ` ${space.episodes}`
                : ""}
          </button>
        ))}
      </div>
      {tab === "overview" ? (
        <Overview
          space={space}
          filter={(q) => {
            setQuery(q);
            setTab("");
          }}
        />
      ) : (
        <Library space={space} initialKind={tab} initialQuery={query} />
      )}
    </>
  );
}
