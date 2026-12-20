// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { workspaceApi } from "../../api";
import { BodyPanel } from "./BodyPanel";
import { KnowledgeMap } from "./KnowledgeMap";
import type { BodyEdge, BodyNode } from "./bodyLayout";

const workspace = vi.hoisted(() => ({
  open: vi.fn(), notify: vi.fn(), compose: vi.fn(), options: { model_ids: ["remote"], remember: true },
  revision: 0, sheet: null as { type: string } | null, spaces: [], navigate: vi.fn(),
}));
vi.mock("./Workspace", () => ({ useWorkspace: () => workspace, useResource: () => ({ loading: false }) }));
vi.mock("../../api", () => ({ workspaceApi: vi.fn() }));

// Let requests settle after their AbortSignal fires to simulate competing reads and writes.
type Pending = {
  path: string;
  method: string;
  signal: AbortSignal;
  finish: (value: unknown) => Promise<void>;
  fail: (reason: string, status?: number) => Promise<void>;
};
const pending: Pending[] = [];
beforeEach(() => {
  vi.useFakeTimers();
  workspace.revision = 0;
  workspace.sheet = null;
  vi.mocked(workspaceApi).mockImplementation((path, method, _, signal) => new Promise((resolve, reject) => {
    pending.push({
      path, method: method!, signal: signal!,
      finish: async value => { await act(async () => resolve(value)); },
      fail: async (reason, status) => { await act(async () => reject(Object.assign(new Error(reason), { status }))); },
    });
  }));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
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

it("separates cited fragments from a house cloud without turning them into entities or losing the original text", async () => {
  const q = "春铃家族";
  const exact = { ...linked(q, "house"), exact: true };
  const branch = linked("栖音堡的春铃家族", "house");
  const text = "🌙 守望者曾经拜访春铃家族。";
  const evidence = {
    item_id: "11111111-1111-1111-1111-111111111111", title: "山径札记", version: 4, tags: ["暮卷"],
    excerpt: text, start: 7, end: 7 + Array.from(text).length,
  };
  const context = { ...linked("拜访春铃家族", "house"), context_only: true, evidence: [evidence] };
  const repeated = { ...linked("曾经拜访春铃家族", "house"), context_only: true, evidence: [evidence] };
  const projection = { ...sample(), nodes: [exact, branch, context, repeated] };
  const { rerender } = render(<BodyPanel space="s" view="cloud" />);
  await (await request("GET")).finish(projection);
  expect(button("本图实体 · 4")).toBeTruthy();
  const search = screen.getByLabelText("查找正文实体");
  fireEvent.change(search, { target: { value: q } });
  await advance(250);
  await (await request("GET", { q })).finish(projection);
  const cloud = within(screen.getByRole("region", { name: "正文词云" }));
  expect(cloud.getAllByRole("button")).toHaveLength(2);
  expect(cloud.getByRole("button", { name: /栖音堡的春铃家族/ })).toBeTruthy();
  expect(screen.queryByRole("button", { name: /拜访春铃家族/ })).toBeNull();
  fireEvent.click(button("本图实体 · 2"));
  expect(screen.queryByRole("button", { name: /选择实体 .*拜访/ })).toBeNull();
  fireEvent.click(button("本图实体 · 2"));
  const summary = () => screen.getByText("其他含此词的片段 · 1");
  const details = () => summary().closest("details")!;
  expect(details().open).toBe(false);
  fireEvent.click(summary());
  expect(details().open).toBe(true);
  const area = within(details());
  expect(area.getByText(/罕见名称/)).toBeTruthy();
  expect(area.getByRole("blockquote").textContent).toBe(text);
  expect(area.getByText(q).tagName).toBe("MARK");
  expect(area.getAllByRole("button")).toHaveLength(1);
  const read = button("打开原文 山径札记 第4版");
  read.focus();
  fireEvent.click(read);
  expect(workspace.open).toHaveBeenCalledExactlyOnceWith({
    type: "detail", id: evidence.item_id, version: evidence.version, start: evidence.start, end: evidence.end,
  });
  workspace.sheet = { type: "detail" };
  rerender(<BodyPanel space="s" view="cloud" />);
  read.blur();
  workspace.sheet = null;
  rerender(<BodyPanel space="s" view="cloud" />);
  expect(document.activeElement).toBe(read);
  expect(details().open).toBe(true);
  expect(workspace.compose).not.toHaveBeenCalled();
  rerender(<BodyPanel space="s" view="graph" />);
  expect(screen.queryByText(/其他含此词的片段/)).toBeNull();
  expect(button("本图实体 · 4")).toBeTruthy();
  rerender(<BodyPanel space="s" view="cloud" />);
  expect(details().open).toBe(false);
  fireEvent.click(button(/家族 春铃家族，/));
  await (await request("GET", { q, focus: exact.id })).finish({
    ...projection, edges: [link(exact, "同段出现", context, text, true)],
  });
  expect(screen.queryByText(/其他含此词的片段/)).toBeNull();
  expect(button(/家族 拜访春铃家族，/)).toBeTruthy();
  fireEvent.click(button("返回总览"));
  await advance(250);
  await (await request("GET", { q })).finish(projection);
  fireEvent.click(summary());
  tag("暮卷");
  expect(screen.queryByText(/其他含此词的片段/)).toBeNull();
  await advance(250);
  await (await request("GET", { q, tag: "暮卷" })).finish(projection);
  expect(details().open).toBe(false);
  fireEvent.click(summary());
  fireEvent.change(search, { target: { value: "春铃" } });
  expect(screen.queryByText(/其他含此词的片段/)).toBeNull();
  await advance(250);
  await (await request("GET", { q: "春铃", tag: "暮卷" })).finish(projection);
  expect(screen.queryByText(/其他含此词的片段/)).toBeNull();
  expect(button("本图实体 · 4")).toBeTruthy();
});

it("keeps category-only fragments reviewable with their own highlighted names and original offsets", async () => {
  const blue = linked("泉笔家族", "house");
  const fern = linked("风砚家族", "house");
  const branch = linked("映亭的泉笔家族", "house");
  const quote = (excerpt: string, start: number) => ({
    ...blue.evidence[0], title: "云径笔谈", version: 3, excerpt, start, end: start + Array.from(excerpt).length,
  });
  const both = quote("🍃 他曾访问泉笔家族，也曾拜访风砚家族。", 19);
  const one = quote("第二天他又拜访风砚家族。", 68);
  const pieces = [
    { ...linked("访问泉笔家族", "house"), context_only: true, context_for: blue.id, evidence: [both] },
    { ...linked("拜访风砚家族", "house"), context_only: true, context_for: fern.id, evidence: [both, one] },
  ];
  const result = { ...sample(), nodes: [...pieces, blue, fern, branch] };
  const { rerender } = render(<BodyPanel space="s" view="cloud" />);
  await (await request("GET")).finish(result);
  expect(button("本图实体 · 5")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("实体类别"), { target: { value: "house" } });
  await (await request("GET", { kind: "house" })).finish(result);
  expect(button("本图实体 · 3")).toBeTruthy();
  expect(button(/家族 映亭的泉笔家族，/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: /访问泉笔|拜访风砚/ })).toBeNull();
  const summary = screen.getByText("待核对的名称片段 · 2");
  expect(summary.closest("details")!.open).toBe(false);
  fireEvent.click(summary);
  const articles = within(summary.closest("details")!).getAllByRole("article");
  const highlights = (i: number) => Array.from(articles[i].querySelectorAll("mark"), node => node.textContent);
  expect(highlights(0)).toEqual([blue.label, fern.label]);
  expect(highlights(1)).toEqual([fern.label]);
  fireEvent.click(within(articles[1]).getByRole("button", { name: "打开原文 云径笔谈 第3版" }));
  expect(workspace.open).toHaveBeenCalledExactlyOnceWith({
    type: "detail", id: one.item_id, version: one.version, start: one.start, end: one.end,
  });
  rerender(<BodyPanel space="s" view="graph" />);
  expect(button("本图实体 · 5")).toBeTruthy();
  expect(screen.queryByText(/待核对的名称片段/)).toBeNull();
});

it("resets expanded context and its paging on a fresh result even under the same query", async () => {
  const q = "柳篱家族";
  const exact = { ...linked(q, "house"), exact: true };
  const extras = Array.from({ length: 9 }, (_, i) => {
    const label = "第" + i + "次访柳篱家族";
    const excerpt = "领航员" + label + "。";
    return {
      ...linked(label, "house"), context_only: true,
      evidence: [{ ...exact.evidence[0], title: "护卫手记" + i, start: 100 * i, end: 100 * i + excerpt.length, excerpt }],
    };
  });
  const result = { ...sample(), nodes: [exact, ...extras] };
  render(<BodyPanel space="s" view="cloud" />);
  await (await request("GET")).finish({ ...sample(), total: 4, ready: 4 });
  fireEvent.change(screen.getByLabelText("查找正文实体"), { target: { value: q } });
  await advance(250);
  await (await request("GET", { q })).finish({ ...result, ready: 4 });
  const summary = screen.getByText("其他含此词的片段 · 9");
  fireEvent.click(summary);
  const details = summary.closest("details")!;
  expect(within(details).getAllByRole("blockquote")).toHaveLength(8);
  fireEvent.click(button("继续查看片段"));
  expect(button("打开原文 护卫手记8 第2版")).toBeTruthy();
  await (await request("POST")).finish(progress(5));
  await advance(250);
  await (await request("GET", { q })).finish(result);
  expect(screen.getByText("其他含此词的片段 · 9").closest("details")!.open).toBe(false);
  fireEvent.click(screen.getByText("其他含此词的片段 · 9"));
  expect(button("继续查看片段")).toBeTruthy();
  expect(screen.queryByText("护卫手记8")).toBeNull();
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

function linked(label: string, kind: BodyNode["kind"]): BodyNode {
  return { ...sample(label).nodes[0], id: kind + ":" + label, kind };
}

const group = linked("飞星社", "group");
const port = linked("浮筏港", "place");
const island = linked("流光岛", "region");
function link(left: BodyNode, predicate: string, right: BodyNode, quote: string, inferred = false): BodyEdge {
  const evidence = { item_id: left.id + "/" + predicate, title: left.label + "札记", version: 3, excerpt: quote,
    start: 37, end: 37 + Array.from(quote).length, tags: ["晨卷"] };
  return { left: left.id, right: right.id, predicate, inferred, documents: 1, evidence: [evidence] };
}
const anchor = link(group, "驻地", port, "飞星社以浮筏港为驻地。");
const landing = link(port, "位于", island, "🌙 浮筏港位于流光岛。");
const point = (node: BodyNode) => fireEvent.click(button(new RegExp(node.label + "，3 次提及")));
const trail = () => within(screen.getByRole("region", { name: "沿途依据" }));
const step = (i: number) => within(trail().getByRole("article", { name: "第 " + i + " 步" }));
async function centered(node: BodyNode, nodes: BodyNode[], edges: BodyEdge[]) {
  point(node);
  await (await request("GET", { focus: node.id })).finish({ ...sample(), nodes, edges });
}

it("records the selected edge, preserves its direction and opens exact evidence without sharing", async () => {
  const other = link(port, "接待", group, "浮筏港接待了飞星社。");
  const { rerender } = render(<BodyPanel space="s" view="graph" />);
  const projection = { ...sample(), nodes: [group, port], edges: [anchor, other] };
  await (await request("GET")).finish(projection);
  await centered(group, projection.nodes, projection.edges);
  fireEvent.click(button("查看关系依据 浮筏港 接待 飞星社"));
  fireEvent.click(button("聚焦 浮筏港"));
  await (await request("GET", { focus: port.id })).finish({ ...sample(), nodes: [port, island], edges: [landing] });
  await centered(island, [island, port], [landing]);
  expect(button("沿途依据").getAttribute("aria-expanded")).toBe("false");
  expect(screen.queryByRole("region", { name: "沿途依据" })).toBeNull();
  fireEvent.click(button("沿途依据"));
  expect(step(1).getByText("反向查看")).toBeTruthy();
  expect(step(1).getByRole("blockquote").textContent).toBe(other.evidence[0].excerpt);
  expect(step(1).queryByText("驻地")).toBeNull();
  expect(step(2).getByRole("blockquote").textContent).toBe(landing.evidence[0].excerpt);
  expect(step(2).getByText("晨卷")).toBeTruthy();
  const source = button("查看第 2 步原文 浮筏港札记 第3版");
  source.focus();
  fireEvent.click(source);
  expect(workspace.open).toHaveBeenCalledExactlyOnceWith({
    type: "detail", id: landing.evidence[0].item_id, version: 3, start: 37, end: landing.evidence[0].end,
  });
  workspace.sheet = { type: "detail" };
  rerender(<BodyPanel space="s" view="graph" />);
  source.blur();
  workspace.sheet = null;
  rerender(<BodyPanel space="s" view="graph" />);
  expect(document.activeElement).toBe(source);
  expect(workspace.compose).not.toHaveBeenCalled();
  expect(pending).toHaveLength(0);
  fireEvent.click(button("回到 浮筏港"));
  await (await request("GET", { focus: port.id })).finish(projection);
  fireEvent.click(button("沿途依据"));
  expect(trail().getAllByRole("article")).toHaveLength(1);
  expect(step(1).getByRole("blockquote").textContent).toBe(other.evidence[0].excerpt);
  fireEvent.click(button("回到 飞星社"));
  await (await request("GET", { focus: group.id })).finish(projection);
  expect(screen.queryByRole("button", { name: "沿途依据" })).toBeNull();
});

it("distinguishes same-name nodes, translation, co-mention and jumps with no visible edge", async () => {
  const namesake = linked(group.label, "event");
  const translated = linked("Starweave", "group");
  const near = link(group, "不可沿用", namesake, "飞星社的成员看过名为飞星社的演出。", true);
  const text = link(namesake, "文中对译", translated, "飞星社（Starweave）");
  render(<BodyPanel space="s" view="graph" />);
  await (await request("GET")).finish({ ...sample(), nodes: [group] });
  await centered(group, [group, namesake], [near]);
  fireEvent.click(button(/事件 飞星社，3 次提及/));
  await (await request("GET", { focus: namesake.id })).finish({
    ...sample(), nodes: [namesake, translated], edges: [text],
  });
  await centered(translated, [translated, island], []);
  fireEvent.click(button("查找邻居"));
  fireEvent.click(screen.getByLabelText("只看明确关系"));
  expect(screen.queryByRole("button", { name: "选择实体 流光岛" })).toBeNull();
  fireEvent.click(screen.getByLabelText("只看明确关系"));
  fireEvent.click(button("选择实体 流光岛"));
  await (await request("GET", { focus: island.id })).finish({ ...sample(), nodes: [island] });
  fireEvent.click(button("沿途依据"));
  expect(step(1).getByText("同段出现")).toBeTruthy();
  expect(step(1).queryByText("不可沿用")).toBeNull();
  expect(step(1).getByText("组织")).toBeTruthy();
  expect(step(1).getByText("事件")).toBeTruthy();
  expect(button("回到 飞星社 · 组织")).toBeTruthy();
  expect(button("回到 飞星社 · 事件")).toBeTruthy();
  expect(step(2).getByText("文中对译")).toBeTruthy();
  expect(step(3).getByText("此步没有可核对的直接关系")).toBeTruthy();
  expect(step(3).queryByRole("blockquote")).toBeNull();
  expect(step(3).queryByRole("button")).toBeNull();
  expect(trail().getAllByRole("article")).toHaveLength(3);
});

const departure = { ...sample(), nodes: [group, port], edges: [anchor] };
const arrival = { ...sample(), nodes: [port, island], edges: [landing] };
const first = { view: "graph" as const, focus: group.id, tag: "", kind: "" };
const folio = { item_id: "9bae455a-6841-4bb0-b06c-240b559c18c0", version: 3 };
const source = { ...folio, title: "暮色纪闻" };
const single = { item_id: source.item_id, item_version: String(source.version) };
function scoped(nodes = [group, port], edges = [anchor]) {
  const restrict = <T extends BodyNode | BodyEdge>(row: T) => ({
    ...row, evidence: row.evidence.map(e => ({ ...e, ...source })),
  });
  return {
    ...departure, total: 1, ready: 1, tags: [] as string[], source,
    nodes: nodes.map(restrict), edges: edges.map(restrict),
  };
}
const toggle = () => screen.queryByRole("button", { name: "沿途依据" });
const relation = () => screen.getByLabelText("关系类型") as HTMLSelectElement;
const explicit = () => screen.getByLabelText("只看明确关系") as HTMLInputElement;
const neighborInput = () => screen.getByRole("searchbox", { name: "查找直接邻居" }) as HTMLInputElement;
const neighborSearch = (value: string) => fireEvent.change(neighborInput(), { target: { value } });

it("keeps the selected office, direction and time qualifier on each hop, without restoring the group on return", async () => {
  const person = linked("逐灯者", "person");
  const family = linked("辉弦家族", "house");
  const past = link(person, "曾任族长", family, "逐灯者曾任辉弦家族族长。");
  const during = link(person, "时任族长", family, "🌙 暮潮节期间，逐灯者是辉弦家族的族长。");
  const current = link(family, "现任族长", person, "辉弦家族的现任族长是逐灯者。");
  const former = link(person, "曾任职于", group, "逐灯者曾在飞星社担任指挥官。");
  const history = { ...sample(), nodes: [family, person], edges: [current, past, during] };
  const bio = { ...history, nodes: [person, family, group], edges: [...history.edges, former] };
  render(<BodyPanel space="s" view="graph" entry={{ ...first, focus: family.id }} />);
  await (await request("GET", { focus: family.id })).finish(history);
  const option = screen.getByRole("option", { name: "历史与期间任职" }) as HTMLOptionElement;
  fireEvent.change(relation(), { target: { value: option.value } });
  expect(screen.queryByRole("button", { name: /查看关系依据.*现任族长/ })).toBeNull();
  fireEvent.click(button("查看关系依据 逐灯者 时任族长 辉弦家族"));
  expect(screen.getByRole("blockquote").textContent).toBe(during.evidence[0].excerpt);
  fireEvent.click(button("聚焦 逐灯者"));
  await (await request("GET", { focus: person.id })).finish(bio);
  expect(relation().value).toBe("");
  fireEvent.click(button("查看关系依据 逐灯者 曾任职于 飞星社"));
  fireEvent.click(button("聚焦 飞星社"));
  await (await request("GET", { focus: group.id })).finish({ ...bio, nodes: [group, person], edges: [former] });
  fireEvent.click(button("沿途依据"));
  expect(step(1).getByText("反向查看")).toBeTruthy();
  expect(step(1).getByText("时任族长")).toBeTruthy();
  expect(step(1).getByText("仅说明原文所述时期的职务，任期起止及此后情况需另查。")).toBeTruthy();
  expect(step(1).getByRole("blockquote").textContent).toBe(during.evidence[0].excerpt);
  expect(step(2).queryByText("反向查看")).toBeNull();
  expect(step(2).getByText("原文说明曾任此职，不能据此判断目前是否在任。")).toBeTruthy();
  expect(step(2).getByRole("blockquote").textContent).toBe(former.evidence[0].excerpt);
  fireEvent.click(button("查看第 1 步原文 逐灯者札记 第3版"));
  expect(workspace.open).toHaveBeenCalledExactlyOnceWith({
    type: "detail", id: during.evidence[0].item_id, version: 3, start: 37, end: during.evidence[0].end,
  });
  fireEvent.click(button("回到 辉弦家族"));
  await (await request("GET", { focus: family.id })).finish(history);
  expect(toggle()).toBeNull();
  expect(relation().value).toBe("");
  expect(button("查看关系依据 辉弦家族 现任族长 逐灯者")).toBeTruthy();
  expect(pending).toHaveLength(0);
});

it("remembers only the selected article when leaving the body view and revalidates it before returning", async () => {
  render(<KnowledgeMap space="s" entry={first} />);
  const params = { focus: group.id };
  await (await request("GET", params)).finish({ ...scoped(), source: undefined });
  fireEvent.click(button("只看此文"));
  await (await request("GET", { ...params, ...single })).finish(scoped());
  point(port);
  const pinned = { focus: port.id, ...single };
  await (await request("GET", pinned)).finish(scoped([port, island], [landing]));
  fireEvent.click(button("来源与记忆"));
  fireEvent.click(button("文章正文"));
  expect(toggle()).toBeNull();
  expect(screen.queryByRole("blockquote")).toBeNull();
  await (await request("GET", pinned)).fail("不可访问", 404);
  expect(button("解除单篇限制")).toBeTruthy();
  fireEvent.click(button("解除单篇限制"));
  await (await request("GET", { focus: port.id })).finish(arrival);
  fireEvent.click(button("来源与记忆"));
  fireEvent.click(button("文章正文"));
  await (await request("GET", { focus: port.id })).finish(arrival);
  expect(screen.queryByRole("region", { name: "单篇范围" })).toBeNull();
  expect(pending).toHaveLength(0);
});

it("carries the restricted article from an embedded view into its full map without dropping the scope", async () => {
  const space = "11111111-1111-1111-1111-111111111111";
  const params = { space_id: space, focus: group.id, ...single };
  render(<KnowledgeMap embedded space={space} entry={{ ...first, source: folio }} />);
  await (await request("GET", params)).finish(scoped());
  fireEvent.click(button("主题词云"));
  fireEvent.click(button("打开知识图谱"));
  try {
    expect(location.hash).toBe("#map/" + space + "/body?" +
      new URLSearchParams({ view: "cloud", focus: group.id, ...single }));
    expect(workspace.navigate).not.toHaveBeenCalled();
  } finally {
    history.replaceState(null, "", location.pathname);
  }
});

it("limits an entity to the chosen document, keeps neighbours and both views within it, and clears the trail on exit", async () => {
  const entry = { ...first, tag: "晨卷" };
  const { rerender } = render(<BodyPanel space="s" view="graph" entry={entry} />);
  const original = { focus: group.id, tag: entry.tag };
  const pinned = { ...original, ...single };
  await (await request("GET", original)).finish({ ...scoped(), total: 5, ready: 2, source: undefined, tags: ["晨卷"] });
  const batch = await request("POST", { tag: entry.tag });
  fireEvent.click(button("只看此文"));
  expect(batch.signal.aborted).toBe(true);
  expect(screen.queryByRole("blockquote")).toBeNull();
  const area = screen.getByRole("region", { name: "单篇范围" });
  expect(document.activeElement).toBe(area);
  await (await request("GET", pinned)).finish(scoped());
  expect(area.textContent).toContain(source.title);
  expect(area.textContent).toContain("第3版");
  expect(area.textContent).toContain("同名");
  expect(screen.queryByRole("button", { name: "只看此文" })).toBeNull();
  await batch.finish(progress(4));
  await advance(500);
  expect(pending).toHaveLength(0);
  fireEvent.click(button("查找邻居"));
  neighborSearch(port.label);
  await advance(250);
  await (await request("GET", { ...pinned, neighbor: port.label })).finish(scoped());
  fireEvent.click(button("选择实体 浮筏港"));
  await (await request("GET", { ...pinned, focus: port.id })).finish(scoped([port, island], [landing]));
  fireEvent.click(button("沿途依据"));
  expect(step(1).getByRole("blockquote").textContent).toBe(anchor.evidence[0].excerpt);
  rerender(<BodyPanel space="s" view="cloud" entry={entry} />);
  expect(screen.getByRole("region", { name: "正文词云" })).toBeTruthy();
  fireEvent.click(button("用这 1 份资料提问"));
  expect(workspace.compose).toHaveBeenCalledWith(expect.objectContaining({
    scope: { mode: "items", item_ids: [source.item_id], space_ids: [], edition: "current" },
    model_ids: ["local"], remember: false, tools_enabled: false,
  }), expect.stringContaining(port.label));
  fireEvent.click(button("回到 飞星社"));
  await (await request("GET", pinned)).finish(scoped());
  point(port);
  await (await request("GET", { ...pinned, focus: port.id })).finish(scoped([port, island], [landing]));
  expect(toggle()).toBeTruthy();
  fireEvent.click(button("解除单篇限制"));
  expect(toggle()).toBeNull();
  expect(document.activeElement).toBe(screen.getByRole("group", { name: "正文查找与筛选" }));
  expect(screen.queryByRole("region", { name: "单篇范围" })).toBeNull();
  expect(screen.queryByRole("blockquote")).toBeNull();
  await (await request("GET", { ...original, focus: port.id })).finish(arrival);
  expect(screen.getByRole("blockquote")).toBeTruthy();
  expect(pending).toHaveLength(0);
});

it("opens exactly the chosen edge citation, drops earlier hops and limits the local link to the verified revision", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  vi.stubGlobal("navigator", Object.create(navigator, { clipboard: { value: { writeText } } }));
  const space = "11111111-1111-1111-1111-111111111111";
  const base = { space_id: space, tag: "晨卷" };
  const current = { ...base, focus: port.id };
  const entry = { ...first, tag: base.tag };
  const onScope = vi.fn();
  render(<BodyPanel space={space} view="graph" entry={entry} onScope={onScope} />);
  await (await request("GET", { ...base, focus: group.id })).finish(departure);
  point(port);
  const quote = { ...landing.evidence[0], ...source };
  const other = { ...quote, item_id: "33333333-3333-3333-3333-333333333333", version: 1, title: "早期资料" };
  await (await request("GET", current)).finish({
    ...arrival, edges: [{ ...landing, documents: 2, evidence: [other, quote] }],
  });
  expect(toggle()).toBeTruthy();
  fireEvent.click(button("查看关系依据 浮筏港 位于 流光岛"));
  fireEvent.click(screen.getByText("另有 1 段原文"));
  const article = button("打开原文 暮色纪闻 第3版").closest("article")!;
  fireEvent.click(within(article).getByRole("button", { name: "只看此文" }));
  expect(onScope).toHaveBeenCalledExactlyOnceWith({ ...entry, focus: port.id, source: folio });
  expect(toggle()).toBeNull();
  expect(screen.queryByRole("button", { name: /复制本机|提问|打开原文/ })).toBeNull();
  const restricted = { ...current, ...single };
  await (await request("GET", restricted)).finish(scoped([port, island], [landing]));
  expect(screen.queryByText("早期资料")).toBeNull();
  fireEvent.click(button("查看关系依据 浮筏港 位于 流光岛"));
  fireEvent.click(button("打开原文 暮色纪闻 第3版"));
  expect(workspace.open).toHaveBeenCalledExactlyOnceWith({
    type: "detail", id: source.item_id, version: source.version, start: quote.start, end: quote.end,
  });
  expect(writeText).not.toHaveBeenCalled();
  expect(screen.getByText(/文档编号.*请勿外传/)).toBeTruthy();
  fireEvent.click(button("复制本机定位链接"));
  await advance();
  const hash = "#map/" + space + "/body?" +
    new URLSearchParams({ view: "graph", tag: base.tag, focus: port.id, ...single });
  expect(writeText).toHaveBeenCalledExactlyOnceWith(location.origin + "/" + hash);
  fireEvent.click(button("清除筛选"));
  await (await request("GET", { ...base, ...single })).finish(scoped([], []));
  expect(button("解除单篇限制")).toBeTruthy();
  expect(screen.getByText("当前范围暂无可显示的实体。")).toBeTruthy();
  expect(pending).toHaveLength(0);
});

it("opens the house fact's Unicode span and refuses mismatched clue citations in a single document", async () => {
  const family = linked("星梭家族", "house");
  const profile = scoped([family], []);
  const excerpt = "星梭家族的家徽是织纹下的一颗🌠。";
  const evidence = { ...source, excerpt, start: 47, end: 47 + Array.from(excerpt).length, tags: [] };
  const pinned = { ...first, source: folio, focus: family.id, view: "cloud" as const };
  const { rerender } = render(<BodyPanel space="s" view="cloud" entry={pinned} />);
  const respond = async (version: number) => {
    const house_facts = [{ predicate: "家徽", value: "织纹下的一颗🌠", alternatives: false, evidence: { ...evidence, version } }];
    await (await request("GET", { ...single, focus: family.id })).finish({
      ...profile, nodes: [{ ...profile.nodes[0], house_facts }],
    });
  };
  await respond(source.version);
  const clue = button("查看家徽原文 暮色纪闻 第3版");
  clue.focus();
  fireEvent.click(clue);
  expect(workspace.open).toHaveBeenCalledExactlyOnceWith({
    type: "detail", id: source.item_id, version: source.version, start: evidence.start, end: evidence.end,
  });
  workspace.sheet = { type: "detail" };
  rerender(<BodyPanel space="s" view="cloud" entry={pinned} />);
  clue.blur();
  workspace.sheet = null;
  rerender(<BodyPanel space="s" view="cloud" entry={pinned} />);
  expect(document.activeElement).toBe(clue);
  workspace.revision++;
  rerender(<BodyPanel space="s" view="cloud" entry={pinned} />);
  await respond(source.version + 1);
  expect(screen.getByRole("alert").textContent).toContain("未能核对单篇范围");
  expect(screen.queryByText(/织纹|星梭/)).toBeNull();
  expect(screen.queryByRole("button", { name: /查看家徽原文|打开原文|提问/ })).toBeNull();
  expect(button("解除单篇限制")).toBeTruthy();
  expect(pending).toHaveLength(0);
});

it("opens a same-title lead in the selected revision, restores focus, and verifies even unopened themes", async () => {
  const family = linked("云钟家族", "house");
  const article = { ...source, title: family.label };
  const selected = { ...first, view: "cloud" as const, source: folio, focus: family.id };
  const { rerender } = render(<BodyPanel space="s" view="cloud" entry={selected} />);
  const excerpt = "🌄 据传，这片草场曾有另一位主人。";
  const evidence = { ...article, excerpt, start: 42, end: 42 + Array.from(excerpt).length, tags: ["初稿"] };
  const response = async (override = {}) => {
    const profile = scoped([family], []);
    await (await request("GET", { ...single, focus: family.id })).finish({
      ...profile, source: article, nodes: [{
        ...profile.nodes[0], evidence: [{ ...profile.nodes[0].evidence[0], ...article }],
        article_passages: [{ topic: "领地", evidence }, { topic: "史事", evidence: { ...evidence, ...override } }],
      }],
    });
  };
  await response();
  fireEvent.click(button("查同名条目"));
  const read = button("查看同名条目原文 云钟家族 第3版");
  read.focus();
  fireEvent.click(read);
  expect(workspace.open).toHaveBeenCalledExactlyOnceWith({
    type: "detail", id: source.item_id, version: source.version, start: evidence.start, end: evidence.end,
  });
  workspace.sheet = { type: "detail" };
  rerender(<BodyPanel space="s" view="cloud" entry={selected} />);
  read.blur();
  workspace.sheet = null;
  rerender(<BodyPanel space="s" view="cloud" entry={selected} />);
  expect(document.activeElement).toBe(read);
  for (const bad of [{ version: 1 }, { item_id: "11111111-1111-1111-1111-111111111111" }, { title: "混入的旧标题" }]) {
    workspace.revision++;
    rerender(<BodyPanel space="s" view="cloud" entry={selected} />);
    expect(screen.queryByText("初稿")).toBeNull();
    await response(bad);
    expect(screen.getByRole("alert").textContent).toContain("未能核对单篇范围");
    expect(screen.queryByRole("button", { name: /同名条目|打开原文|提问/ })).toBeNull();
    expect(screen.queryByText(/混入的旧标题|这片草场/)).toBeNull();
    expect(button("解除单篇限制")).toBeTruthy();
  }
  expect(pending).toHaveLength(0);
});

it.each([
  ["old whole-library response", { source: undefined }],
  ["another document", { source: { ...source, item_id: "33333333-3333-3333-3333-333333333333" } }],
  ["another revision", { source: { ...source, version: 4 } }],
  ["unfinished index", { ready: 0 }],
  ["unexpected document count", { total: 2 }],
  ["mixed node citations", { nodes: [group, port] }],
  ["mixed edge citations", { edges: [anchor] }],
  ["stale title", { source: { ...source, title: "不应显示的标题" } }],
])("refuses %s even if the remaining metadata matches, never builds the larger index", async (_, change) => {
  render(<BodyPanel space="s" view="graph" entry={{ ...first, source: folio }} />);
  const params = { ...single, focus: group.id };
  await (await request("GET", params)).finish({ ...scoped(), ...change });
  expect(screen.getByRole("alert").textContent).toContain("未能核对单篇范围");
  expect(screen.queryByText(/飞星社|暮色纪闻|不应显示的标题/)).toBeNull();
  expect(screen.queryByRole("button", { name: /打开原文|提问|复制本机/ })).toBeNull();
  expect(button("解除单篇限制")).toBeTruthy();
  await advance(30000);
  expect(pending).toHaveLength(0);
  fireEvent.click(button("重试"));
  await (await request("GET", params)).finish(scoped());
  expect(screen.queryByRole("alert")).toBeNull();
  expect(button("打开原文 暮色纪闻 第3版")).toBeTruthy();
});

it.each([[404, "不可用"], [409, "尚未就绪"], [502, "无法读取"]] as const)(
  "discards the document, its questions and trail on %s and retries only the same revision", async (status, message) => {
    const params = { ...single, tag: "晨卷" };
    const initial = { ...first, source: folio, tag: "晨卷" };
    const { rerender } = render(<BodyPanel space="s" view="graph" entry={initial} />);
    await (await request("GET", { ...params, focus: group.id })).finish(scoped());
    point(port);
    const current = { ...params, focus: port.id };
    await (await request("GET", current)).finish(scoped([port, island], [landing]));
    fireEvent.click(button("沿途依据"));
    expect(step(1).getByRole("blockquote")).toBeTruthy();
    fireEvent.click(button("查找邻居"));
    neighborSearch("流光");
    await advance(250);
    const late = await request("GET", { ...current, neighbor: "流光" });
    neighborSearch("流光岛");
    await advance(250);
    const lookup = { ...current, neighbor: "流光岛" };
    await (await request("GET", lookup)).fail("不应直接显示的详细消息", status);
    await late.finish(scoped([port, island], [landing]));
    expect(late.signal.aborted).toBe(true);
    expect(screen.getByRole("alert").textContent).toContain(message);
    expect(screen.queryByText(/暮色纪闻|飞星社|浮筏港|不应直接显示/)).toBeNull();
    expect(toggle()).toBeNull();
    expect(screen.queryByRole("button", { name: /打开原文|提问|查找邻居/ })).toBeNull();
    expect(button("解除单篇限制")).toBeTruthy();
    await advance(30000);
    expect(pending).toHaveLength(0);
    fireEvent.click(button("重试"));
    await advance(250);
    await (await request("GET", lookup)).finish(scoped([port, island], [landing]));
    expect(button("用这 1 份资料提问")).toBeTruthy();
    expect(toggle()).toBeNull();
    workspace.revision++;
    rerender(<BodyPanel space="s" view="graph" entry={initial} />);
    expect(screen.queryByRole("blockquote")).toBeNull();
    await (await request("GET", current)).fail("旧版本", 404);
    fireEvent.click(button("解除单篇限制"));
    await (await request("GET", { focus: port.id, tag: params.tag })).finish(arrival);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(pending).toHaveLength(0);
  },
);

it("keeps explicit statements but never carries a predicate to the next focus or back", async () => {
  render(<BodyPanel space="s" view="graph" entry={first} />);
  await (await request("GET", { focus: group.id })).finish(departure);
  fireEvent.click(explicit());
  fireEvent.change(relation(), { target: { value: "驻地" } });
  await centered(port, [port, group, island], [anchor, landing]);
  expect(relation().value).toBe("");
  expect(explicit().checked).toBe(true);
  expect(button("查看关系依据 浮筏港 位于 流光岛")).toBeTruthy();
  fireEvent.change(relation(), { target: { value: "位于" } });
  fireEvent.click(button("回到 飞星社"));
  await (await request("GET", { focus: group.id })).finish({
    ...departure, nodes: [group, port, island], edges: [anchor, link(group, "位于", island, "飞星社位于流光岛。")],
  });
  expect(relation().value).toBe("");
  expect(explicit().checked).toBe(true);
  expect(button("查看关系依据 飞星社 驻地 浮筏港")).toBeTruthy();
});

it("records the chosen office and handover across grouped views, then resets on return or a source change", async () => {
  const house = linked("帘羽家族", "house");
  const keeper = linked("霞璇·帘羽", "person");
  const staff = linked("云阶杖", "object");
  const origin = link(keeper, "出身于", house, "霞璇·帘羽出身于帘羽家族。");
  const post = link(keeper, "曾任族长", house, "霞璇·帘羽曾任帘羽家族族长。");
  const holds = link(keeper, "持有", staff, "霞璇·帘羽持有云阶杖。");
  const sent = link(keeper, "交付", staff, "霞璇·帘羽把云阶杖交给守塔人。");
  const result = { ...sample(), nodes: [house, keeper, staff], edges: [origin, post, holds, sent] };
  const fetch = async (node: BodyNode) => (await request("GET", { focus: node.id, tag: "晨卷" })).finish(result);
  render(<BodyPanel space="s" view="graph" entry={{ ...first, focus: house.id, tag: "晨卷" }} />);
  await fetch(house);
  fireEvent.change(relation(), { target: { value: "人物与家族" } });
  expect(relation().value).toBe("人物与家族");
  fireEvent.click(button("查看关系依据 霞璇·帘羽 曾任族长 帘羽家族"));
  fireEvent.click(button("聚焦 霞璇·帘羽"));
  await fetch(keeper);
  expect(relation().value).toBe("");
  fireEvent.change(relation(), { target: { value: "器物持有与使用" } });
  expect(relation().value).toBe("器物持有与使用");
  fireEvent.click(button("查看关系依据 霞璇·帘羽 交付 云阶杖"));
  fireEvent.click(button("聚焦 云阶杖"));
  await fetch(staff);
  expect(relation().value).toBe("");
  fireEvent.click(button("沿途依据"));
  expect(step(1).getByText("反向查看")).toBeTruthy();
  expect(step(1).getByRole("blockquote").textContent).toBe(post.evidence[0].excerpt);
  expect(step(2).queryByText("反向查看")).toBeNull();
  expect(step(2).getByRole("blockquote").textContent).toBe(sent.evidence[0].excerpt);
  fireEvent.click(button("回到 霞璇·帘羽"));
  await fetch(keeper);
  expect(relation().value).toBe("");
  fireEvent.change(relation(), { target: { value: "器物持有与使用" } });
  tag("暮卷");
  expect(toggle()).toBeNull();
  expect(screen.queryByText(/使用或交接不能证明/)).toBeNull();
  await (await request("GET", { focus: keeper.id, tag: "暮卷" })).finish({ ...result, edges: [holds] });
  expect(relation().value).toBe("");
  expect(screen.queryByRole("option", { name: "器物持有与使用" })).toBeNull();
});

it.each(["cloud", "graph"] as const)("restores a filtered %s neighbourhood in place and suppresses stale notices", async view => {
  const near = link(island, "同段出现", port, "流光岛起雾。浮筏港的运价暂时不变。", true);
  const params = { focus: island.id, kind: "place", tag: "晨卷" };
  render(<BodyPanel space="s" view={view} entry={{ ...first, ...params, view }} />);
  await (await request("GET", params)).finish({ ...arrival, edges: [near] });
  fireEvent.click(explicit());
  fireEvent.click(button("查找邻居"));
  neighborSearch("浮筏");
  expect(screen.queryByRole("button", { name: "显示同段线索" })).toBeNull();
  await advance(250);
  await (await request("GET", { ...params, neighbor: "浮筏" })).finish({ ...arrival, edges: [near] });
  expect(screen.getByText("本图没有明确关系，已隐藏 1 条同段线索。")).toBeTruthy();
  expect(screen.queryByText("当前范围内未找到相连的实体。")).toBeNull();
  fireEvent.click(button("显示同段线索"));
  expect(explicit().checked).toBe(false);
  expect(neighborInput().value).toBe("浮筏");
  expect((screen.getByLabelText("实体类别") as HTMLSelectElement).value).toBe("place");
  expect((screen.getByLabelText("按来源标签筛选") as HTMLSelectElement).value).toBe("晨卷");
  expect(button("选择实体 浮筏港")).toBeTruthy();
  expect(button("查看关系依据 流光岛 同段出现 浮筏港")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "显示同段线索" })).toBeNull();
  await advance(300);
  expect(pending).toHaveLength(0);
});

