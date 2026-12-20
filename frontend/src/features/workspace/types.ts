import type { Conversation } from "../../types";

export type MemoryScope = {
  mode: "universal" | "conversation" | "spaces" | "items" | "none";
  space_ids: string[];
  item_ids?: string[];
  edition: "current" | "first";
};

export type Options = {
  scope: MemoryScope;
  persona_id: string | null;
  include_global?: boolean;
  model_ids: string[];
  auto_route?: boolean;
  effort: "low" | "medium" | "high" | null;
  tools_enabled?: boolean | null;
  agent_mode?: boolean;
  agent_steps?: number;
  summaries_enabled?: boolean;
  recall_earlier?: boolean;
  graph_recall?: boolean;
  semantic: boolean;
  remember: boolean;
};

export type Appearance = { color: string; icon: string };
export type Space = Appearance & {
  id: string;
  name: string;
  description: string;
  keywords: string[];
  documents: number;
  episodes: number;
  facts?: number;
  updated_at: string;
  revision: number;
};
export type Trait = { label: string; enabled: boolean; source_message_id?: string | null };
export type Preferences = { revision: number; traits: Trait[]; defaults: Options | null; memory_enabled?: boolean };
export type Preset = Appearance & {
  updated_at: string;
  id: string;
  name: string;
  kind: "persona" | "workflow";
  instructions: string;
  traits: Trait[];
};
export type Model = {
  id: string; name: string; provider: string; host: string; group?: string; protocol?: string;
};
export function modelLabel(model: Model | undefined, server?: boolean, fallback = "不可用") {
  return server && model?.id === "local" ? "原文摘录" : model?.name ?? fallback;
}
export type Catalog = {
  models: Model[];
  default_id: string;
  agent_max_steps?: number;
  route_groups?: string[][];
  incomplete_services?: string[];
  search?: {
    provider: string; host: string | null; configured: boolean; max_results: number;
    timeout: number; require_confirmation: boolean; rewrite: boolean; fetch: boolean;
    max_pages?: number; allowed_count?: number; blocked_count?: number;
  };
  mcp_client?: boolean;
  mcp_servers?: { name: string; transport: string; status: string }[];
  embedding_host: string | null;
  embedding_dimensions?: number | null;
  rerank_protocol?: string | null;
  local_encoder?: string | null;
  rerank_host: string | null;
};
export type SelectedItem = Pick<Item, "id" | "title" | "version">;
export type WorkspaceTrace = {
  answer_origin?: "runtime";
  items?: SelectedItem[];
  options: Options;
  models: Model[];
  auto_choice?: { candidates: Model[]; selected: number; reason: string };
  spaces: Pick<Space, "name" | "id">[];
  persona: string | null;
  history_count?: number;
  summary_count?: number;
  earlier_ids?: string[];
  earlier_limited?: boolean;
  graph_recall?: boolean;
  graph_status?: "used" | "budget" | "fallback" | "off";
  graph_followup?: boolean;
  global_count?: number;
  episode_id?: string;
  capture_failed?: boolean;
  capture_skipped?: "no_result";
  auto_memory?: boolean;
  memory_failed?: boolean;
  memory_saved?: { id: string; label: string; action: "added" | "updated"; space_id: string | null }[];
};
export type Answer = Model & { content: string; primary?: boolean; error?: string; pending?: boolean };
export type Comparison = {
  models: Model[];
  completed: number;
  result: Answer | null;
  delta?: { id: string; text: string };
};
export type Page = "chat" | "memories" | "map" | "library" | "history" | "spaces" | "personas" | "workflows" | "settings";
export type Kind = "document" | "episode";
export type Item = {
  id: string;
  kind: Kind;
  title: string;
  tags: string[];
  version: number;
  updated_at: string;
  preview: string;
  document_id: string;
  source_type: string;
  source_uri: string | null;
  retrieval_mode: string;
  local_index?: boolean;
  chunk_count: number;
  message_id: string | null;
  first_message_id?: string | null;
  answer_index?: number | null;
  conversation_id: string | null;
  space_ids: string[];
  automatic_ids: string[];
  excluded_ids: string[];
};
export type ItemDetail = {
  item: Item;
  content: string;
  version: number;
  versions: { id: string; title: string; version: number; created_at: string; digest: string }[];
};
export type HistoryRow = Pick<Conversation, "id" | "title" | "updated_at"> & {
  original_title: string | null;
  platform: string;
  archived: boolean;
  snippet: string;
  count: number;
};
export type Paged<T> = { total: number; items: T[] };
export type Sheet =
  | { type: "space"; space?: Space }
  | { type: "traits" }
  | { type: "summaries"; id: string }
  | { type: "preference"; messageId: string; preview: string }
  | { type: "preset"; kind: Preset["kind"]; preset?: Preset }
  | {
      type: "add";
      mode: "upload" | "note" | "episode" | "web";
      ids?: string[];
      title?: string;
      content?: string;
      url?: string;
    }
  | { type: "detail"; id: string; query?: string; version?: number; start?: number; end?: number }
  | { type: "bookmark"; messageId: string; preview: string; ids: string[]; answer?: number }
  | { type: "attachment"; id: string; conversationId: string; start?: number; end?: number }
  | { type: "folder"; ids: string[] }
  | { type: "import" }
  | { type: "search" };

