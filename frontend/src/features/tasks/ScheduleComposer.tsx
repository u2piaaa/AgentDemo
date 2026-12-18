import { CalendarClock, Loader2, X } from "lucide-react";
import { useState } from "react";

import type { TaskScheduleCreateInput } from "../../types";

type ScheduleDraft = Omit<TaskScheduleCreateInput, "prompt" | "conversation_id">;

type ScheduleComposerProps = {
  open: boolean;
  disabled: boolean;
  isCreating: boolean;
  error: string;
  onClose: () => void;
  onCreate: (draft: ScheduleDraft) => Promise<void>;
};

function defaultRunAt(): string {
  const date = new Date(Date.now() + 60 * 60 * 1000);
  date.setSeconds(0, 0);
  const offset = date.getTimezoneOffset() * 60_000;
  return new Date(date.getTime() - offset).toISOString().slice(0, 16);
}

function browserTimezone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
}

export function ScheduleComposer({
  open,
  disabled,
  isCreating,
  error,
  onClose,
  onCreate
}: ScheduleComposerProps) {
  const [kind, setKind] = useState<ScheduleDraft["schedule_kind"]>("once");
  const [runAt, setRunAt] = useState(defaultRunAt);
  const [intervalMinutes, setIntervalMinutes] = useState(60);
  const [dailyTime, setDailyTime] = useState("09:00");
  const [timezone, setTimezone] = useState(browserTimezone);
  const [maxAttempts, setMaxAttempts] = useState(3);
  const [validationError, setValidationError] = useState("");

  if (!open) return null;

  async function submitSchedule() {
    setValidationError("");
    if (!Number.isInteger(maxAttempts) || maxAttempts < 1 || maxAttempts > 10) {
      setValidationError("最大尝试次数需介于 1 到 10 之间。");
      return;
    }
    const draft: ScheduleDraft = {
      schedule_kind: kind,
      timezone: timezone.trim() || "UTC",
      max_attempts: maxAttempts
    };
    if (kind === "once") {
      const parsed = new Date(runAt);
      if (!runAt || Number.isNaN(parsed.getTime()) || parsed.getTime() <= Date.now()) {
        setValidationError("请选择未来的日期和时间。");
        return;
      }
      draft.run_at = parsed.toISOString();
    } else if (kind === "interval") {
      if (!Number.isInteger(intervalMinutes) || intervalMinutes < 1) {
        setValidationError("执行间隔至少 1 分钟。");
        return;
      }
      draft.interval_minutes = intervalMinutes;
    } else {
      if (!/^\d{2}:\d{2}$/.test(dailyTime)) {
        setValidationError("请选择有效的执行时间。");
        return;
      }
      draft.daily_time = dailyTime;
    }
    await onCreate(draft);
  }

  return (
    <fieldset
      className="schedule-composer"
      disabled={isCreating}
      onKeyDown={(event) => {
        // Only text/number/date inputs need to suppress the outer chat form.
        // Let buttons, the frequency list and input methods handle their own Enter.
        if (event.key !== "Enter" || !(event.target instanceof HTMLInputElement) ||
            event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;
        event.preventDefault();
        if (!disabled && !isCreating) void submitSchedule();
      }}
    >
      <legend>
        <CalendarClock size={17} aria-hidden="true" />
        定时执行这条任务
      </legend>
      <button
        className="schedule-close"
        type="button"
        aria-label="关闭计划设置"
        title="关闭计划设置"
        onClick={onClose}
      >
        <X size={17} aria-hidden="true" />
      </button>

      <label htmlFor="schedule-kind">频率</label>
      <select
        id="schedule-kind"
        value={kind}
        onChange={(event) => setKind(event.target.value as ScheduleDraft["schedule_kind"])}
      >
        <option value="once">仅一次</option>
        <option value="interval">固定间隔</option>
        <option value="daily">每天</option>
      </select>

      {kind === "once" ? (
        <>
          <label htmlFor="schedule-run-at">执行时间</label>
          <input
            id="schedule-run-at"
            type="datetime-local"
            value={runAt}
            onChange={(event) => setRunAt(event.target.value)}
          />
        </>
      ) : null}
      {kind === "interval" ? (
        <>
          <label htmlFor="schedule-interval">间隔分钟数</label>
          <input
            id="schedule-interval"
            type="number"
            min={1}
            max={525600}
            value={intervalMinutes}
            onChange={(event) => setIntervalMinutes(Number(event.target.value))}
          />
        </>
      ) : null}
      {kind === "daily" ? (
        <>
          <label htmlFor="schedule-daily-time">当地时间</label>
          <input
            id="schedule-daily-time"
            type="time"
            value={dailyTime}
            onChange={(event) => setDailyTime(event.target.value)}
          />
        </>
      ) : null}

      <label htmlFor="schedule-timezone">时区</label>
      <input
        id="schedule-timezone"
        value={timezone}
        onChange={(event) => setTimezone(event.target.value)}
        aria-describedby="schedule-timezone-help"
      />
      <small id="schedule-timezone-help">请填 IANA 时区名称，如 Asia/Hong_Kong。</small>
      {kind === "daily" ? <small>夏令时会跳过不存在的时刻。时间重复时仅运行第一次。</small> : null}

      <label htmlFor="schedule-attempts">最多尝试次数</label>
      <input
        id="schedule-attempts"
        type="number"
        min={1}
        max={10}
        value={maxAttempts}
        onChange={(event) => setMaxAttempts(Number(event.target.value))}
      />

      <small>提交后使用当前的空间、画像和模型。相关配置有变化时，任务会停止并提示重新核对。</small>
      <small>前一次任务结束后才能再次执行。服务恢复时只补跑 5 分钟内最近的一次。每次任务限时 15 分钟，单次尝试限时 3 分钟。</small>
      {validationError ? <p className="inline-error" role="alert">{validationError}</p> : null}
      {error ? <p className="inline-error" role="alert">{error}</p> : null}
      <button
        className="primary-action schedule-submit"
        type="button"
        disabled={disabled || isCreating}
        onClick={() => void submitSchedule()}
      >
        {isCreating ? (
          <Loader2 className="spin" size={17} aria-hidden="true" />
        ) : (
          <CalendarClock size={17} aria-hidden="true" />
        )}
        {isCreating ? "正在创建" : "创建计划"}
      </button>
    </fieldset>
  );
}
