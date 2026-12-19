// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { workspaceApi } from "../../api";
import { BodyPanel } from "./BodyPanel";

const workspace = vi.hoisted(() => ({ open: vi.fn(), compose: vi.fn(), options: { model_ids: ["remote"], remember: true }, revision: 0 }));
vi.mock("./Workspace", () => ({ useWorkspace: () => workspace }));
vi.mock("../../api", () => ({ workspaceApi: vi.fn() }));

// Let requests settle after their AbortSignal fires to simulate competing reads and writes.
type Pending = {
  path: string;
  method: string;
  signal: AbortSignal;
  finish: (value: unknown) => Promise<void>;
  fail: (reason: string) => Promise<void>;
};
const pending: Pending[] = [];
beforeEach(() => {
  vi.useFakeTimers();
  workspace.revision = 0;
  vi.mocked(workspaceApi).mockImplementation((path, method, _, signal) => new Promise((resolve, reject) => {
    pending.push({
      path, method: method!, signal: signal!,
      finish: async value => { await act(async () => resolve(value)); },
      fail: async reason => { await act(async () => reject(new Error(reason))); },
    });
  }));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.resetAllMocks();
  pending.length = 0;
});

const advance = (ms = 0) => act(() => vi.advanceTimersByTimeAsync(ms));
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const tag = (value: string) => fireEvent.change(screen.getByRole("combobox", { name: "按来源标签筛选" }), {
  target: { value },
});
async function request(method: "GET" | "POST", params = {}) {
  await advance();
  const index = pending.findIndex(p => p.method === method);
  expect(index, method + " request").toBeGreaterThanOrEqual(0);
  const item = pending.splice(index, 1)[0];
  const [route, query] = item.path.split("?");
  expect(route).toBe(method === "GET" ? "body-map" : "body-index");
  expect(Object.fromEntries(new URLSearchParams(query))).toEqual({ space_id: "s", ...params });
  return item;
}

const progress = (ready: number) => ({ total: 5, ready, redacted: 0, processed: 1 });
function sample(label = "逐灯者", version = 2, ready = 5) {
  const excerpt = label + "保管着雾弦。";
  const start = 10 * version;
  const evidence = [{ item_id: "folio", title: "星绢档案", version, start, end: start + excerpt.length,
    excerpt, tags: ["暮卷"] }];
  return {
    ...progress(ready), tags: ["暮卷", "晨卷"], limited: false, edges: [],
    nodes: [{ id: "keeper", label, kind: "person", mentions: 3, documents: 1, score: 5, evidence }],
  };
}

it("opens a saved neighbour filter then clears its source and centre together", async () => {
  const entry = { view: "graph" as const, focus: "keeper", kind: "place", tag: "暮卷" };
  render(<BodyPanel space="s" view="graph" entry={entry} />);
  const params = { focus: "keeper", kind: "place", tag: "暮卷" };
  await (await request("GET", params)).finish(sample());
  expect((screen.getByLabelText("按来源标签筛选") as HTMLSelectElement).value).toBe("暮卷");
  fireEvent.click(button("清除筛选"));
  await (await request("GET")).finish(sample());
  expect(screen.queryByRole("button", { name: "清除筛选" })).toBeNull();
});

