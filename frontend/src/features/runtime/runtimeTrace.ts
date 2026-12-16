import type {
  ActionReview,
  AgentPlanData,
  AgentRun,
  Citation,
  Message,
  StreamEvent,
  ToolResultData
} from "../../types";

export type DraftMessage = Pick<Message, "role" | "content"> & {
  id: string;
  metadata?: Record<string, unknown>;
  metadata_?: Record<string, unknown>;
};

export type ToolStatus = "running" | "success" | "failed" | "timeout" | "blocked" | "cancelled" | "approved" | "skipped";
export type ConfirmationDecision = "pending" | "confirmed" | "cancelled" | "skipped";

export type ToolTrace = {
  id: string;
  tool_name: string;
  provider?: string;
  provider_tool_id?: string | null;
  server_name?: string | null;
  status: ToolStatus;
  arguments: Record<string, unknown>;
  reason?: string;
  output_summary?: string | null;
  error?: string | null;
  duration_ms?: number;
  trace_id?: string;
  requires_confirmation?: boolean;
  step?: number;
  source?: string;
  approval_id?: string;
  confirmed_approval_id?: string;
  search_enrichment?: boolean;
  page_title?: string;
  approval_status?: string;
  approval_expires_at?: string;
  review?: ActionReview;
};

export type ExecutionTrace = {
  run?: AgentRun;
  statuses?: string[];
  plans: AgentPlanData[];
  toolCalls: ToolTrace[];
  error?: string;
};

export function createExecutionTrace(): ExecutionTrace {
  return { statuses: [], plans: [], toolCalls: [] };
}

export function makeClientId(prefix: string) {
  try {
    const randomUUID = globalThis.crypto?.randomUUID;
    if (randomUUID) {
      return `${prefix}-${randomUUID.call(globalThis.crypto)}`;
    }
  } catch {
    // Non-local HTTP origins may not expose secure-context crypto APIs.
  }
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
}

export function extractLatestCitations(messages: DraftMessage[]): Citation[] {
  for (const message of [...messages].reverse()) {
    if (message.role !== "assistant") continue;
    const citations = messageMetadata(message)?.citations;
    if (Array.isArray(citations)) return citations.filter(isCitation);
  }
  return [];
}

export function appendTraceStatus(statuses: string[] | undefined, label: string): string[] {
  const current = statuses ?? [];
  if (current[current.length - 1] === label) return current;
  return [...current, label].slice(-8);
}

export function runtimeStatusLabel(label: string, model?: string, details?: { step?: number; limit?: number; server?: string }): string {
  const labels: Record<string, string> = {
    ensure_conversation: "正在准备对话",
    load_history: "正在加载历史对话",
    save_user_message: "正在保存提问",
    retrieving_context: "正在查找相关资料，请稍候",
    planning: "正在规划下一步",
    discovering_tools: details?.server ? `正在连接 ${details.server}，读取工具目录` : "正在读取工具目录",
    selecting_tool: details?.step && details.limit
      ? `正在选择下一步工具 · 第 ${details.step}/${details.limit} 步` : "正在选择下一步工具",
    generating: model ? `${model} 正在回答` : "正在生成回答",
    save_assistant_message: "正在保存回答",
    update_memory_summary: "正在更新记忆",
    saving_confirmation: "正在保存审批请求",
    retrieval_timeout: "资料查找超时，将使用已获取的内容"
  };
  return labels[label] ?? (model ? `${label}: ${model}` : label);
}

export function compactSummary(value: unknown, maxLength = 180): string {
  const text = summarizeValue(value);
  return text.length > maxLength ? `${text.slice(0, maxLength)}...` : text;
}

export function compactToolSummary(value: string, maxLength = 500): string {
  try {
    const parsed = JSON.parse(value);
    if (isRecord(parsed) && typeof parsed.content === "string") {
      return compactSummary(parsed.content, maxLength);
    }
  } catch {
    // Older non-JSON summaries are already suitable for direct display.
  }
  return compactSummary(value, maxLength);
}

export function formatDuration(durationMs: number | undefined): string {
  if (typeof durationMs !== "number") return "n/a";
  if (durationMs < 1000) return `${durationMs} ms`;
  return `${(durationMs / 1000).toFixed(1)} s`;
}

export function normalizeRun(raw: unknown): AgentRun | undefined {
  if (!isRecord(raw) || typeof raw.id !== "string") return;
  const { id, step, limit, completed, stage, stop_code } = raw;
  if (typeof limit !== "number" || !Number.isInteger(limit) || limit < 1 || limit > 12 ||
      typeof step !== "number" || !Number.isInteger(step) || step < 0 || step > limit ||
      typeof completed !== "number" || !Number.isInteger(completed) || completed < 0 || completed > step ||
      (stage !== "approval" && stage !== "executing" && stage !== "finished")) return;
  return { id, step, limit, completed, stage, stop_code: typeof stop_code === "string" ? stop_code : null };
}

