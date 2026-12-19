// @vitest-environment jsdom
import { useState } from "react";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { currentSessionSignal, workspaceApi } from "../../api";
import { Library } from "./Library";
import { Modal } from "./Shared";
import { freshOptions, type Item, type Sheet, type Space } from "./types";
import { WorkspaceContext, type Workspace } from "./Workspace";

vi.mock("../../api", async () => ({
  ...await vi.importActual<typeof import("../../api")>("../../api"),
  currentSessionSignal: vi.fn(), workspaceApi: vi.fn(),
}));
vi.mock("./FolderUpdates", () => ({ TrackingButton: () => null }));
vi.mock("./KnowledgeMap", () => ({ KnowledgeMap: () => null }));

const item = (id: string, title: string, version = 3): Item => ({
  id, title, version, kind: "document", tags: [], updated_at: "2026-03-09", preview: "观测记录",
  document_id: "d" + id, source_type: "note", retrieval_mode: "keyword", chunk_count: 7,
  source_uri: null, message_id: null, conversation_id: null,
  space_ids: ["scope"], automatic_ids: [], excluded_ids: [],
});
const a = item("a", "星环日志");
const b = item("b", "云端年报", 2);
const c = item("c", "远行日历");
const space = { id: "scope", name: "观测站", color: "blue", icon: "folder" } as Space;
const owner = () => new AbortController();
let session: AbortController;
const compose = vi.fn();
const open = vi.fn();
const refresh = vi.fn();
const api = vi.mocked(workspaceApi);
const call = (path: string) => api.mock.calls.filter(c => c[0] === path);
const payload = (path: string) => call(path).at(-1)?.[2];
type Request = { items: {id: string; version: number}[]; edition?: "current" | "first" };
type Row = ReturnType<typeof preview>[number];
function preview(request: Request) {
  return request.items.map(({ id, version }, i) => ({
    slot: i + 1, title: [a, b, c].find(x => x.id === id)?.title ?? "日志" + id, version,
  }));
}
const excerpt = (passage: number, content: string, role = "primary", start = 11) =>
  ({ role, passage, content, start, end: start + Array.from(content).length, opening: false });
const documents = (request: Request) => preview(request).map(row => ({
  ...row, version: request.edition === "first" ? 1 : row.version,
  passages: row.slot === 1 ? [
    excerpt(4, "🌘 第一份主段", "primary", 26), excerpt(3, "第一份相邻段", "context", 12),
    excerpt(5, "第一份其他匹配", "match", 45),
  ] : [{ ...excerpt(1, "第二份开头", "primary", 0), opening: true }],
}));
let getPage: (params: URLSearchParams) => Item[];
let check: (request: Request) => Row[] | Promise<Row[]>;
let read: (request: Request) => unknown;
const clipboard = vi.fn();
beforeEach(() => {
  vi.useFakeTimers();
  session = owner();
  vi.mocked(currentSessionSignal).mockImplementation(() => session.signal);
  vi.stubGlobal("navigator", Object.create(navigator, {
    clipboard: { value: { writeText: clipboard.mockResolvedValue(undefined) } },
  }));
  getPage = params => [a, b, c].filter(row => row.title.includes(params.get("q") ?? ""));
  check = preview;
  read = documents;
  api.mockImplementation(async (path, _, data) => {
    if (path.startsWith("items?")) {
      const params = new URLSearchParams(path.split("?")[1]);
      return { items: getPage(params), total: 27000, tags: { "季报": 1 }, folders: {} };
    }
    if (path === "comparison/preview") return check(data as Request);
    if (path === "comparison/passages") return read(data as Request);
    if (["membership", "batch"].includes(path)) return null;
    throw new Error("unexpected request " + path);
  });
});
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