it("pauses an in-flight batch, waits for resume and retries a failed write to completion", async () => {
  render(<BodyPanel space="s" view="graph" />);
  await (await request("GET")).finish(sample("逐灯者", 2, 1));
  const first = await request("POST");
  fireEvent.click(button("暂停分析"));
  expect(first.signal.aborted).toBe(true);
  await (await request("GET")).finish(sample("逐灯者", 2, 2));
  await first.finish(progress(5));
  await advance(30000);
  expect(pending).toHaveLength(0);
  expect(screen.getByText(/已暂停.*2 \/ 5/)).toBeTruthy();

  fireEvent.click(button("继续分析"));
  await (await request("GET")).finish(sample("逐灯者", 2, 2));
  await (await request("POST")).fail("分析暂时中断");
  expect(screen.getByRole("alert").textContent).toBe("分析暂时中断");
  await advance(30000);
  expect(pending).toHaveLength(0);
  fireEvent.click(button("重试"));
  await (await request("GET")).finish(sample("逐灯者", 2, 2));
  await (await request("POST")).finish(progress(5));
  await (await request("GET")).finish(sample("织影者"));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText(/已分析正文.*5 \/ 5/)).toBeTruthy();
  expect(button(/人物 织影者/)).toBeTruthy();
  await advance(30000);
  expect(pending).toHaveLength(0);
});

it("discards both stale map and batch responses after switching source tags", async () => {
  render(<BodyPanel space="s" view="graph" />);
  await (await request("GET")).finish(sample());
  tag("暮卷");
  const old = { tag: "暮卷" };
  await (await request("GET", old)).finish(sample("暮卷织影者", 2, 1));
  await (await request("POST", old)).finish(progress(3));
  const read = await request("GET", old);
  await advance(50);
  const write = await request("POST", old);

  tag("晨卷");
  expect(screen.queryByRole("button", { name: /暮卷织影者/ })).toBeNull();
  expect(read.signal.aborted && write.signal.aborted).toBe(true);
  await (await request("GET", { tag: "晨卷" })).finish(sample("晨卷逐灯者"));
  await write.fail("旧批次失败");
  await read.finish(sample("迟到的织影者", 2, 3));
  await advance(30000);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(button(/人物 晨卷逐灯者/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: /迟到的织影者/ })).toBeNull();
  expect(screen.queryByRole("progressbar")).toBeNull();
  expect(pending).toHaveLength(0);
});

it("preserves focus across views but reopens only current revision and exact source range", async () => {
  const { rerender } = render(<BodyPanel space="s" view="cloud" />);
  await (await request("GET")).finish(sample());
  fireEvent.click(button(/人物 逐灯者/));
  const focus = { focus: "keeper" };
  await (await request("GET", focus)).finish(sample());
  fireEvent.click(button("打开原文 星绢档案 第2版"));
  expect(workspace.open).toHaveBeenCalledExactlyOnceWith({
    type: "detail", id: "folio", version: 2, start: 20, end: 29,
  });
  rerender(<BodyPanel space="s" view="graph" />);
  expect(button(/人物 逐灯者/).getAttribute("aria-pressed")).toBe("true");
  workspace.revision++;
  rerender(<BodyPanel space="s" view="graph" />);
  expect(screen.queryByRole("button", { name: /打开原文/ })).toBeNull();
  await (await request("GET", focus)).finish(sample("新卷逐灯者", 3));
  expect(screen.getByRole("blockquote").textContent).toBe("新卷逐灯者保管着雾弦。");
  fireEvent.click(button("打开原文 星绢档案 第3版"));
  expect(workspace.open).toHaveBeenLastCalledWith({
    type: "detail", id: "folio", version: 3, start: 30, end: 41,
  });
  fireEvent.click(button("返回总览"));
  await (await request("GET")).finish(sample("新卷逐灯者", 3));
  expect(screen.queryByRole("button", { name: /打开原文/ })).toBeNull();
});

it("hides adjacent names from cloud search but keeps graph navigation available", async () => {
  const { rerender } = render(<BodyPanel space="s" view="cloud" />);
  await (await request("GET")).finish(sample());
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "逐灯" } });
  await advance(250);
  const entry = sample().nodes[0];
  await (await request("GET", { q: "逐灯" })).finish({
    ...sample(),
    nodes: [{ ...entry, matched: true }, { ...entry, id: "friend", label: "织影者", matched: false }],
    edges: [{ left: "keeper", right: "friend", predicate: "朋友", inferred: false, documents: 1,
      evidence: entry.evidence }],
  });
  expect(screen.getAllByRole("button", { name: /逐灯者/ }).length).toBeGreaterThan(0);
  expect(screen.queryByRole("button", { name: /织影者/ })).toBeNull();
  rerender(<BodyPanel space="s" view="graph" />);
  expect(screen.getAllByRole("button", { name: /织影者/ }).length).toBeGreaterThan(0);
});

