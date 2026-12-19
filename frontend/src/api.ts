import { normalizeRun } from "./features/runtime/runtimeTrace";
import type {
  AuthResponse,
  Conversation,
  KnowledgeDocument,
  Message,
  MessageWindow,
  McpPrompt,
  McpResource,
  McpServer,
  StreamEvent,
  Task,
  TaskSchedule,
  TaskScheduleCreateInput,
  ToolCallData,
  ToolManifest,
  ToolResultData,
  User
} from "./types";
import { readBrowserStorage, removeBrowserStorage, writeBrowserStorage } from "./lib/browserStorage";

import { parseComparison } from "./features/workspace/comparison";
import type { Options, WorkspaceTrace, Answer } from "./features/workspace/types";

import { displayLabel } from "./features/runtime/display";
import { parseRemoteAccess, type RemoteActivity, type RemoteCommand } from "./features/remote/remoteAccessApi";

const jsonHeaders = { "Content-Type": "application/json" };
let authToken = readBrowserStorage("agent_auth_token");
let accessToken = readBrowserStorage("agent_access_token");
let sessionRequests = new AbortController();
// Random per page, never a session credential. Used only to ignore our own refresh hints.
const viewId = Array.from(crypto.getRandomValues(new Uint8Array(16)), (n) =>
  n.toString(16).padStart(2, "0"),
).join("");

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(displayLabel(message)); }
}

async function request(url: string, init: RequestInit = {}): Promise<Response> {
  const startedWithToken = authToken;
  const signals = [sessionRequests.signal];
  if (init.signal) signals.push(init.signal);
  if (url.startsWith("/api/auth/")) signals.push(AbortSignal.timeout(15000));
  if ((init.method && init.method !== "GET") || url.startsWith("/api/workspace/changes")) {
    init = { ...init, headers: { ...init.headers, "x-agentdemo-view": viewId } };
  }
  const response = await fetch(url, { ...init, signal: AbortSignal.any(signals) });
  if (response.status === 401 && startedWithToken && startedWithToken === authToken
      && !["/api/auth/login", "/api/auth/register"].includes(url)) {
    const detail = await response.clone().json().catch(() => ({}));
    if (authToken !== startedWithToken) throw new DOMException("Session changed", "AbortError");
    const accessRequired = detail.code === "access_token_required";
    if (startedWithToken.startsWith("local.") && !accessRequired) {
      const reopen = response.headers.get("X-AgentDemo-Reopen") === "1";
      window.dispatchEvent(new Event(reopen ? "agent-local-reopen" : "agent-local-expired"));
      throw new ApiError(401, "本机工作区已锁定或会话已过期。");
    }
    clearAuthToken();
    if (typeof window !== "undefined") {
      window.dispatchEvent(new Event(accessRequired ? "agent-access-required" : "agent-session-expired"));
    }
    throw new ApiError(401, accessRequired ? "需要项目访问令牌" : "登录已过期，请重新登录。");
  }
  return response;
}

function accessHeaders(token = accessToken): Record<string, string> {
  return token ? { "x-agent-access-token": token } : {};
}

function authHeaders(): Record<string, string> {
  return {
    ...accessHeaders(),
    ...(authToken ? { Authorization: `Bearer ${authToken}` } : {})
  };
}

function jsonAuthHeaders(): Record<string, string> {
  return { ...jsonHeaders, ...authHeaders() };
}

export function currentSessionSignal(): AbortSignal {
  return sessionRequests.signal;
}

export function setAuthToken(token: string) {
  sessionRequests.abort();
  sessionRequests = new AbortController();
  authToken = token;
  // Desktop access is reacquired from the local host on each page load.
  if (token.startsWith("local.")) removeBrowserStorage("agent_auth_token");
  else writeBrowserStorage("agent_auth_token", token);
}

export function clearAuthToken() {
  sessionRequests.abort();
  sessionRequests = new AbortController();
  authToken = "";
  removeBrowserStorage("agent_auth_token");
}

export function setAccessToken(token: string) {
  accessToken = token;
  writeBrowserStorage("agent_access_token", token);
}