function Desk({ revision = 0, page, kind }: { revision?: number; page?: Space; kind?: Item["kind"] }) {
  const [sheet, setSheet] = useState<Sheet | null>(null);
  const value = {
    revision, compose, refresh, notify: vi.fn(), sheet, spaces: [space],
    open: (s: Sheet | null) => { open(s); setSheet(s); },
    options: { ...freshOptions(), model_ids: ["remote"], tools_enabled: true, semantic: true, remember: true },
  } as unknown as Workspace;
  return <WorkspaceContext.Provider value={value}>
    <Library space={page} initialKind={kind} />
    {sheet && <Modal title="原文" close={() => setSheet(null)}>预留详情</Modal>}
  </WorkspaceContext.Provider>;
}

const advance = (ms = 0) => act(() => vi.advanceTimersByTimeAsync(ms));
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const click = (name: string) => fireEvent.click(button(name));
const pick = (row: Item) => fireEvent.click(screen.getByLabelText("选择 " + row.title));
const tray = () => within(screen.getByRole("region", { name: "对照清单" }));
const change = (name: string, value: string) => fireEvent.change(screen.getByLabelText(name), { target: { value } });
async function find(row: Item) {
  change("搜索标题、正文和标签", row.title);
  await advance(250);
}
async function add(row: Item) {
  await find(row);
  pick(row);
  click("加入对照");
  await advance();
}
async function start() {
  const view = render(<Desk page={space} />);
  await advance();
  await add(a);
  await add(b);
  return view;
}

it("accumulates two independent searches and excludes both documents from page-only mutations", async () => {
  await start();
  expect(tray().getByText(a.title)).toBeTruthy();
  expect(tray().getByText(b.title)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "删除" })).toBeNull();
  await find(c);
  click("全选本页");
  click("加入");
  await advance();
  expect(payload("membership")).toEqual({ space_id: space.id, action: "link", item_ids: [c.id] });
  pick(c);
  click("删除");
  click("永久删除");
  await advance();
  expect(payload("batch")).toMatchObject({ action: "delete", item_ids: [c.id] });
  expect(tray().getByText(a.title)).toBeTruthy();
  expect(tray().getByText(b.title)).toBeTruthy();
  expect(call("passages")).toHaveLength(0);
  expect(compose).not.toHaveBeenCalled();
});

const reader = () => within(screen.getByRole("dialog", { name: "对照阅读" }));
async function showReader() {
  fireEvent.click(tray().getByRole("button", { name: "对照阅读" }));
  await advance();
}
async function extract(query = "观测结果") {
  change("对照问题", query);
  click("提取原文");
  await advance();
}
const request = { items: [{ id: a.id, version: a.version }, { id: b.id, version: b.version }], space_id: space.id };

it("keeps primary excerpts checked, copies only selected literal text and returns to the expanded source", async () => {
  await start();
  await showReader();
  expect(payload("comparison/preview")).toEqual(request);
  expect(call("comparison/passages")).toHaveLength(0);
  await extract();
  expect(payload("comparison/passages")).toEqual({ ...request, query: "观测结果", edition: "current" });
  expect(reader().getByRole("article", { name: "第 1 份 星环日志 第3版" })).toBeTruthy();
  expect(reader().getByText("开头摘录")).toBeTruthy();
  expect(clipboard).not.toHaveBeenCalled();
  click("复制勾选原文");
  await advance();
  expect(clipboard).toHaveBeenCalledExactlyOnceWith("🌘 第一份主段\n\n第二份开头");
  fireEvent.click(reader().getByText("另有 2 段原文"));
  expect(reader().getByText("相邻上下文")).toBeTruthy();
  expect(reader().getByText("其他匹配")).toBeTruthy();
  fireEvent.click(screen.getByLabelText("勾选第 1 份第 3 段"));
  fireEvent.click(screen.getByLabelText("勾选第 2 份第 1 段"));
  click("复制勾选原文");
  await advance();
  expect(clipboard).toHaveBeenLastCalledWith("🌘 第一份主段\n\n第一份相邻段");
  const source = "打开第 1 份第 3 段原文";
  click(source);
  expect(open).toHaveBeenCalledWith({ type: "detail", id: a.id, version: 3, start: 12, end: 18 });
  expect(screen.getAllByRole("dialog")).toHaveLength(1);
  fireEvent(screen.getByRole("dialog", { name: "原文" }), new Event("cancel", { cancelable: true }));
  expect(document.activeElement).toBe(button(source));
  expect(button(source).closest("details")?.open).toBe(true);
  expect((screen.getByLabelText("勾选第 1 份第 3 段") as HTMLInputElement).checked).toBe(true);
  expect(call("comparison/passages")).toHaveLength(1);
  expect(compose).not.toHaveBeenCalled();
});