it("debounces corpus search, drops an interrupted focus and retries the current query", async () => {
  render(<BodyPanel space="s" view="graph" />);
  await (await request("GET")).finish(sample());
  fireEvent.click(button(/人物 逐灯者/));
  const previous = await request("GET", { focus: "keeper" });
  const input = screen.getByRole("searchbox", { name: "查找正文实体" });
  fireEvent.change(input, { target: { value: "织" } });
  await advance(100);
  fireEvent.change(input, { target: { value: " 织影 & 雾弦 " } });
  await advance(200);
  expect(pending).toHaveLength(0);
  expect(previous.signal.aborted).toBe(true);
  await previous.finish(sample("迟到的逐灯者"));
  expect(screen.queryByRole("button", { name: /逐灯者/ })).toBeNull();
  await advance(50);
  const query = { q: "织影 & 雾弦" };
  await (await request("GET", query)).fail("本次读取失败");
  expect(screen.getByRole("alert").textContent).toBe("本次读取失败");
  fireEvent.click(button("重试"));
  await advance(250);
  await (await request("GET", query)).finish(sample("织影者"));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(button(/人物 织影者/)).toBeTruthy();
});

it("keeps mobile keyboard focus in the graph when a deferred refresh resolves for the same entity", async () => {
  const { container } = render(<BodyPanel space="s" view="graph" />);
  await (await request("GET")).finish(sample());
  Object.defineProperty(container.querySelector(".atlas-board")!, "clientWidth", { value: 320 });
  fireEvent.click(button(/人物 逐灯者/));
  const read = await request("GET", { focus: "keeper" });
  const inspector = screen.getByRole("region", { name: "正文依据" });
  expect(document.activeElement).toBe(inspector);
  fireEvent.click(button("返回图中"));
  expect(document.activeElement).toBe(button(/人物 逐灯者/));
  await read.finish(sample("逐灯者", 3));
  expect(button("打开原文 星绢档案 第3版")).toBeTruthy();
  fireEvent.click(button("用这 1 份资料提问"));
  expect(workspace.compose).toHaveBeenCalledWith(expect.objectContaining({
    scope: { mode: "items", item_ids: ["folio"], space_ids: [], edition: "current" },
    model_ids: ["local"], remember: false, semantic: false, tools_enabled: false,
  }), expect.stringContaining("逐灯者"));
  expect(document.activeElement).toBe(button(/人物 逐灯者/));
});

it("distinguishes local graph filters from corpus filters and preserves the selected tag", async () => {
  render(<BodyPanel space="s" view="graph" />);
  await (await request("GET")).finish(sample());
  tag("暮卷");
  const data = sample();
  const person = data.nodes[0];
  await (await request("GET", { tag: "暮卷" })).finish({
    ...data, nodes: [person, { ...person, id: "string", kind: "object", label: "雾弦" }],
    edges: [{ left: "keeper", right: "string", predicate: "同段出现", inferred: true,
      documents: 1, evidence: person.evidence }],
  });
  fireEvent.click(screen.getByRole("checkbox", { name: "只看明确关系" }));
  expect(screen.queryByRole("button", { name: /人物 逐灯者/ })).toBeNull();
  fireEvent.click(button("清除图内筛选"));
  expect(button("清除筛选")).toBeTruthy();
  expect(button(/人物 逐灯者/)).toBeTruthy();
  expect((screen.getByRole("combobox", { name: "按来源标签筛选" }) as HTMLSelectElement).value).toBe("暮卷");
  await advance();
  expect(pending).toHaveLength(0);
});