export function clearAccessToken() {
  accessToken = "";
  removeBrowserStorage("agent_access_token");
}

export type AuthStatus = { required: boolean; local?: boolean; server?: boolean; registration?: boolean };

export async function getAuthStatus(): Promise<AuthStatus> {
  const response = await request("/api/auth/status", { cache: "no-store" });
  if (!response.ok) throw new Error("无法连接工作区服务");
  return response.json();
}

export type LocalReady = AuthResponse & {
  locked: false;
  linked: boolean;
  protected: boolean;
  lost_link: boolean;
};

export type LocalChange =
  | { action: "password"; current_password?: string; new_password: string | null }
  | { action: "link"; username: string; password: string }
  | { action: "unlink" };

async function localRequest(action: string, body: object, signal?: AbortSignal) {
  const response = await request("/api/auth/local/" + action, {
    method: "POST",
    mode: "same-origin",
    cache: "no-store",
    redirect: "error",
    signal,
    headers: {
      ...jsonHeaders,
      ...(action === "open" ? accessHeaders() : authHeaders()),
      "x-agentdemo-local": "1",
    },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "本机工作区暂不可用"));
  return response;
}

export async function openLocalWorkspace(password?: string): Promise<LocalReady | { locked: true }> {
  return (await localRequest("open", { password })).json();
}

export async function updateLocalWorkspace({ action, ...payload }: LocalChange): Promise<LocalReady> {
  return (await localRequest(action, payload)).json();
}

export async function openModelSettings(): Promise<void> {
  await localRequest("model-settings", {});
}

export async function manageRemoteAccess({action, ...body}: RemoteCommand, signal?: AbortSignal) {
  if (!authToken.startsWith("local.")) throw new ApiError(403, "请在本机工作区中管理远程访问。");
  const response = await localRequest("remote/" + action, body, signal);
  return parseRemoteAccess(await response.json(), action);
}

export async function lockLocalWorkspace(): Promise<void> {
  await localRequest("lock", {});
}

// Page credentials are intentionally ephemeral. Release the previous page's
// session on refresh so it doesn't consume a slot needed by another open view.
export function releaseLocalSession() {
  if (!authToken.startsWith("local.")) return;
  void fetch("/api/auth/logout", {
    method: "POST", headers: authHeaders(), keepalive: true, mode: "same-origin",
  }).catch(() => undefined);
}

export async function checkLocalSession(signal: AbortSignal): Promise<RemoteActivity | undefined> {
  const response = await request("/api/auth/local/current", {
    signal, headers: authHeaders(), mode: "same-origin", cache: "no-store",
  });
  if (response.status !== 204) return;
  const state = response.headers.get("X-AgentDemo-Remote");
  if (state === "off" || state === "starting" || state === "active") return state;
}

export async function checkAccessToken(token = accessToken): Promise<boolean> {
  const response = await request("/api/auth/check", {
    method: "POST",
    headers: accessHeaders(token)
  });
  if (!response.ok) throw new ApiError(response.status, "无法检查项目访问权限");
  const payload = await response.json();
  return Boolean(payload.ok);
}

export async function register(username: string, password: string): Promise<AuthResponse> {
  const response = await request("/api/auth/register", {
    method: "POST",
    headers: { ...jsonHeaders, ...accessHeaders() },
    body: JSON.stringify({ username, password })
  });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "注册失败"));
  return response.json();
}

export async function login(username: string, password: string): Promise<AuthResponse> {
  const response = await request("/api/auth/login", {
    method: "POST",
    headers: { ...jsonHeaders, ...accessHeaders() },
    body: JSON.stringify({ username, password })
  });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "登录失败"));
  return response.json();
}

export async function logout(): Promise<void> {
  const response = await request("/api/auth/logout", { method: "POST", headers: authHeaders() });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "未能注销当前会话，请重试。"));
  clearAuthToken();
}

export async function getCurrentUser(): Promise<User> {
  const response = await request("/api/auth/me", { headers: authHeaders() });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "请先登录"));
  return response.json();
}