export function traceFromMessage(message: DraftMessage): ExecutionTrace | null {
  const metadata = messageMetadata(message);
  const toolCalls = normalizePersistedToolCalls(metadata?.tool_calls);
  const plans = normalizePersistedPlans(metadata?.tool_calls);
  const run = normalizeRun(metadata?.agent_run);
  return toolCalls.length || plans.length || run ? { statuses: [], plans, toolCalls, run } : null;
}

export function hasVisibleTraceSteps(trace: ExecutionTrace | undefined): trace is ExecutionTrace {
  return Boolean(trace?.run || trace?.statuses?.length || trace?.plans.length || trace?.toolCalls.length || trace?.error);
}

export function isPending(tool: ToolTrace): boolean {
  return Boolean(tool.requires_confirmation && tool.status === "blocked" &&
    (!tool.approval_status || tool.approval_status === "pending"));
}

export function hasPendingConfirmation(trace: ExecutionTrace | undefined): boolean {
  return Boolean(trace?.toolCalls.some(isPending));
}

export function traceFromDoneEvent(
  data: Extract<StreamEvent, { event: "done" }>["data"]
): ExecutionTrace {
  const toolCalls = normalizePersistedToolCalls(data.tool_calls);
  const plans = normalizePersistedPlans(data.tool_calls);
  return {
    statuses: ["已完成"],
    run: normalizeRun(data.agent_run),
    plans: plans.length
      ? plans
      : [
          {
            no_tool: true,
            tool_name: null,
            arguments: {},
            reason: "No tool call was used for this response.",
            requires_confirmation: false
          }
        ],
    toolCalls
  };
}

export function mergeToolResult(toolCalls: ToolTrace[], result: ToolResultData): ToolTrace[] {
  const targetIndex = [...toolCalls]
    .reverse()
    .findIndex((tool) => tool.tool_name === result.tool_name && ["running", "blocked"].includes(tool.status));
  const index = targetIndex === -1 ? -1 : toolCalls.length - 1 - targetIndex;
  const nextCall: ToolTrace = {
    id: result.trace_id ?? `${result.tool_name}-${Date.now().toString(36)}`,
    tool_name: result.tool_name,
    provider: result.provider,
    provider_tool_id: result.provider_tool_id,
    server_name: result.server_name,
    status: normalizeToolStatus(result.status),
    arguments: {},
    requires_confirmation: result.approval_required,
    output_summary: result.output_summary,
    error: result.error,
    duration_ms: result.duration_ms,
    trace_id: result.trace_id
  };

  if (index === -1) return [...toolCalls, nextCall];
  const existing = toolCalls[index];
  const status =
    result.approval_required || (existing.requires_confirmation && result.error === "Tool requires confirmation before execution")
      ? "blocked"
      : normalizeToolStatus(result.status);
  return toolCalls.map((tool, currentIndex) =>
    currentIndex === index
      ? {
          ...tool,
          status,
          requires_confirmation: result.approval_required ?? tool.requires_confirmation,
          provider: result.provider ?? tool.provider,
          provider_tool_id: result.provider_tool_id ?? tool.provider_tool_id,
          server_name: result.server_name ?? tool.server_name,
          output_summary: result.output_summary,
          error: result.error,
          duration_ms: result.duration_ms,
          trace_id: result.trace_id ?? tool.trace_id
        }
      : tool
  );
}