it("requests direct neighbours outside the current projection without losing the focus, scope or trail", async () => {
  const rite = linked("Woven Glow", "culture");
  const festival = link(port, "起源地", rite, "浮筏港是 Woven Glow 的起源地。");
  const params = { tag: "晨卷", q: group.label };
  render(<BodyPanel space="s" view="graph" entry={{ ...first, focus: "", tag: params.tag }} />);
  await (await request("GET", { tag: params.tag })).finish(departure);
  fireEvent.change(screen.getByLabelText("查找正文实体"), { target: { value: group.label } });
  await advance(250);
  await (await request("GET", params)).finish(departure);
  point(group);
  await (await request("GET", { ...params, focus: group.id })).finish(departure);
  point(port);
  await (await request("GET", { ...params, focus: port.id })).finish(arrival);
  fireEvent.click(explicit());
  fireEvent.change(screen.getByLabelText("实体类别"), { target: { value: "culture" } });
  const selected = { ...params, focus: port.id, kind: "culture" };
  await (await request("GET", selected)).finish({ ...arrival, nodes: [port], edges: [] });
  fireEvent.click(button("沿途依据"));
  fireEvent.click(button("查找邻居"));
  expect(screen.getByText("浮筏港的直接邻居")).toBeTruthy();
  expect(neighborInput().maxLength).toBe(108);
  neighborInput().focus();
  neighborSearch("w");
  await advance(100);
  neighborSearch("  woven   GLOW ");
  await advance(215);
  expect(pending).toHaveLength(0);
  await advance(40);
  await (await request("GET", { ...selected, neighbor: "woven   GLOW" })).finish({
    ...arrival, nodes: [port, rite], edges: [festival],
  });
  expect(document.activeElement).toBe(neighborInput());
  expect(explicit().checked).toBe(true);
  expect(step(1).getByRole("blockquote").textContent).toBe(anchor.evidence[0].excerpt);
  fireEvent.click(button("选择实体 Woven Glow"));
  await (await request("GET", { ...params, focus: rite.id })).finish({
    ...arrival, nodes: [rite, port], edges: [festival],
  });
  expect(explicit().checked).toBe(true);
  expect(button("查找邻居").getAttribute("aria-expanded")).toBe("false");
  fireEvent.click(button("沿途依据"));
  expect(step(2).getByRole("blockquote").textContent).toBe(festival.evidence[0].excerpt);
  fireEvent.click(button("查找邻居"));
  expect(neighborInput().value).toBe("");
  fireEvent.click(button("回到 浮筏港"));
  await (await request("GET", selected)).finish({ ...arrival, nodes: [port], edges: [] });
  expect(button("查找邻居").getAttribute("aria-expanded")).toBe("false");
});

