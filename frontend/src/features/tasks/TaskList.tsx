import { TaskScope } from "./TaskScope";
import { displayLabel } from "../runtime/display";
import { BookOpen, Loader2, X } from "lucide-react";

import type { Task } from "../../types";
import { isTaskTerminal, taskEvents, taskEvidenceLabel, taskProgress, taskResultAnswer } from "./taskUtils";

type TaskListProps = {
  tasks: Task[];
  error: string;
  isLoading: boolean;
  cancellingTaskIds: Set<string>;
  onCancel: (taskId: string) => void;
};

export function TaskList({
  tasks,
  error,
  isLoading,
  cancellingTaskIds,
  onCancel
}: TaskListProps) {
  return (
    <div className="stack-list" aria-live="polite" aria-busy={isLoading}>
      {error ? <p className="inline-error">{error}</p> : null}
      {isLoading ? (
        <p className="muted task-loading">
          <Loader2 className="spin" size={15} aria-hidden="true" />
          正在加载当前对话的任务…
        </p>
      ) : null}
      {!isLoading && tasks.length === 0 ? (
        <p className="muted">此对话暂无后台任务。</p>
      ) : (
        tasks.map((task) => (
          <TaskCard
            key={task.id}
            task={task}
            isCancelling={cancellingTaskIds.has(task.id)}
            onCancel={onCancel}
          />
        ))
      )}
    </div>
  );
}

type TaskCardProps = {
  task: Task;
  isCancelling: boolean;
  onCancel: (taskId: string) => void;
};

function TaskCard({ task, isCancelling, onCancel }: TaskCardProps) {
  const canCancel = !isTaskTerminal(task.status);
  const events = taskEvents(task);
  const evidence = taskEvidenceLabel(task);
  const progress = taskProgress(task.progress);
  const answer = taskResultAnswer(task);

  return (
    <article className="task-card">
      <div className="task-card-header">
        <strong title={task.name}>{task.name}</strong>
        <span className={`status-pill ${task.status}`}>{displayLabel(task.status)}</span>
      </div>
      <div
        className="task-progress"
        role="progressbar"
        aria-label={`${task.name} 进度`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={progress}
      >
        <span style={{ width: `${progress}%` }} />
      </div>
      {task.kind === "agent" && <TaskScope value={task.input?.workspace}/>}
      <div className="task-meta">
        <span>{progress}%</span>
        {task.kind === "agent" ? <span>后台执行</span> : null}
        {task.schedule_id ? <span>定时</span> : null}
        {task.max_attempts > 1 ? (
          <span>尝试次数 {task.attempt_count}/{task.max_attempts}</span>
        ) : null}
        {task.trace_id ? <span title={task.trace_id}>{task.trace_id.slice(0, 10)}</span> : null}
      </div>
      {task.status === "queued" && task.next_attempt_at && task.attempt_count > 0 ? (
        <span className="task-retry-time">
          下次重试 · {new Intl.DateTimeFormat(undefined, { timeStyle: "short" }).format(new Date(task.next_attempt_at))}
        </span>
      ) : null}
      {task.kind === "agent" ? (
        <div className="task-meta">
          <span>尝试时限 {task.timeout_seconds ?? 180}s</span>
          {task.deadline_at ? <span>截止时间 {new Intl.DateTimeFormat(undefined, {
            dateStyle: "short", timeStyle: "short"
          }).format(new Date(task.deadline_at))}</span> : null}
        </div>
      ) : null}
      {task.replay_blocked_at && ["failed", "stale", "cancelled"].includes(task.status) ? (
        <p className="inline-error">任务可能已完成，再次发起前请检查对话和工具历史。</p>
      ) : null}
      {events.length ? (
        <div className="task-events" aria-label="近期任务记录">
          {events.slice(-3).map((event, index) => (
            <span key={`${task.id}-event-${index}`}>
              {String(event.type ?? "event")}
              {event.label ? ` · ${String(event.label)}` : ""}
              {event.server_name ? ` · ${String(event.server_name)}` : ""}
            </span>
          ))}
        </div>
      ) : null}
      {evidence && (
        <p className="task-scope">
          <BookOpen size={14} aria-hidden="true" />
          {evidence}
          {task.status === "running" && events.at(-1)?.label === "retrieving_context" && " · 等待生成"}
        </p>
      )}
      {answer ? <p className="task-result">{answer}</p> : null}
      {task.error ? <p className="inline-error">{task.error}</p> : null}
      <button
        className="danger-action compact"
        type="button"
        disabled={!canCancel || isCancelling}
        onClick={() => onCancel(task.id)}
      >
        {isCancelling ? (
          <Loader2 className="spin" size={15} aria-hidden="true" />
        ) : (
          <X size={15} aria-hidden="true" />
        )}
        {isCancelling ? "取消中" : "取消"}
      </button>
    </article>
  );
}
