import { lazy, Suspense } from "react";
import {
  Files,
  Network,
  BrainCircuit,
  FolderPlus,
  History as HistoryIcon,
  Layers3,
  LayoutGrid,
  Plus,
  Search,
  UserRound,
  Wand2,
} from "lucide-react";
import { Emblem, Status } from "./Shared";
import { labels, useWorkspace } from "./Workspace";

const Page = lazy(() => import("./Panels").then((mod) => ({ default: mod.WorkspacePage })));
const Editor = lazy(() => import("./Panels").then((mod) => ({ default: mod.Editor })));

export function WorkspacePage(props: { showMenu: () => void; compact: boolean }) {
  return (
    <Suspense fallback={<Status loading />}>
      <Page {...props} />
    </Suspense>
  );
}

export function Sheets() {
  const { sheet, notice } = useWorkspace();
  if (sheet)
    return (
      <Suspense
        fallback={
          <div className="work-toast" role="status">
            正在打开…
          </div>
        }
      >
        <Editor key={sheet.type} />
      </Suspense>
    );
  if (notice)
    return (
      <div className="work-toast" role="status">
        {notice}
      </div>
    );
  return null;
}

export function WorkspaceNav() {
  const { page, spaces, spaceId, navigate, open } = useWorkspace();
  return (
    <nav className="memory-nav" aria-label="记忆工作区">
      <button className="nav-row" onClick={() => open({ type: "search" })}>
        <Search />
        搜索<kbd>Ctrl K</kbd>
      </button>
      {(
        [
          ["library", Files],
          ["memories", BrainCircuit],
          ["map", Network],
          ["history", HistoryIcon],
          ["personas", UserRound],
          ["workflows", LayoutGrid],
        ] as const
      ).map(([key, Icon]) => (
        <button
          className="nav-row"
          key={key}
          aria-current={page === key ? "page" : undefined}
          onClick={() => navigate(key)}
        >
          <Icon />
          {labels[key]}
        </button>
      ))}
      <div className="nav-section">
        <button
          className="nav-row"
          aria-current={page === "spaces" && !spaceId ? "page" : undefined}
          onClick={() => navigate("spaces")}
        >
          <Layers3 />
          我的空间
        </button>
        <button
          className="icon-button"
          title="新建空间"
          aria-label="新建空间"
          onClick={() => open({ type: "space" })}
        >
          <Plus size={17} />
        </button>
      </div>
      {spaces.map((space) => (
        <button
          key={space.id}
          className="nav-row space-link"
          onClick={() => navigate("spaces", space.id)}
          aria-current={page === "spaces" && spaceId === space.id ? "page" : undefined}
          title={space.name}
        >
          <Emblem item={space} size={16} />
          <span>{space.name}</span>
          <small>{space.documents + space.episodes + (space.facts ?? 0)}</small>
        </button>
      ))}
      {!spaces.length && (
        <button className="nav-row space-link first-space" onClick={() => open({ type: "space" })}>
          <FolderPlus size={15} />
          创建第一个空间
        </button>
      )}
    </nav>
  );
}

export function QuickStart() {
  const { open, navigate, options } = useWorkspace();
  return (
    <div className="first-actions" aria-label="快速开始">
      {options.scope.mode !== "universal" && options.scope.mode !== "spaces" ? (
        <button type="button" onClick={() => navigate("library")}>
          <Files />
          选资料提问
        </button>
      ) : (
        <button
          type="button"
          onClick={() => open({ type: "add", mode: "upload", ids: options.scope.space_ids })}
        >
          <Files />
          导入资料
        </button>
      )}
      <button type="button" onClick={() => navigate("history")}>
        <HistoryIcon />
        接续对话
      </button>
      <button type="button" onClick={() => navigate("workflows")}>
        <Wand2 />
        使用应用
      </button>
    </div>
  );
}