it("rechecks current revisions before composing a local-only first-edition draft", async () => {
  await start();
  await showReader();
  await extract();
  change("对照版本", "first");
  expect(reader().queryByRole("blockquote")).toBeNull();
  expect(screen.queryByRole("button", { name: "复制勾选原文" })).toBeNull();
  click("提取原文");
  await advance();
  expect(payload("comparison/passages")).toEqual({ ...request, query: "观测结果", edition: "first" });
  expect(reader().getByRole("article", { name: "第 2 份 云端年报 第1版" })).toBeTruthy();
  click("打开第 1 份第 4 段原文");
  expect(open).toHaveBeenCalledWith({
    type: "detail", id: a.id, version: 1, start: 26, end: 26 + Array.from("🌘 第一份主段").length,
  });
  click("关闭");
  const previous = call("comparison/preview").length;
  fireEvent.click(reader().getByRole("button", { name: "本地提问草稿" }));
  await advance();
  expect(call("comparison/preview")).toHaveLength(previous + 1);
  expect(payload("comparison/preview")).toEqual(request);
  expect(compose).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    scope: { mode: "items", item_ids: [a.id, b.id], space_ids: [], edition: "first" },
    model_ids: ["local"], tools_enabled: false, agent_mode: false, semantic: false,
    persona_id: null, include_global: false, auto_route: false, remember: false,
  }), "观测结果");
  expect(clipboard).not.toHaveBeenCalled();
});

it("survives pagination and local filters across the same space, clearing page checks on refresh", async () => {
  const { rerender } = await start();
  click("下一页");
  await advance(250);
  expect(tray().getByText(a.title)).toBeTruthy();
  change("按标签筛选", "季报");
  await advance(250);
  expect(tray().getByText(b.title)).toBeTruthy();
  pick(b);
  expect(button("删除")).toBeTruthy();
  rerender(<Desk page={space} revision={1} />);
  expect(screen.queryByRole("button", { name: "删除" })).toBeNull();
  await advance(250);
  expect(screen.queryByRole("button", { name: "删除" })).toBeNull();
  expect(tray().getByText(a.title)).toBeTruthy();
  rerender(<Desk page={space} revision={1} kind="episode" />);
  await advance();
  expect(tray().getByText(b.title)).toBeTruthy();
  rerender(<Desk page={{ ...space, id: "other" }} revision={1} />);
  await advance();
  expect(screen.queryByRole("region", { name: "对照清单" })).toBeNull();
});

