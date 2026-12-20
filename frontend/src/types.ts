import type { Options, MemoryScope, WorkspaceTrace, Answer, Comparison } from "./features/workspace/types";

export type Conversation = {
  memory_scope?: MemoryScope | null;
  last_workspace?: Options | null;
  fork_from?: string | null;
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
};

export type User = {
  id: string;
  username: string;
};

export type AuthResponse = {
  token: string;
  user: User;
  expires_at: string;
};

export type Message = {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  created_at: string;
  metadata?: Record<string, unknown>;
  metadata_?: Record<string, unknown>;
};

export type MessageWindow = {
  total: number;
  offset: number;
  items: Message[];
  matches: number[];
  earlier_tools: Pick<Message, "id" | "role" | "content" | "metadata">[];
};

export type ToolManifest = {
  name: string;
  description: string;
  permission: string;
  provider: "local_plugin" | "mcp_server" | string;
  provider_tool_id?: string | null;
  transport: string;
  server_name?: string | null;
  requires_confirmation: boolean;
  enabled: boolean;
  parameters: Record<string, unknown>;
  timeout_seconds: number;
  output_strategy: Record<string, unknown>;
};

export type KnowledgeDocument = {
  id: string;
  conversation_id: string | null;
  title: string;
  source_type: string;
  status: string;
  retrieval_mode?: string;
  created_at: string;
};

export type Citation = {
  source_number?: number;
  document_id: string;
  title: string;
  chunk_index: number;
  content: string;
  source_type?: string;
  source_uri?: string | null;
  retrieval_method?: string;
  metadata?: {
    item_id?: string;
    memory_id?: string;
    recorded_at?: string;
    retired_at?: string | null;
    via_memory_id?: string;
    source_message_id?: string;
    conversation_id?: string;
    revision?: number;
    local_rank?: number;
    attachment?: boolean;
    version?: number;
    start_char?: number;
    end_char?: number;
    graph_step?: 1 | 2;
    graph_predicate?: string;
    retrieval_context?: string;
    selection_method?: string;
    truncated?: boolean;
    reranker?: string;
    rerank_status?: string;
  };
};

export type McpServer = {
  name: string;
  transport: string;
  status: "connected" | "disconnected" | "error" | "disabled" | string;
  tool_count: number;
  registered_tool_count?: number;
  discovery_mode?: "background" | "on-demand";
  checking?: boolean;
  discovered?: boolean;
  discovery_ms?: number | null;
  resource_count: number;
  prompt_count: number;
  protocol_version?: string | null;
  last_checked_at?: string | null;
  error?: string;
};

export type McpResource = {
  server_name: string;
  uri: string;
  name?: string;
  mimeType?: string;
};

export type McpPrompt = {
  server_name: string;
  name: string;
  description?: string;
  arguments?: { name: string; required?: boolean }[];
};

export type Task = {
  id: string;
  conversation_id: string | null;
  schedule_id: string | null;
  name: string;
  kind: "manual" | "agent" | string;
  input: Record<string, unknown>;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled" | "stale" | string;
  progress: number;
  error: string | null;
  result: Record<string, unknown> | null;
  trace_id: string | null;
  idempotency_key: string | null;
  attempt_count: number;
  max_attempts: number;
  next_attempt_at: string | null;
  heartbeat_at: string | null;
  lease_expires_at: string | null;
  timeout_seconds?: number;
  deadline_at?: string | null;
  replay_blocked_at?: string | null;
  replay_blocked_reason?: string | null;
  metadata?: Record<string, unknown>;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
};

export type TaskSchedule = {
  workspace?: WorkspaceTrace | null;
  id: string;
  conversation_id: string | null;
  name: string;
  prompt: string;
  schedule_kind: "once" | "interval" | "daily";
  timezone: string;
  run_at: string | null;
  interval_seconds: number | null;
  daily_time: string | null;
  max_attempts: number;
  next_run_at: string | null;
  last_run_at: string | null;
  last_task_id: string | null;
  misfire_grace_seconds?: number;
  last_dispatch_status?: string | null;
  last_dispatch_at?: string | null;
  last_dispatch_error?: string | null;
  enabled: boolean;
  created_at: string;
  updated_at: string;
};

export type TaskScheduleCreateInput = {
  workspace?: Options;
  prompt: string;
  conversation_id: string | null;
  schedule_kind: TaskSchedule["schedule_kind"];
  timezone: string;
  run_at?: string;
  interval_minutes?: number;
  daily_time?: string;
  max_attempts: number;
};

export type AgentRun = {
  id: string;
  step: number;
  limit: number;
  completed: number;
  stage: "approval" | "executing" | "finished";
  stop_code?: string | null;
};

export type AgentPlanData = {
  agent_run?: AgentRun;
  stop_code?: string | null;
  no_tool: boolean;
  tool_name: string | null;
  provider?: string;
  provider_tool_id?: string | null;
  server_name?: string | null;
  arguments: Record<string, unknown>;
  reason: string;
  requires_confirmation: boolean;
};

export type ActionReview = {
  permission: string;
  transport: string;
  service?: string;
  host?: string;
};

export type ToolCallData = {
  review?: ActionReview;
  confirmed_approval_id?: string;
  search_enrichment?: boolean;
  step?: number;
  source?: string;
  tool_name: string;
  provider?: string;
  provider_tool_id?: string | null;
  server_name?: string | null;
  arguments: Record<string, unknown>;
  reason?: string;
  trace_id?: string;
  requires_confirmation?: boolean;
};

export type ToolResultData = {
  approval_required?: boolean;
  tool_name: string;
  provider?: string;
  provider_tool_id?: string | null;
  server_name?: string | null;
  status: string;
  output?: unknown;
  output_summary?: string | null;
  error?: string | null;
  duration_ms: number;
  trace_id?: string;
};

export type StreamEvent =
  | { event: "status"; data: { label: string; model?: string; conversation_id?: string; comparison?:Comparison; step?: number; limit?: number; server?: string } }
  | { event: "token"; data: { text: string } }
  | { event: "plan"; data: AgentPlanData }
  | { event: "tool_call"; data: ToolCallData }
  | { event: "tool_result"; data: ToolResultData }
  | { event: "error"; data: { message: string; trace_id?: string } }
  | {
      event: "done";
      data: {
        conversation_id: string;
        citations: Citation[];
        tool_calls?: unknown[];
        web_sources?: unknown[];
        resolves_approval_id?: string;
        agent_run?: AgentRun;
        mcp_resources?: McpResource[];
        mcp_prompts?: McpPrompt[];
        trace_id?: string;
        model_route?: Record<string, unknown>;
        workspace?: WorkspaceTrace;
        answers?: Answer[];
      };
    };