it("discards pending and displayed matches after a new neighbour query or a source change", async () => {
  const focus = { focus: port.id };
  render(<BodyPanel space="s" view="graph" entry={{ ...first, ...focus }} />);
  await (await request("GET", focus)).finish(arrival);
  fireEvent.click(button("查找邻居"));
  neighborSearch("飞星");
  expect(screen.queryByRole("button", { name: /流光岛/ })).toBeNull();
  await advance(250);
  const late = await request("GET", { ...focus, neighbor: "飞星" });
  neighborSearch("未有");
  expect(late.signal.aborted).toBe(true);
  await advance(250);
  await (await request("GET", { ...focus, neighbor: "未有" })).finish({ ...arrival, nodes: [port], edges: [] });
  await late.finish(departure);
  expect(screen.getByText("当前范围内未找到匹配的直接邻居。")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /飞星社/ })).toBeNull();
  neighborSearch("流光");
  await advance(250);
  const oldSource = await request("GET", { ...focus, neighbor: "流光" });
  tag("晨卷");
  await (await request("GET", { ...focus, tag: "晨卷" })).finish(departure);
  await oldSource.finish(arrival);
  expect(oldSource.signal.aborted).toBe(true);
  expect(screen.queryByRole("button", { name: /流光岛/ })).toBeNull();
  fireEvent.click(button("查找邻居"));
  expect(neighborInput().value).toBe("");
});