export const freshOptions = (): Options => ({
  scope: { mode: "universal", space_ids: [], edition: "current" },
  model_ids: [],
  effort: null,
  semantic: false,
  remember: false,
  persona_id: null,
});

export function toolsEnabled(opts: Options) {
  if (opts.scope.mode === "none" || opts.model_ids.includes("local")) return false;
  return opts.tools_enabled ?? !opts.model_ids.some((id) => id.startsWith("loop-"));
}

export function allowsGraphRecall(scope: MemoryScope) {
  return scope.edition === "current" &&
    (scope.mode === "universal" || scope.mode === "spaces" || scope.mode === "items");
}

export function agentLimit(catalog: Catalog | null): number {
  return Math.max(1, Math.min(12, catalog?.agent_max_steps ?? 6));
}

export function allowsAgent(opts: Options): boolean {
  return opts.scope.mode !== "none" && opts.model_ids.length === 1 &&
    !opts.auto_route && !opts.model_ids.includes("local");
}

// An invalid combination must turn the mode off, including when a saved
// conversation is restored or the user switches away and then switches back.
export function normalizeAgent(opts: Options, limit = 12): Options {
  if (!opts.agent_mode) return opts;
  if (!allowsAgent(opts) || opts.tools_enabled !== true) return { ...opts, agent_mode: false };
  const steps = Math.min(limit, Math.max(1, opts.agent_steps ?? 4));
  return steps === opts.agent_steps ? opts : { ...opts, agent_steps: steps };
}

export function sameScope(a: MemoryScope, b: MemoryScope) {
  return (
    a.mode === b.mode &&
    a.edition === b.edition &&
    [...(a.item_ids ?? [])].sort().join() === [...(b.item_ids ?? [])].sort().join() &&
    [...a.space_ids].sort().join() === [...b.space_ids].sort().join()
  );
}

export function spaceLabel(scope: MemoryScope, spaces: { id: string; name: string }[]) {
  if (scope.mode === "none") return "无记忆";
  if (scope.mode === "conversation") return "仅本对话";
  const label =
    scope.mode === "items"
      ? `已选 ${scope.item_ids?.length ?? 0} 份资料`
      : scope.mode === "universal"
        ? "通用"
        : scope.space_ids.map((id) => spaces.find((s) => id === s.id)?.name ?? "空间不可用").join(" / ");
  return label + (scope.edition === "first" ? " · 初版" : "");
}

export function selectionOptions(
  options: Options,
  ids: string[],
  edition: MemoryScope["edition"] = "current",
): Options {
  return { ...options, scope: { mode: "items", space_ids: [], item_ids: ids, edition }, remember: false };
}

export function toggle(values: string[], key: string) {
  return values.includes(key) ? values.filter((id) => id !== key) : [...values, key];
}
export const dateLabel = (time: string) =>
  new Date(time).toLocaleString("zh-CN", {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
export const errorText = (e: unknown) => (e instanceof Error ? e.message : "操作失败，请重试");
export const splitTags = (text: string) => [
  ...new Set(
    text
      .split(/[,，、\n]/)
      .map((t) => t.trim())
      .filter(Boolean),
  ),
];