it("separates the unfiled scope, deduplicates by id and rejects oversized or mixed requests atomically", async () => {
  getPage = () => [a, b, c, ...Array.from({ length: 6 }, (_, i) => item("t" + i, "观测" + i))];
  render(<Desk />);
  await advance();
  change("按空间筛选", "unfiled");
  await advance();
  pick(a);
  click("加入对照");
  await advance();
  expect(payload("comparison/preview")).toEqual({ items: [request.items[0]], unfiled: true });
  pick(a);
  pick(b);
  click("加入对照");
  await advance();
  expect(payload("comparison/preview")).toEqual({ items: request.items, unfiled: true });
  click("全选本页");
  expect((button("加入对照") as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByText(/对照最多 8 份/)).toBeTruthy();
  expect(tray().queryByText(c.title)).toBeNull();
  click("取消选择");
  click("移出对照 第 2 份 云端年报");
  await advance();
  expect(tray().queryByText(b.title)).toBeNull();
  getPage = () => [b, { ...c, kind: "episode" }];
  change("搜索标题、正文和标签", "不同类型");
  await advance(250);
  click("全选本页");
  expect((button("加入对照") as HTMLButtonElement).disabled).toBe(true);
  expect(tray().queryByText(b.title)).toBeNull();
  change("按空间筛选", space.id);
  await advance(250);
  expect(screen.queryByRole("region", { name: "对照清单" })).toBeNull();
  expect(screen.queryByRole("button", { name: "删除" })).toBeNull();
});

function delayed<T>() {
  let finish!: (value: T) => void;
  const promise = new Promise<T>(resolve => { finish = resolve; });
  return { promise, finish };
}

it("discards a late draft verification after clearing the list or changing the account", async () => {
  await start();
  const pending = delayed<Row[]>();
  check = () => pending.promise;
  click("本地提问草稿");
  const signal = call("comparison/preview").at(-1)?.[3];
  click("清空对照");
  expect(signal?.aborted).toBe(true);
  pending.finish(preview(request));
  await advance();
  expect(compose).not.toHaveBeenCalled();
  check = preview;
  await add(c);
  const old = session;
  const next = delayed<Row[]>();
  check = () => next.promise;
  click("本地提问草稿");
  act(() => { session = owner(); old.abort(); });
  next.finish(preview({ items: [{ id: c.id, version: c.version }] }));
  await advance();
  expect(screen.queryByRole("region", { name: "对照清单" })).toBeNull();
  expect(compose).not.toHaveBeenCalled();
});

it("rejects outdated versions before navigation, hides stale titles and invalidates late passages", async () => {
  const { rerender } = await start();
  await showReader();
  const pending = delayed<ReturnType<typeof documents>>();
  read = () => pending.promise;
  await extract();
  const old = call("comparison/passages").at(-1)?.[3];
  check = () => { throw Object.assign(new Error("版本变化，请重新选择"), { status: 409 }); };
  rerender(<Desk page={space} revision={5} />);
  expect(old?.aborted).toBe(true);
  pending.finish(documents(request));
  await advance(250);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(tray().queryByText(a.title)).toBeNull();
  expect(tray().getByRole("alert").textContent).toContain("版本变化");
  expect((button("本地提问草稿") as HTMLButtonElement).disabled).toBe(true);
  expect(screen.queryByRole("blockquote")).toBeNull();
  expect(compose).not.toHaveBeenCalled();
});

it("discards delayed results after typing, refuses mismatched slots and blocks stale document access", async () => {
  await start();
  await showReader();
  const delayedMatches = delayed<ReturnType<typeof documents>>();
  read = () => delayedMatches.promise;
  await extract();
  const old = call("comparison/passages").at(-1)?.[3];
  change("对照问题", "换一个问题");
  expect(old?.aborted).toBe(true);
  read = data => documents(data).reverse();
  click("提取原文");
  await advance();
  delayedMatches.finish(documents(request));
  await advance();
  expect(reader().getByRole("alert").textContent).toContain("不一致");
  expect(reader().queryByRole("blockquote")).toBeNull();
  read = () => { throw Object.assign(new Error("资料不可用"), { status: 404 }); };
  click("提取原文");
  await advance();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(tray().getByRole("alert").textContent).toBe("资料不可用");
  expect(tray().queryByText(a.title)).toBeNull();
  expect(clipboard).not.toHaveBeenCalled();
  expect(compose).not.toHaveBeenCalled();
});

it("previews the strongest literal sentence yet copies the complete passage and jumps between documents", async () => {
  const phrase = "巡查组在雨季改用的信号是";
  const quote = phrase + "暮光双闪。";
  const full = "  巡查组在检修。\n航行日志。".repeat(36) + quote + "\n  ";
  read = data => documents(data).map((row, i) => ({
    ...row, passages: [excerpt(2, i ? "Lookouts used a pair of flashes." : full)],
  }));
  await start();
  await showReader();
  await extract(phrase + "什么？");
  const [one, two] = reader().getAllByRole("article");
  expect(one.querySelector(".comparison-spot mark")?.textContent).toBe(phrase);
  expect(one.querySelector(".comparison-spot p")?.textContent).toBe(quote);
  expect(two.querySelector(".comparison-spot")).toBeNull();
  expect(one.querySelector("blockquote")?.textContent).toBe(full);
  click("展开第 1 份第 2 段全文");
  expect(button("收起第 1 份第 2 段全文").getAttribute("aria-expanded")).toBe("true");
  click("跳到第 2 份 云端年报");
  expect(document.activeElement).toBe(two);
  fireEvent.click(screen.getByLabelText("勾选第 2 份第 2 段"));
  click("复制勾选原文");
  await advance();
  expect(clipboard).toHaveBeenCalledExactlyOnceWith(full);
});

it("removes rendered text and clipboard fallback immediately on refresh, requiring explicit reselection of revised material", async () => {
  const { rerender } = await start();
  await showReader();
  await extract();
  clipboard.mockRejectedValueOnce(new Error("clipboard unavailable"));
  click("复制勾选原文");
  await advance();
  expect((screen.getByLabelText(/剪贴板不可用/) as HTMLTextAreaElement).value).toContain("第一份主段");
  const pending = delayed<Row[]>();
  check = () => pending.promise;
  const changed = { ...a, version: 4, title: "观测日志新卷" };
  getPage = () => [changed];
  rerender(<Desk page={space} revision={1} />);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.queryByText(/第一份主段/)).toBeNull();
  expect(screen.queryByLabelText(/剪贴板不可用/)).toBeNull();
  expect(tray().queryByText(a.title)).toBeNull();
  expect((button("对照阅读") as HTMLButtonElement).disabled).toBe(true);
  pending.finish(preview(request).map(row => row.slot === 1 ? { ...row, version: 4 } : row));
  await advance(250);
  expect(tray().getByRole("alert").textContent).toContain("无法核对");
  expect((button("本地提问草稿") as HTMLButtonElement).disabled).toBe(true);
  check = req => preview(req).map(row => row.slot === 1 ? { ...row, title: changed.title } : row);
  pick(changed);
  click("加入对照");
  await advance();
  expect(payload("comparison/preview")).toMatchObject({ items: [{ id: a.id, version: 4 }, request.items[1]] });
  expect(tray().getByText(changed.title)).toBeTruthy();
  expect(tray().queryByText(a.title)).toBeNull();
  expect(compose).not.toHaveBeenCalled();
});

it("resolves identically titled documents by slot and refuses revoked draft access even after a successful extraction", async () => {
  getPage = () => [a, { ...b, title: a.title }];
  check = req => preview(req).map(row => ({ ...row, title: a.title }));
  read = req => documents(req).map(row => ({ ...row, title: a.title }));
  render(<Desk />);
  await advance();
  click("全选本页");
  click("加入对照");
  await advance();
  expect(payload("comparison/preview")).toEqual({ items: request.items });
  await showReader();
  await extract();
  click("打开第 2 份第 1 段原文");
  expect(open).toHaveBeenCalledWith(expect.objectContaining({ type: "detail", id: b.id, version: b.version }));
  click("关闭");
  check = () => { throw Object.assign(new Error("版本已变化"), { status: 409 }); };
  fireEvent.click(reader().getByRole("button", { name: "本地提问草稿" }));
  await advance();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(tray().queryByText(a.title)).toBeNull();
  expect(screen.queryByRole("blockquote")).toBeNull();
  expect(tray().getByRole("alert").textContent).toBe("版本已变化");
  expect(compose).not.toHaveBeenCalled();
  expect(clipboard).not.toHaveBeenCalled();
});