it("filters the focused directory by evidence and restores the original neighbours after clearing", async () => {
  const params = { focus: port.id };
  const inferred = link(port, "同段出现", island, "浮筏港已开放。流光岛本周多雾。", true);
  render(<BodyPanel space="s" view="graph" entry={{ ...first, ...params }} />);
  await (await request("GET", params)).finish(departure);
  fireEvent.click(explicit());
  fireEvent.click(button("查找邻居"));
  neighborSearch("流光");
  await advance(250);
  await (await request("GET", { ...params, neighbor: "流光" })).finish({ ...arrival, edges: [inferred] });
  expect(screen.queryByRole("button", { name: "选择实体 流光岛" })).toBeNull();
  expect(screen.getByText(/取消「只看明确关系」/)).toBeTruthy();
  fireEvent.click(explicit());
  expect(button("选择实体 流光岛")).toBeTruthy();
  fireEvent.click(button("清除邻居搜索"));
  expect(document.activeElement).toBe(neighborInput());
  expect(screen.queryByRole("button", { name: /流光岛/ })).toBeNull();
  await (await request("GET", params)).finish(departure);
  expect(neighborInput().value).toBe("");
  expect(button("选择实体 飞星社")).toBeTruthy();
});

it("keeps a verified trail on a failed neighbour lookup but drops every result when access is revoked", async () => {
  render(<BodyPanel space="s" view="graph" entry={first} />);
  await (await request("GET", { focus: group.id })).finish(departure);
  await centered(port, arrival.nodes, arrival.edges);
  fireEvent.click(button("沿途依据"));
  fireEvent.click(button("查找邻居"));
  neighborSearch("流光");
  const params = { focus: port.id, neighbor: "流光" };
  await advance(250);
  await (await request("GET", params)).fail("连接中断");
  expect(screen.getByRole("alert").textContent).toBe("连接中断");
  expect(screen.queryByText(/正在查找直接邻居/)).toBeNull();
  expect(step(1).getByRole("blockquote")).toBeTruthy();
  fireEvent.click(button("重试"));
  await advance(250);
  await (await request("GET", params)).finish(arrival);
  expect(step(1).getByRole("blockquote")).toBeTruthy();
  expect(button("选择实体 流光岛")).toBeTruthy();
  neighborSearch("另一个");
  await advance(250);
  await (await request("GET", { ...params, neighbor: "另一个" })).fail("此空间不可访问", 403);
  expect(screen.getByRole("alert").textContent).toBe("此空间不可访问");
  expect(toggle()).toBeNull();
  expect(screen.queryByText(/浮筏港|流光岛|飞星社/)).toBeNull();
  expect(screen.queryByRole("button", { name: "查找邻居" })).toBeNull();
  await advance(500);
  expect(pending).toHaveLength(0);
});