export async function getConversations(signal?: AbortSignal): Promise<Conversation[]> {
  const response = await request("/api/conversations", { headers: authHeaders(), signal });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "对话列表加载失败"));
  return response.json();
}

export function getChatWindow(conversationId: string, offset?: number, limit = 48, signal?: AbortSignal) {
  const params = new URLSearchParams({ view: "chat", limit: String(limit) });
  if (offset !== undefined) params.set("offset", String(offset));
  return workspaceApi<MessageWindow>(`history/${conversationId}/window?${params}`, "GET", undefined, signal);
}

export async function getMessages(conversationId: string): Promise<Message[]> {
  const response = await request(`/api/conversations/${conversationId}/messages`, {
    headers: authHeaders()
  });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "消息加载失败"));
  return response.json();
}

export async function getTools(): Promise<ToolManifest[]> {
  const response = await request("/api/tools", { headers: authHeaders() });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "工具加载失败"));
  return response.json();
}

export async function getMcpServers(): Promise<McpServer[]> {
  const response = await request("/api/mcp/servers", { headers: authHeaders() });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "无法载入 MCP 服务"));
  return response.json();
}

export async function refreshMcpServers(name?: string): Promise<McpServer[]> {
  const query = name ? "?server_name=" + encodeURIComponent(name) : "";
  const response = await request("/api/mcp/refresh" + query, { method: "POST", headers: authHeaders() });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "无法刷新 MCP 服务"));
  return response.json();
}

export async function getMcpResources(name?: string): Promise<McpResource[]> {
  const query = name ? "?server_name=" + encodeURIComponent(name) : "";
  const response = await request("/api/mcp/resources" + query, { headers: authHeaders() });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "无法载入 MCP 资源"));
  return response.json();
}

export async function getMcpPrompts(name?: string): Promise<McpPrompt[]> {
  const query = name ? "?server_name=" + encodeURIComponent(name) : "";
  const response = await request("/api/mcp/prompts" + query, { headers: authHeaders() });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "无法载入 MCP 提示词"));
  return response.json();
}

export async function getDocuments(conversationId: string | null, signal?: AbortSignal): Promise<KnowledgeDocument[]> {
  const query = conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : "";
  const response = await request(`/api/knowledge/documents${query}`, { headers: authHeaders(), signal });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "附件加载失败"));
  return response.json();
}

export async function createConversation(title = "New conversation", workspace?: Options): Promise<Conversation> {
  const response = await request("/api/conversations", {
    method: "POST",
    headers: jsonAuthHeaders(),
    body: JSON.stringify({ title, workspace })
  });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "创建对话失败"));
  return response.json();
}

export async function updateConversationTitle(
  conversationId: string,
  title: string
): Promise<Conversation> {
  const response = await request(`/api/conversations/${conversationId}`, {
    method: "PATCH",
    headers: jsonAuthHeaders(),
    body: JSON.stringify({ title })
  });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "修改标题失败"));
  return response.json();
}

export async function deleteConversation(conversationId: string): Promise<void> {
  const response = await request(`/api/conversations/${conversationId}`, {
    method: "DELETE",
    headers: authHeaders()
  });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "删除对话失败"));
}

export async function uploadDocument(
  file: File,
  conversationId: string | null,
  embed = true
): Promise<KnowledgeDocument> {
  const form = new FormData();
  form.append("file", file);
  form.append("embed", String(embed));
  if (conversationId) {
    form.append("conversation_id", conversationId);
  }
  const response = await request("/api/knowledge/documents/upload", {
    method: "POST",
    headers: authHeaders(),
    body: form
  });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "上传附件失败"));
  return response.json();
}

export async function getTasks(conversationId: string | null): Promise<Task[]> {
  const query = conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : "";
  const response = await request(`/api/tasks${query}`, { headers: authHeaders() });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "无法加载任务"));
  return response.json();
}

export async function reindexDocument(documentId: string, embed = false): Promise<KnowledgeDocument> {
  const response = await request(`/api/knowledge/documents/${encodeURIComponent(documentId)}/reindex?embed=${embed}`, {
    method: "POST",
    headers: authHeaders()
  });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "重建索引失败"));
  return response.json();
}

