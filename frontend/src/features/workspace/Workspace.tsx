import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { workspaceApi } from "../../api";
import type { LocalIdentity } from "./useLocalAccount";
import { bodyRoute } from "./bodyLink";
import { FolderTracker } from "./folderTracker";
import type { Conversation } from "../../types";
import {
  agentLimit,
  normalizeAgent,
  errorText,
  freshOptions,
  type Catalog,
  type Options,
  type Page,
  type Preferences,
  type Preset,
  type SelectedItem,
  type Sheet,
  type Space,
} from "./types";

export const labels: Record<Page, string> = {
  chat: "对话",
  library: "资料库",
  map: "知识图谱",
  memories: "长期记忆",
  spaces: "我的空间",
  history: "对话历史",
  personas: "个人画像",
  workflows: "常用应用",
  settings: "工作区设置",
};
function readLocation() {
  const [slug, id] = location.hash.slice(1).split("/");
  const page: Page = Object.hasOwn(labels, slug) ? (slug as Page) : "chat";
  const spaceId = ["spaces", "map", "memories"].includes(page) && /^[a-f0-9-]{36}$/.test(id) ? id : "";
  return { page, spaceId, mapEntry: page === "map" ? bodyRoute(location.hash, spaceId) : undefined };
}

export function useWorkspaceState(userId?: string) {
  const [{ page, spaceId, mapEntry }, setLocation] = useState(readLocation);
  const [historyFocus, focusHistory] = useState<{
    query: string;
    id: string;
    imported?: boolean;
    first?: string | null;
    last?: string | null;
    answer?: number | null;
  } | null>(null);
  const [sheet, open] = useState<Sheet | null>(null);
  const [notice, notify] = useState("");
  const [revision, setRevision] = useState(0);
  const [spaces, setSpaces] = useState<Space[]>([]);
  const [presets, setPresets] = useState<Preset[]>([]);
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [preferences, setPreferences] = useState<Preferences>({ revision: 0, traits: [], defaults: null });
  const [chosen, choose] = useState<Options | null>(null);
  const setOptions = useCallback((next: Options | null) => choose(next && normalizeAgent(next)), []);
  const options = chosen ?? preferences.defaults ?? freshOptions();
  const [loadError, setLoadError] = useState("");
  const refresh = useCallback(() => setRevision((n) => n + 1), []);
  const tracker = useMemo(() => new FolderTracker(refresh), [refresh, userId]);
  useEffect(() => {
    window.addEventListener("pagehide", tracker.stop);
    return () => {
      window.removeEventListener("pagehide", tracker.stop);
      tracker.stop();
    };
  }, [tracker]);
  const owner = useRef(userId);
  owner.current = userId;
  const go = useCallback((next: Page, id = "") => {
    const hash = "#" + next + (id ? "/" + id : "");
    if (location.hash !== hash) history.pushState(null, "", hash);
    open(null);
    if (next !== "history") focusHistory(null);
    setLocation({ page: next, spaceId: id, mapEntry: undefined });
  }, []);
  useEffect(() => {
    function back() {
      setLocation(readLocation());
      open(null);
    }
    window.addEventListener("hashchange", back);
    return () => window.removeEventListener("hashchange", back);
  }, []);
  const clearOwner = useCallback(() => {
    open(null);
    focusHistory(null);
    setSpaces([]);
    setPresets([]);
    setCatalog(null);
    setOptions(null);
    setPreferences({ revision: 0, traits: [], defaults: null });
    notify("");
    setLoadError("");
  }, []);
  useEffect(() => {
    if (!userId) clearOwner();
  }, [userId, clearOwner]);
  useEffect(() => {
    if (!userId) return;
    const controller = new AbortController();
    const read = <T,>(url: string) => workspaceApi<T>(url, "GET", undefined, controller.signal);
    Promise.all([
      read<Space[]>("spaces"),
      read<Preset[]>("presets"),
      read<Catalog>("models"),
      read<Preferences>("preferences"),
    ])
      .then(([items, profiles, models, prefs]) => {
        if (controller.signal.aborted || owner.current !== userId) return;
        setSpaces(items);
        setPresets(profiles);
        setCatalog(models);
        setPreferences(prefs);
        setLoadError("");
      })
      .catch((e) => {
        if (!controller.signal.aborted) setLoadError(errorText(e));
      });
    return () => controller.abort();
  }, [userId, revision]);
  useEffect(() => {
    if (!notice) return;
    const id = window.setTimeout(() => notify(""), 3800);
    return () => window.clearTimeout(id);
  }, [notice]);
  useEffect(() => {
    function keyboard(e: KeyboardEvent) {
      if (!userId || !(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== "k" || sheet) return;
      e.preventDefault();
      open({ type: "search" });
    }
    window.addEventListener("keydown", keyboard);
    return () => window.removeEventListener("keydown", keyboard);
  }, [sheet, userId]);
  const effective = normalizeAgent(
    !options.model_ids.length && catalog ? { ...options, model_ids: [catalog.default_id] } : options,
    agentLimit(catalog),
  );
  const modelIds = effective.model_ids;
  const params = new URLSearchParams({ edition: effective.scope.edition });
  effective.scope.item_ids?.forEach((id) => params.append("ids", id));
  const selection = useResource<SelectedItem[]>(
    userId && effective.scope.mode === "items" ? "items/selection?" + params : null,
    revision,
  );
  const unavailable =
    !!catalog &&
    (selection.loading ||
      !!selection.error ||
      effective.scope.space_ids.some((id) => !spaces.find((s) => s.id === id)) ||
      modelIds.some((id) => !catalog.models.some((m) => m.id === id)) ||
      (!!effective.auto_route &&
        !catalog.route_groups?.some((g) => modelIds.every((id) => g.includes(id)))) ||
      (!!effective.persona_id && !presets.some((p) => p.id === effective.persona_id)));
  return {
    page,
    clearOwner,
    spaceId,
    mapEntry,
    sheet,
    open,
    tracker,
    historyFocus,
    focusHistory,
    notice,
    notify,
    revision,
    refresh,
    go,
    spaces,
    presets,
    catalog,
    options: effective,
    explicitOptions: chosen,
    preferences,
    setOptions,
    loadError,
    unavailable,
    selection,
    local: modelIds.includes("local"),
  };
}

export type Workspace = ReturnType<typeof useWorkspaceState> & {
  server?: boolean;
  identity?: LocalIdentity;
  navigate: (next: Page, spaceId?: string) => void;
  compose: (options: Options, prompt?: string) => void;
  selectChat: (id: string) => void;
  resume: (conversation: Conversation) => void;
  refreshChats: (deleted?: string) => Promise<void>;
  detach: (id: string) => void;
  usePreset: (preset: Pick<Preset, "instructions" | "kind"> & { id?: string }) => void;
};
export const WorkspaceContext = createContext<Workspace | null>(null);
export function useWorkspace() {
  const value = useContext(WorkspaceContext);
  if (!value) throw new Error("WorkspaceContext missing");
  return value;
}

/** Prevent a slow previous search, account or open item from replacing the current selection. */
export function useResource<T>(path: string | null, revision = 0, delay = 0) {
  const [result, setResult] = useState<{ key: string; value?: T; error?: string }>();
  const key = `${revision}:${path}`;
  useEffect(() => {
    if (!path) {
      setResult(undefined);
      return;
    }
    const controller = new AbortController();
    const id = window.setTimeout(() => {
      workspaceApi<T>(path, "GET", undefined, controller.signal)
        .then((value) => {
          if (!controller.signal.aborted) setResult({ key, value });
        })
        .catch((e) => {
          if (!controller.signal.aborted) setResult({ key, error: errorText(e) });
        });
    }, delay);
    return () => {
      window.clearTimeout(id);
      controller.abort();
    };
  }, [path, key, delay]);
  const current = result?.key === key ? result : undefined;
  return { data: current?.value, loading: !!path && !current, error: current?.error };
}

export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef(false);
  async function run(action: () => Promise<void>) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
      pending.current = false;
    }
  }
  return { busy, error, run, setError };
}