it("revokes a concurrent directory lookup when the background index loses access", async () => {
  const params = { focus: port.id };
  render(<BodyPanel space="s" view="graph" entry={{ ...first, ...params }} />);
  await (await request("GET", params)).finish({ ...arrival, ready: 2 });
  const batch = await request("POST");
  fireEvent.click(button("查找邻居"));
  neighborSearch("流光");
  await advance(250);
  const late = await request("GET", { ...params, neighbor: "流光" });
  await batch.fail("已无权限", 403);
  expect(late.signal.aborted).toBe(true);
  await late.finish(arrival);
  expect(screen.queryByText(/流光岛/)).toBeNull();
  expect(screen.getByRole("alert").textContent).toBe("已无权限");
  fireEvent.click(button("重试"));
  await advance(250);
  await (await request("GET", { ...params, neighbor: "流光" })).finish(arrival);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(button("选择实体 流光岛")).toBeTruthy();
});

it("does not persist, compose, fetch or copy evidence when reviewing a trail", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  vi.stubGlobal("navigator", Object.create(navigator, { clipboard: { value: { writeText } } }));
  const space = "11111111-1111-1111-1111-111111111111";
  const params = { space_id: space, focus: port.id };
  const { unmount } = render(<BodyPanel space={space} view="graph" entry={first} />);
  await (await request("GET", { ...params, focus: group.id })).finish(departure);
  point(port);
  await (await request("GET", params)).finish(arrival);
  fireEvent.click(button("沿途依据"));
  expect(step(1).getByRole("blockquote").textContent).toBe(anchor.evidence[0].excerpt);
  await advance();
  expect(pending).toHaveLength(0);
  expect(workspace.compose).not.toHaveBeenCalled();
  expect(writeText).not.toHaveBeenCalled();
  fireEvent.click(button("查找邻居"));
  neighborSearch("只供本次查询");
  expect(screen.queryByRole("button", { name: "复制本机定位链接" })).toBeNull();
  await advance(250);
  await (await request("GET", { ...params, neighbor: "只供本次查询" })).finish({
    ...arrival, nodes: [port], edges: [],
  });
  expect(screen.queryByRole("button", { name: "复制本机定位链接" })).toBeNull();
  fireEvent.click(button("查找邻居"));
  await (await request("GET", params)).finish(arrival);
  expect(writeText).not.toHaveBeenCalled();
  fireEvent.click(button("复制本机定位链接"));
  await advance();
  const fragment = "#map/" + space + "/body?view=graph&focus=" + encodeURIComponent(port.id);
  expect(writeText).toHaveBeenCalledExactlyOnceWith(location.origin + "/" + fragment);
  unmount();
  render(<BodyPanel space={space} view="graph" entry={{ ...first, focus: port.id }} />);
  await (await request("GET", params)).finish(arrival);
  expect(toggle()).toBeNull();
});