export async function createAgentTask(
  prompt: string,
  conversationId: string | null,
  workspace?: Options
): Promise<Task> {
  const response = await request("/api/tasks/agent", {
    method: "POST",
    headers: jsonAuthHeaders(),
    body: JSON.stringify({ prompt, conversation_id: conversationId, workspace })
  });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "创建后台任务失败"));
  return response.json();
}

export async function cancelTask(taskId: string): Promise<Task> {
  const response = await request(`/api/tasks/${taskId}/cancel`, {
    method: "POST",
    headers: authHeaders()
  });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "取消任务失败"));
  return response.json();
}

export async function getTaskSchedules(
  conversationId: string | null
): Promise<TaskSchedule[]> {
  const query = conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : "";
  const response = await request(`/api/task-schedules${query}`, { headers: authHeaders() });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "无法加载计划"));
  return response.json();
}

export async function createTaskSchedule(
  payload: TaskScheduleCreateInput
): Promise<TaskSchedule> {
  const response = await request("/api/task-schedules", {
    method: "POST",
    headers: jsonAuthHeaders(),
    body: JSON.stringify(payload)
  });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "创建计划失败"));
  return response.json();
}

export async function setTaskScheduleEnabled(
  scheduleId: string,
  enabled: boolean
): Promise<TaskSchedule> {
  const response = await request(`/api/task-schedules/${scheduleId}`, {
    method: "PATCH",
    headers: jsonAuthHeaders(),
    body: JSON.stringify({ enabled })
  });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "更新计划失败"));
  return response.json();
}

export async function deleteTaskSchedule(id: string) {
  const response = await request("/api/task-schedules/" + encodeURIComponent(id), {
    method: "DELETE", headers: authHeaders()
  });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "删除计划失败"));
}

export async function runTaskScheduleNow(scheduleId: string): Promise<Task> {
  const response = await request(`/api/task-schedules/${scheduleId}/run`, {
    method: "POST",
    headers: authHeaders()
  });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "运行计划失败"));
  return response.json();
}

export async function streamChat(
  message: string,
  conversationId: string | null,
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal,
  workspace?: Options
): Promise<void> {
  const response = await request("/api/conversations/chat/stream", {
    signal,
    method: "POST",
    headers: jsonAuthHeaders(),
    body: JSON.stringify({ message, conversation_id: conversationId, workspace })
  });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "暂时无法开始对话"));
  if (!response.body) throw new Error("回复为空，请检查服务连接");

  await readEventStream(response.body, onEvent);
}

export async function streamConfirmedTool(
  payload: {
    conversationId: string;
    approvalId?: string;
    action?: "execute" | "finish_search";
    message: string;
    toolName: string;
    arguments: Record<string, unknown>;
    reason?: string;
  },
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal
): Promise<void> {
  const response = await request("/api/conversations/chat/confirm/stream", {
    signal,
    method: "POST",
    headers: jsonAuthHeaders(),
    body: JSON.stringify({
      conversation_id: payload.conversationId,
      approval_id: payload.approvalId,
      action: payload.action ?? "execute",
      message: payload.message,
      tool_name: payload.toolName,
      arguments: payload.arguments,
      reason: payload.reason ?? "Confirmed by the user."
    })
  });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "继续执行工具失败"));
  if (!response.body) throw new Error("工具响应为空，请检查执行记录");

  await readEventStream(response.body, onEvent);
}

export async function cancelToolApproval(conversationId: string, approvalId: string): Promise<void> {
  const response = await request("/api/conversations/chat/confirm/cancel", {
    method: "POST",
    headers: jsonAuthHeaders(),
    body: JSON.stringify({ conversation_id: conversationId, approval_id: approvalId })
  });
  if (!response.ok) throw new ApiError(response.status, await readError(response, "取消工具审批失败"));
}