function isCitation(value: unknown): value is Citation {
  if (!value || typeof value !== "object") return false;
  const candidate = value as Partial<Citation>;
  return (
    typeof candidate.document_id === "string" &&
    typeof candidate.title === "string" &&
    typeof candidate.chunk_index === "number" &&
    typeof candidate.content === "string"
  );
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function stringFromRecord(value: Record<string, unknown> | undefined, key: string): string | undefined {
  const item = value?.[key];
  return typeof item === "string" ? item : undefined;
}

function messageMetadata(message: DraftMessage): Record<string, unknown> | undefined {
  return message.metadata ?? message.metadata_;
}

function summarizeValue(value: unknown, fallback = "暂无数据"): string {
  if (value === null || value === undefined) return fallback;
  if (typeof value === "string") return value || fallback;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

function normalizeToolStatus(status: unknown): ToolStatus {
  if (status === "success" || status === "timeout" || status === "cancelled") return status;
  if (status === "running" || status === "blocked") return status;
  return "failed";
}

function readReview(raw: unknown): ActionReview | undefined {
  if (!isRecord(raw) || typeof raw.permission !== "string" || typeof raw.transport !== "string") return;
  return {
    permission: raw.permission,
    transport: raw.transport,
    service: stringFromRecord(raw, "service"),
    host: stringFromRecord(raw, "host"),
  };
}

function normalizePersistedToolCalls(raw: unknown): ToolTrace[] {
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((item, index) => {
    if (!isRecord(item) || typeof item.tool_name !== "string") return [];
    const result = isRecord(item.result) ? item.result : undefined;
    const status = normalizeToolStatus(result?.status);
    const approvalId = typeof item.approval_id === "string" ? item.approval_id : undefined;
    let approvalStatus = typeof item.approval_status === "string" ? item.approval_status : undefined;
    if (approvalStatus === "pending" && typeof item.approval_expires_at === "string" &&
        Date.parse(item.approval_expires_at) <= Date.now()) approvalStatus = "expired";
    const resolved = approvalStatus !== undefined && approvalStatus !== "pending";
    const resolvedStatus: ToolStatus = approvalStatus === "skipped" ? "skipped" : approvalStatus === "cancelled" ? "cancelled"
      : ["approved", "completed"].includes(approvalStatus ?? "") ? "approved" : "failed";
    const approvalError = typeof item.approval_error === "string" ? item.approval_error
      : approvalStatus === "expired" ? "Approval expired; send a new request." : null;
    return [
      {
        step: typeof item.step === "number" ? item.step : undefined,
        source: typeof item.source === "string" ? item.source : undefined,
        id: approvalId ?? `${result?.trace_id ?? item.tool_name}-${index}`,
        tool_name: item.tool_name,
        provider: typeof item.provider === "string" ? item.provider : stringFromRecord(result, "provider"),
        provider_tool_id:
          typeof item.provider_tool_id === "string"
            ? item.provider_tool_id
            : stringFromRecord(result, "provider_tool_id"),
        server_name:
          typeof item.server_name === "string" ? item.server_name : stringFromRecord(result, "server_name"),
        status: resolved ? resolvedStatus : isConfirmationBlock(item, result) ? "blocked" : status,
        arguments: isRecord(item.arguments) ? item.arguments : {},
        reason: typeof item.reason === "string" ? item.reason : undefined,
        output_summary: ["approved", "completed"].includes(approvalStatus ?? "")
          ? "Approval consumed. See the continuation and tool history for the execution outcome."
          : typeof result?.output_summary === "string" ? result.output_summary : null,
        error: resolved ? approvalError : typeof result?.error === "string" ? result.error : null,
        duration_ms: typeof result?.duration_ms === "number" ? result.duration_ms : undefined,
        trace_id: typeof result?.trace_id === "string" ? result.trace_id : undefined,
        requires_confirmation: !resolved && isConfirmationBlock(item, result),
        approval_id: approvalId,
        approval_expires_at: stringFromRecord(item, "approval_expires_at"),
        review: readReview(item.review),
        search_enrichment: item.search_enrichment === true,
        page_title: isRecord(item.search_target) ? stringFromRecord(item.search_target, "title") : undefined,
        confirmed_approval_id: stringFromRecord(item, "confirmed_approval_id"),
        approval_status: approvalStatus
      }
    ];
  });
}

function normalizePersistedPlans(raw: unknown): AgentPlanData[] {
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((item) => {
    if (!isRecord(item) || typeof item.tool_name !== "string") return [];
    return [
      {
        no_tool: false,
        tool_name: item.tool_name,
        provider: typeof item.provider === "string" ? item.provider : undefined,
        provider_tool_id: typeof item.provider_tool_id === "string" ? item.provider_tool_id : null,
        server_name: typeof item.server_name === "string" ? item.server_name : null,
        arguments: isRecord(item.arguments) ? item.arguments : {},
        reason: typeof item.reason === "string" ? item.reason : `Use ${item.tool_name}`,
        requires_confirmation: Boolean(item.requires_confirmation)
      }
    ];
  });
}

function isConfirmationBlock(item: Record<string, unknown>, result: Record<string, unknown> | undefined) {
  return result?.approval_required === true || (Boolean(item.requires_confirmation) &&
    (item.approval_status === "pending" || result?.error === "Tool requires confirmation before execution"));
}

// Each continuation includes the preceding calls. Collapse only receipts that
// have an exact matching execution in this window. Never hide an orphan, an
// error, a cancelled request, or a still actionable approval.
export function conversationTools(
  earlier: DraftMessage[], messages: DraftMessage[], traces: Record<string, ExecutionTrace>,
  decisions: Record<string, ConfirmationDecision>,
) {
  const entries = [...earlier, ...messages].map(m => ({
    message: m, calls: (traces[m.id] ?? traceFromMessage(m))?.toolCalls ?? [],
  }));
  const calls = entries.flatMap(e => e.calls);
  const resolved = new Set(calls.map(t => t.confirmed_approval_id).filter(Boolean));
  for (const {message} of entries) {
    const closed = messageMetadata(message)?.resolves_approval_id;
    if (typeof closed === "string") resolved.add(closed);
  }
  const covered = (tool: ToolTrace) => tool.approval_id && resolved.has(tool.approval_id) &&
    (["approved", "skipped"].includes(tool.status) || ["confirmed", "skipped"].includes(decisions[tool.id]));
  const receipts = new Set<string>();
  for (const { message, calls } of entries) {
    const last = calls.at(-1);
    if (message.role === "assistant" && !message.content && last && covered(last)) receipts.add(message.id);
  }
  const seen = new Set<string>();
  const history = calls.filter(tool => {
    if (covered(tool)) return false;
    const key = tool.approval_id ?? tool.trace_id ?? tool.id;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  return { history, receipts };
}