it("returns to the previous neighbour filter and drops old evidence as soon as a source revision changes", async () => {
  const entry = { ...first, kind: "place" };
  const { rerender } = render(<BodyPanel space="s" view="graph" entry={entry} />);
  const original = { focus: group.id, kind: "place" };
  await (await request("GET", original)).finish(departure);
  await centered(port, arrival.nodes, arrival.edges);
  fireEvent.click(button("回到 飞星社"));
  await (await request("GET", original)).finish(departure);
  expect((screen.getByLabelText("实体类别") as HTMLSelectElement).value).toBe("place");
  await centered(port, arrival.nodes, arrival.edges);
  fireEvent.click(button("沿途依据"));
  expect(step(1).getByRole("blockquote").textContent).toBe(anchor.evidence[0].excerpt);
  workspace.revision++;
  rerender(<BodyPanel space="s" view="graph" entry={entry} />);
  expect(toggle()).toBeNull();
  expect(screen.queryByText(anchor.evidence[0].excerpt)).toBeNull();
  await (await request("GET", { focus: port.id })).finish(arrival);
  expect(toggle()).toBeNull();
});

it("drops evidence if a new document version arrives ahead of the workspace notification", async () => {
  render(<BodyPanel space="s" view="graph" entry={first} />);
  await (await request("GET", { focus: group.id })).finish(departure);
  const changed = { ...anchor.evidence[0], version: 4, excerpt: "新卷仅记载了浮筏港。" };
  await centered(port, [{ ...port, evidence: [changed] }, island], arrival.edges);
  expect(toggle()).toBeNull();
  expect(screen.queryByText(anchor.evidence[0].excerpt)).toBeNull();
  expect(button("打开原文 飞星社札记 第4版")).toBeTruthy();
});

