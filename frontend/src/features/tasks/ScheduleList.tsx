import { useState } from "react";
import { TaskScope } from "./TaskScope";
import { Loader2, Pause, Play, RotateCw, Trash2 } from "lucide-react";

import type { TaskSchedule } from "../../types";

type ScheduleListProps = {
  schedules: TaskSchedule[];
  error: string;
  isLoading: boolean;
  updatingIds: Set<string>;
  onToggle: (schedule: TaskSchedule) => void;
  onRunNow: (schedule: TaskSchedule) => void;
  onDelete: (schedule: TaskSchedule) => void;
};

export function scheduleDescription(schedule: TaskSchedule): string {
  if (schedule.schedule_kind === "interval") {
    const minutes = Math.max(Math.round((schedule.interval_seconds ?? 60) / 60), 1);
    return `每 ${minutes} 分钟`;
  }
  if (schedule.schedule_kind === "daily") {
    return `每天 ${schedule.daily_time ?? "--:--"} · ${schedule.timezone}`;
  }
  return "单次执行";
}

export function formatScheduleTime(value: string | null): string {
  if (!value) return "没有后续计划";
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short"
  }).format(new Date(value));
}

export function dispatchDescription(status: string | null | undefined): string {
  const labels: Record<string, string> = {
    queued: "最近一次已排队",
    missed: "已超过补跑时间，本次跳过",
    overlap_skipped: "上次任务仍在排队或执行，本次跳过",
    invalid: "计划需要修正，已暂停"
  };
  return status ? labels[status] ?? status : "等待首次执行";
}

export function ScheduleList({
  schedules,
  error,
  isLoading,
  updatingIds,
  onToggle,
  onRunNow,
  onDelete
}: ScheduleListProps) {
  const [deleting, setDeleting] = useState("");
  return (
    <div className="stack-list" aria-live="polite" aria-busy={isLoading}>
      {error ? <p className="inline-error">{error}</p> : null}
      {isLoading ? (
        <p className="muted task-loading">
          <Loader2 className="spin" size={15} aria-hidden="true" />
          正在加载计划…
        </p>
      ) : null}
      {!isLoading && schedules.length === 0 ? (
        <p className="muted">此对话暂无定时计划。</p>
      ) : (
        schedules.map((schedule) => {
          const isUpdating = updatingIds.has(schedule.id);
          return (
            <article className="schedule-card" key={schedule.id}>
              <div className="task-card-header">
                <strong title={schedule.name}>{schedule.name}</strong>
                <span className={`status-pill ${schedule.enabled ? "running" : "cancelled"}`}>
                  {schedule.enabled ? "已启用" : "已暂停"}
                </span>
              </div>
              <p>{scheduleDescription(schedule)}</p>
              <TaskScope value={schedule.workspace}/>
              <span className="schedule-next">
                下次执行 · {formatScheduleTime(schedule.next_run_at)}
              </span>
              <p className="muted">{dispatchDescription(schedule.last_dispatch_status)}</p>
              <span className="schedule-next">不重复运行 · 补跑时限 {schedule.misfire_grace_seconds ?? 300}s</span>
              {schedule.last_dispatch_error ? <p className="inline-error">{schedule.last_dispatch_error}</p> : null}
              {deleting === schedule.id ? <>
                <p>删除此计划后不再排队。已提交的任务请在任务列表中取消。</p>
                <div className="schedule-actions">
                  <button type="button" className="secondary-action compact" onClick={() => setDeleting("")}>返回</button>
                  <button type="button" className="danger-action compact" disabled={isUpdating}
                    onClick={() => { onDelete(schedule); setDeleting(""); }}>确认删除</button>
                </div>
              </> : <div className="schedule-actions">
                <button
                  className="background-task-button compact"
                  type="button"
                  disabled={isUpdating}
                  onClick={() => onRunNow(schedule)}
                >
                  {isUpdating ? (
                    <Loader2 className="spin" size={15} aria-hidden="true" />
                  ) : (
                    <RotateCw size={15} aria-hidden="true" />
                  )}
                  立即执行
                </button>
                <button
                  className="background-task-button compact"
                  type="button"
                  disabled={isUpdating}
                  aria-pressed={!schedule.enabled}
                  onClick={() => onToggle(schedule)}
                >
                  {schedule.enabled ? (
                    <Pause size={15} aria-hidden="true" />
                  ) : (
                    <Play size={15} aria-hidden="true" />
                  )}
                  {schedule.enabled ? "暂停" : "恢复"}
                </button>
                <button type="button" className="icon-button destructive" aria-label="删除计划"
                  disabled={isUpdating} onClick={() => setDeleting(schedule.id)}><Trash2 size={15}/></button>
              </div>}
            </article>
          );
        })
      )}
    </div>
  );
}
