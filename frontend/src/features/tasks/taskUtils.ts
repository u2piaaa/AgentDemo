import type { Task } from "../../types";

const TERMINAL_TASK_STATUSES = new Set(["succeeded", "failed", "cancelled", "stale"]);
const TASK_STATUS_LABELS: Record<string, string> = {
  succeeded: "后台任务已完成",
  failed: "后台任务失败",
  cancelled: "后台任务已取消",
  stale: "后台任务已中断"
};

export function isTaskTerminal(status: string): boolean {
  return TERMINAL_TASK_STATUSES.has(status);
}

export function taskStatusLabel(status: string): string {
  return TASK_STATUS_LABELS[status] ?? `后台任务 · ${status}`;
}

export function taskEvents(task: Task): Record<string, unknown>[] {
  const events = task.metadata?.events;
  return Array.isArray(events) ? events.filter(isRecord) : [];
}

/** Retrieval can finish before generation and may survive a retry. Do not imply the model used the passages. */
export function taskEvidenceLabel(task: Task): string | null {
  const progress = task.metadata?.evidence_progress;
  if (task.kind !== "agent" || !isRecord(progress)) return null;
  const { state, count, linked } = progress;
  if (typeof count !== "number" || !Number.isSafeInteger(count) || count < 0 ||
      typeof linked !== "boolean" || (linked && count < 2)) return null;
  const found = count ? `已定位 ${count} 段依据` : "未找到可用依据";
  const via = linked ? " · 含关联原文" : "";
  switch (state) {
    case "located": return found + via;
    case "resumed": return count ? `已复核上次的 ${count} 段依据${via}` : null;
    case "refreshed": return `已重新检索 · ${found}${via}`;
    default: return null;
  }
}

export function taskProgress(progress: number): number {
  return Math.max(0, Math.min(progress, 100));
}

export function taskResultAnswer(task: Task): string | null {
  const answer = task.result?.answer;
  return typeof answer === "string" && answer.trim() ? answer : null;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}