async function readEventStream(
  body: ReadableStream<Uint8Array>,
  onEvent: (event: StreamEvent) => void
): Promise<void> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let terminalEvent = false;

  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done });
      const normalized = buffer.replace(/\r\n/g, "\n");
      const chunks = normalized.split("\n\n");
      buffer = done ? "" : chunks.pop() ?? "";

      for (const event of chunks.flatMap(parseSseChunk)) {
        if (event.event === "done" || event.event === "error") terminalEvent = true;
        onEvent(event);
      }
      if (done) break;
    }
  } finally {
    reader.releaseLock();
  }
  if (!terminalEvent) throw new Error("回复完成前连接已中断，请先检查已保存的消息再重试。");
}

export function parseSseChunk(chunk: string): StreamEvent[] {
  const lines = chunk.split("\n");
  let eventName = "message";
  const dataLines: string[] = [];

  for (const line of lines) {
    if (line.startsWith("event:")) {
      eventName = line.slice("event:".length).trim();
    }
    if (line.startsWith("data:")) {
      dataLines.push(line.slice("data:".length).trimStart());
    }
  }

  if (!dataLines.length) {
    return [];
  }
  try {
    return toStreamEvent(eventName, JSON.parse(dataLines.join("\n")));
  } catch {
    return [];
  }
}

async function readError(response: Response, fallback: string): Promise<string> {
  try {
    if (response.status === 429) return "请求过于频繁，请稍后重试。";
    const payload = await response.clone().json();
    if (typeof payload.detail === "string") return payload.detail;
    if (Array.isArray(payload.detail)) {
      const detail = payload.detail
        .map((item: unknown) => {
          if (typeof item === "string") return item;
          if (item && typeof item === "object" && "msg" in item) {
            return String((item as { msg: unknown }).msg);
          }
          return "";
        })
        .filter(Boolean)
        .join("。");
      return detail || fallback;
    }
    if (typeof payload.message === "string") return payload.message;
    if (typeof payload.error === "string") return payload.error;
    return fallback;
  } catch {
    try {
      const text = await response.text();
      return text || fallback;
    } catch {
      return fallback;
    }
  }
}

function toStreamEvent(eventName: string, data: unknown): StreamEvent[] {
  if (eventName === "status" && isRecord(data) && typeof data.label === "string") {
    return [{ event: "status", data: {
      label: data.label,
      server: stringOrUndefined(data.server),
      ...(typeof data.step === "number" && typeof data.limit === "number" ? {step: data.step, limit: data.limit} : {}),
      model: stringOrUndefined(data.model),
      ...(data.label === "comparing" ? {comparison:parseComparison(data.comparison)} : {}),
      ...(typeof data.conversation_id === "string" ? {conversation_id: data.conversation_id} : {})
    } }];
  }
  if (eventName === "token" && isRecord(data) && typeof data.text === "string") {
    return [{ event: "token", data: { text: data.text } }];
  }
  if (eventName === "plan" && isRecord(data)) {
    return [
      {
        event: "plan",
        data: {
          agent_run: normalizeRun(data.agent_run),
          stop_code: stringOrUndefined(data.stop_code),
          no_tool: Boolean(data.no_tool),
          tool_name: stringOrNull(data.tool_name),
          provider: stringOrUndefined(data.provider),
          provider_tool_id: stringOrNull(data.provider_tool_id),
          server_name: stringOrNull(data.server_name),
          arguments: recordOrEmpty(data.arguments),
          reason: typeof data.reason === "string" ? data.reason : "",
          requires_confirmation: Boolean(data.requires_confirmation)
        }
      }
    ];
  }
  if (eventName === "tool_call" && isToolCallData(data)) {
    return [{ event: "tool_call", data }];
  }
  if (eventName === "tool_result" && isToolResultData(data)) {
    return [{ event: "tool_result", data }];
  }
  if (eventName === "error" && isRecord(data)) {
    return [
      {
        event: "error",
        data: {
          message: typeof data.message === "string" ? data.message : "运行过程中发生错误",
          trace_id: stringOrUndefined(data.trace_id)
        }
      }
    ];
  }
  if (eventName === "done" && isRecord(data) && typeof data.conversation_id === "string") {
    return [
      {
        event: "done",
        data: {
          agent_run: normalizeRun(data.agent_run),
          conversation_id: data.conversation_id,
          citations: Array.isArray(data.citations) ? data.citations : [],
          tool_calls: Array.isArray(data.tool_calls) ? data.tool_calls : undefined,
          web_sources: Array.isArray(data.web_sources) ? data.web_sources : undefined,
          resolves_approval_id: stringOrUndefined(data.resolves_approval_id),
          mcp_resources: Array.isArray(data.mcp_resources) ? (data.mcp_resources as McpResource[]) : undefined,
          mcp_prompts: Array.isArray(data.mcp_prompts) ? (data.mcp_prompts as McpPrompt[]) : undefined,
          trace_id: stringOrUndefined(data.trace_id),
          model_route: isRecord(data.model_route) ? data.model_route : undefined,
          workspace: isRecord(data.workspace) ? data.workspace as WorkspaceTrace : undefined,
          answers: Array.isArray(data.answers) ? data.answers as Answer[] : undefined
        }
      }
    ];
  }
  return [];
}

