import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { Task } from "../../types";
import { TaskList } from "./TaskList";
import {
  isTaskTerminal,
  taskEvents,
  taskEvidenceLabel,
  taskProgress,
  taskResultAnswer,
  taskStatusLabel
} from "./taskUtils";

function makeTask(overrides: Partial<Task> = {}): Task {
  return {
    id: "task-1",
    conversation_id: "conversation-1",
    schedule_id: null,
    name: "Background task",
    kind: "agent",
    input: { prompt: "Analyze" },
    status: "running",
    progress: 50,
    error: null,
    result: null,
    trace_id: null,
    idempotency_key: null,
    attempt_count: 1,
    max_attempts: 3,
    next_attempt_at: null,
    heartbeat_at: null,
    lease_expires_at: null,
    metadata: {},
    created_at: "2026-08-19T00:00:00Z",
    started_at: null,
    finished_at: null,
    ...overrides
  };
}

describe("task helpers", () => {
  it("recognizes terminal states", () => {
    expect(isTaskTerminal("succeeded")).toBe(true);
    expect(isTaskTerminal("cancelled")).toBe(true);
    expect(isTaskTerminal("running")).toBe(false);
  });

  it("clamps progress for accessible rendering", () => {
    expect(taskProgress(-10)).toBe(0);
    expect(taskProgress(45)).toBe(45);
    expect(taskProgress(120)).toBe(100);
  });

  it("describes evidence recovery without serializing contents or IDs", () => {
    const label = (state: string, count: number, linked: boolean) => taskEvidenceLabel(makeTask({
      metadata: { evidence_progress: {state, count, linked, title:"hidden", item_id:"private"} },
    }));
    expect(label("located", 3, true)).toBe("已定位 3 段依据 · 含关联原文");
    expect(label("resumed", 1, false)).toBe("已复核上次的 1 段依据");
    expect(label("refreshed", 2, true)).toBe("已重新检索 · 已定位 2 段依据 · 含关联原文");
    expect(label("refreshed", 0, false)).toBe("已重新检索 · 未找到可用依据");
  });

  it("ignores legacy, unrelated and malformed evidence snapshots", () => {
    const sample = {state: "located", count: 2, linked: true};
    expect(taskEvidenceLabel(makeTask({kind:"manual", metadata:{evidence_progress:sample}}))).toBeNull();
    for (const evidence_progress of [null, undefined, [], "bad", {...sample, state: "unexpected"},
      {...sample, count:1}, {...sample, count:2.1}, {...sample, count:-1}, {...sample, linked:"true"}]) {
      expect(taskEvidenceLabel(makeTask({metadata:{evidence_progress}}))).toBeNull();
    }
  });

  it("shows evidence in task history without leaving a finished task waiting for generation", () => {
    const card = (status: string, label = "retrieving_context") => renderToStaticMarkup(createElement(TaskList, {
      tasks: [makeTask({status, metadata: {
        events:[{type:"status", label}],
        evidence_progress:{state:"resumed",count:2,linked:true,content:"hidden citation"},
      }})],
      isLoading:false, cancellingTaskIds:new Set<string>(), error:"", onCancel:()=>{},
    }));
    expect(card("running")).toContain("等待生成");
    expect(card("running","generating")).not.toContain("等待生成");
    for (const state of ["queued","succeeded","cancelled","stale","failed"]) {
      const html = card(state);
      expect(html).toContain("已复核上次的 2 段依据");
      expect(html).not.toMatch(/等待生成|hidden citation/);
    }
  });

  it("describes background task terminal states", () => {
    expect(taskStatusLabel("succeeded")).toBe("后台任务已完成");
    expect(taskStatusLabel("failed")).toBe("后台任务失败");
    expect(taskStatusLabel("cancelled")).toBe("后台任务已取消");
    expect(taskStatusLabel("stale")).toBe("后台任务已中断");
  });

  it("filters malformed events and exposes a non-empty answer", () => {
    const task = makeTask({
      metadata: { events: [{ type: "plan" }, null, "bad"] },
      result: { answer: "Done" }
    });

    expect(taskEvents(task)).toEqual([{ type: "plan" }]);
    expect(taskResultAnswer(task)).toBe("Done");
  });
});