it("never attaches a late neighbour response to a new source or a retry", async () => {
  render(<BodyPanel space="s" view="graph" entry={first} />);
  await (await request("GET", { focus: group.id })).finish(departure);
  await centered(port, arrival.nodes, arrival.edges);
  point(island);
  const late = await request("GET", { focus: island.id });
  tag("暮卷");
  expect(late.signal.aborted).toBe(true);
  const params = { focus: island.id, tag: "暮卷" };
  await (await request("GET", params)).fail("暂时不可读");
  fireEvent.click(button("重试"));
  await (await request("GET", params)).finish({ ...sample(), nodes: [island] });
  await late.finish(arrival);
  expect(toggle()).toBeNull();
  expect(screen.queryByRole("button", { name: /回到 / })).toBeNull();
  expect(screen.queryByRole("button", { name: /浮筏港/ })).toBeNull();
});

it("does not join two quick clicks through a focus whose neighbourhood never loaded", async () => {
  render(<BodyPanel space="s" view="graph" entry={first} />);
  await (await request("GET", { focus: group.id })).finish({
    ...sample(), nodes: [group, port, island], edges: [anchor, landing],
  });
  point(port);
  const late = await request("GET", { focus: port.id });
  // The canvas may still show a clickable preview from the previous projection.
  await centered(island, [island], []);
  expect(late.signal.aborted).toBe(true);
  await late.finish(arrival);
  expect(toggle()).toBeNull();
  expect(button(/流光岛，3 次提及/).getAttribute("aria-pressed")).toBe("true");
});

it("bounds the trail to six actual hops and removes it when the reader searches again", async () => {
  const chain = Array.from({ length: 8 }, (_, i) => linked("辉晶" + i, "place"));
  render(<BodyPanel space="s" view="graph" entry={{ ...first, focus: chain[0].id }} />);
  for (const [i, node] of chain.entries()) {
    const next = chain[i + 1];
    const nodes = next ? [node, next] : [node];
    const edges = next ? [link(node, "通向", next, node.label + "通向" + next.label)] : [];
    if (i) point(node);
    await (await request("GET", { focus: node.id })).finish({ ...sample(), nodes, edges });
  }
  fireEvent.click(button("沿途依据"));
  expect(trail().getAllByRole("article")).toHaveLength(6);
  expect(step(1).getByRole("blockquote").textContent).toBe("辉晶1通向辉晶2");
  expect(step(6).getByRole("blockquote").textContent).toBe("辉晶6通向辉晶7");
  expect(screen.queryByRole("button", { name: "回到 辉晶0" })).toBeNull();
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "辉晶" } });
  expect(toggle()).toBeNull();
});