function isToolCallData(data: unknown): data is ToolCallData {
  return isRecord(data) && typeof data.tool_name === "string" && isRecord(data.arguments);
}

function isToolResultData(data: unknown): data is ToolResultData {
  return (
    isRecord(data) &&
    typeof data.tool_name === "string" &&
    typeof data.status === "string" &&
    typeof data.duration_ms === "number"
  );
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function recordOrEmpty(value: unknown): Record<string, unknown> {
  return isRecord(value) ? value : {};
}

function stringOrNull(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function stringOrUndefined(value: unknown): string | undefined {
  return typeof value === "string" ? value : undefined;
}

export type ConversationSummary = {
  id:string; summary:string; disabled:boolean; updated_at:string; valid_to:string|null;
};

export async function getSummaries(conversation:string,signal:AbortSignal):Promise<ConversationSummary[]>{
  const params = new URLSearchParams({conversation_id:conversation,include_disabled:"true"});
  const result = await request("/api/memory/summaries?"+params,{headers:authHeaders(),signal});
  if(!result.ok) throw new ApiError(result.status, await readError(result,"摘要加载失败"));
  return result.json();
}

export async function changeSummary(row:ConversationSummary,mode:"edit"|"disable"|"delete",summary:string) {
  const path="/api/memory/summaries/"+encodeURIComponent(row.id);
  const stamp={expected_updated_at:row.updated_at};
  const result= mode==="edit"
    ? await request(path,{method:"PATCH",headers:jsonAuthHeaders(),body:JSON.stringify({...stamp, summary})})
    : await request(path+(mode==="disable"?"/disable":"")+"?"+new URLSearchParams(stamp),{
      method:mode==="disable"?"POST":"DELETE",headers:authHeaders(),
    });
  if(!result.ok)throw new ApiError(result.status,await readError(result,"摘要修改失败，请重新加载"));
}

/** Reuse authentication, request invalidation and the normal session-expiry path. */
export class RevisionRequired extends ApiError {
  constructor(public itemId: string, public version: number, public title: string) {
    super(409, `与「${title}」v${version} 内容不同`);
  }
}

export async function workspaceApi<T>(path: string, method = "GET", data?: unknown, signal?: AbortSignal): Promise<T> {
  const form = data instanceof FormData;
  const response = await request(`/api/workspace/${path}`, {
    method, signal, headers: form || data === undefined ? authHeaders() : jsonAuthHeaders(),
    body: form ? data : data === undefined ? undefined : JSON.stringify(data),
  });
  if (path === "upload" && response.status === 409) {
    const { detail } = await response.clone().json().catch(() => ({}));
    if (detail?.code === "revision_required" && typeof detail.item_id === "string" &&
        typeof detail.title === "string" && Number.isInteger(detail.version)) {
      throw new RevisionRequired(detail.item_id, detail.version, detail.title);
    }
  }
  if (!response.ok) throw new ApiError(response.status, await readError(response, "请求失败，请重试"));
  return response.status === 204 ? undefined as T : response.json();
}
