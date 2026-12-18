// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { GuestApp } from "./GuestApp";
import type { Snapshot, Turn } from "./client";

const request = vi.fn<typeof fetch>();
const base: Snapshot = {
  expires_at: "2031-01-01T11:00:00Z", local: false, external: false, turns: [], revision: 0, text: "",
};
const turn: Turn = {
  id: "f".repeat(32), question: "谁负责海棠项目？", answer: "林夏。", state: "done", sources: [],
};
const ok = (data: Partial<Snapshot> = {}) => Response.json({...base, ...data});
const rejected = (status = 401) => Response.json({detail: "本次访问已经失效。"}, {status});
const body = (index: number) => JSON.parse(String(request.mock.calls[index][1]?.body));
const paths = () => request.mock.calls.map(([path]) => path);
const viewers = () => request.mock.calls.map(([,init]) => new Headers(init?.headers).get("X-AgentDemo-Viewer"));
const button = (name: string) => screen.getByRole("button", {name}) as HTMLButtonElement;
const click = (name: string) => act(async () => {fireEvent.click(button(name));});
const field = (name: string) => screen.getByLabelText(name) as HTMLInputElement;
const type = (name: string, value: string) => fireEvent.change(field(name), {target: {value}});
const tick = (ms = 0) => act(() => vi.advanceTimersByTimeAsync(ms));
const open = async () => {render(<GuestApp/>); await tick();};
function transition(name: "pagehide" | "pageshow") {
  const event = new Event(name);
  Object.defineProperty(event, "persisted", {value: true});
  fireEvent(window, event);
}

beforeEach(() => {
  history.replaceState(null, "");
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2031-01-01T10:00:00Z"));
  vi.stubGlobal("fetch", request.mockReset());
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("forgets an unsubmitted, revealed code when returning from the browser cache", async () => {
  request.mockResolvedValueOnce(rejected()).mockResolvedValueOnce(rejected());
  await open();
  type("安全码", "guest-code-pending");
  await click("显示安全码");
  expect(field("安全码").type).toBe("text");
  transition("pagehide");
  transition("pageshow");
  await tick();
  expect(paths()).toEqual(["/visit/state", "/visit/state"]);
  expect(field("安全码").value).toBe("");
  expect(field("安全码").type).toBe("password");
});

it("ignores a late map authentication error from a guest who has already left", async () => {
  let finish!: (response: Response) => void;
  const pending = new Promise<Response>(resolve => {finish = resolve;});
  const next = {text: "新资料", viewer: "second"};
  request.mockResolvedValueOnce(ok({text: "旧资料", viewer: "first"})).mockReturnValueOnce(pending)
    .mockResolvedValueOnce(new Response(null, {status: 204})).mockResolvedValueOnce(ok(next))
    .mockResolvedValueOnce(ok(next));
  vi.spyOn(window, "confirm").mockReturnValue(true);
  await open();
  await click("资料与图谱");
  await click("查看知识图谱");
  await click("退出");
  type("安全码", "guest-code-next");
  await click("进入访客空间");
  expect(field("资料正文").value).toBe("新资料");
  await act(async () => {finish(rejected(410));});
  expect(paths()).toEqual(["/visit/state", "/visit/map", "/visit/leave", "/visit/join"]);
  expect(screen.queryByLabelText("安全码")).toBeNull();
  expect(field("资料正文").value).toBe("新资料");
  await tick(5500);
  expect(viewers()).toEqual([null, "first", "first", null, "second"]);
});

it("retries an unchanged question with the same turn id when the response is lost", async () => {
  request.mockResolvedValueOnce(ok()).mockRejectedValueOnce(new TypeError("response lost"))
    .mockResolvedValueOnce(ok({revision: 1, turns: [turn]}));
  await open();
  type("输入问题", turn.question);
  await click("发送问题");
  expect(field("输入问题").value).toBe(turn.question);
  await click("发送问题");
  expect(paths()).toEqual(["/visit/state", "/visit/ask", "/visit/ask"]);
  expect(body(1).id).toMatch(/^[0-9a-f]{32}$/);
  expect(body(2)).toEqual(body(1));
});

it("clears an unmodified retry draft after the server confirms that exact turn on reconnect", async () => {
  request.mockResolvedValueOnce(ok()).mockRejectedValueOnce(new TypeError("offline"));
  await open();
  type("输入问题", turn.question);
  await click("发送问题");
  expect(field("输入问题").value).toBe(turn.question);
  request.mockResolvedValueOnce(ok({revision: 2, turns: [{...turn, id: body(1).id}]}));
  await tick(5500);
  expect(screen.getByText(turn.answer)).toBeTruthy();
  expect(field("输入问题").value).toBe("");
  expect(screen.queryByRole("alert")).toBeNull();
  expect(paths()).toEqual(["/visit/state", "/visit/ask", "/visit/state"]);
});

it("keeps an edited draft after reconnect and gives its new question a fresh id", async () => {
  request.mockResolvedValueOnce(ok()).mockRejectedValueOnce(new TypeError("offline"));
  await open();
  type("输入问题", turn.question);
  await click("发送问题");
  const next = "另一个问题";
  type("输入问题", next);
  request.mockResolvedValueOnce(ok({revision: 2, turns: [{...turn, id: body(1).id}]}))
    .mockResolvedValueOnce(ok({revision: 3, turns: [turn]}));
  await tick(5500);
  expect(field("输入问题").value).toBe(next);
  await click("发送问题");
  expect(body(3)).toEqual({question: next, id: expect.any(String)});
  expect(body(3).id).not.toBe(body(1).id);
});

it("exchanges a trimmed invitation only once, with no desktop API or Web Storage access", async () => {
  const read = vi.spyOn(Storage.prototype, "getItem");
  const write = vi.spyOn(Storage.prototype, "setItem");
  const remove = vi.spyOn(Storage.prototype, "removeItem");
  let finish!: (response: Response) => void;
  const pending = new Promise<Response>(resolve => {finish = resolve;});
  request.mockResolvedValueOnce(rejected()).mockReturnValueOnce(pending)
    .mockResolvedValueOnce(ok({external: true}));
  await open();
  type("安全码", "   ");
  expect(button("进入访客空间").disabled).toBe(true);
  type("安全码", "  guest-code-once  ");
  expect(field("安全码").autocomplete).toBe("off");
  await click("显示安全码");
  await click("进入访客空间");
  expect(field("安全码").type).toBe("password");
  expect(field("安全码").value).toBe("");
  expect(field("安全码").readOnly).toBe(true);
  expect(button("正在进入…").disabled).toBe(true);
  fireEvent.submit(field("安全码").form!);
  await act(async () => {finish(ok({external: true}));});
  expect(screen.getByText(/外部模型服务/)).toBeTruthy();
  await tick(5500);
  expect(paths()).toEqual(["/visit/state", "/visit/join", "/visit/state"]);
  expect(body(1)).toEqual({code: "guest-code-once"});
  expect(body(2)).toEqual({});
  expect(read).not.toHaveBeenCalled();
  expect(write).not.toHaveBeenCalled();
  expect(remove).not.toHaveBeenCalled();
});

it("rechecks the guest session after a failed exchange without replaying the invitation", async () => {
  request.mockResolvedValueOnce(rejected()).mockResolvedValueOnce(rejected())
    .mockResolvedValueOnce(ok({text: "之前的资料", turns: [turn]}));
  await open();
  type("安全码", "expired-code");
  await click("进入访客空间");
  expect(screen.getByRole("alert").textContent).toContain("已经失效");
  expect(field("安全码").value).toBe("");
  expect(document.activeElement).toBe(field("安全码"));
  await click("重新检查连接");
  expect(paths()).toEqual(["/visit/state", "/visit/join", "/visit/state"]);
  expect(body(2)).toEqual({});
  expect(field("资料正文").value).toBe("之前的资料");
  expect(screen.getByText(turn.answer)).toBeTruthy();
});

it("recovers an existing session and leaves Chinese IME composition and Shift+Enter alone", async () => {
  const current: Turn = {...turn, state: "working", answer: ""};
  const viewer = "restored";
  request.mockResolvedValueOnce(ok({viewer, text: "原资料"}))
    .mockResolvedValueOnce(ok({viewer, turns: [current], text: undefined, revision: 1}))
    .mockResolvedValueOnce(ok({viewer, turns: [{...turn, state: "stopped"}], text: undefined, revision: 2}));
  await open();
  type("输入问题", "  " + turn.question + "  ");
  const editor = field("输入问题");
  for (const extra of [{isComposing: true}, {keyCode: 229}, {shiftKey: true}]) {
    expect(fireEvent.keyDown(editor, {key: "Enter", ...extra})).toBe(true);
  }
  expect(paths()).toEqual(["/visit/state"]);
  await act(async () => {fireEvent.keyDown(editor, {key: "Enter"});});
  expect(body(1)).toEqual({question: turn.question, id: expect.stringMatching(/^[a-f0-9]{32}$/)});
  expect(editor.value).toBe("");
  expect(screen.getByRole("status").textContent).toMatch(/正在生成/);
  type("输入问题", "稍后再问");
  fireEvent.keyDown(editor, {key: "Enter"});
  await click("停止生成");
  expect(paths()).toEqual(["/visit/state", "/visit/ask", "/visit/stop"]);
  expect(viewers()).toEqual([null, viewer, viewer]);
  expect(screen.getByRole("status").textContent).toMatch(/已停止/);
  expect(editor.value).toBe("稍后再问");
  expect(field("资料正文").value).toBe("原资料");
});

it("holds a local file in the editor until applied and lets a graph suggestion populate a draft", async () => {
  const text = "青山项目的负责人是测试员。";
  const links = [{kind: "project", label: "青山"}, {kind: "person", label: "测试员"}];
  const viewer = "local-guest";
  request.mockResolvedValueOnce(ok({local: true, viewer})).mockResolvedValueOnce(ok({local: true, viewer, text, revision: 1}))
    .mockResolvedValueOnce(Response.json({sources: [{phrase: text, kind: "负责人", links}]}));
  const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
  await open();
  type("输入问题", "保持未发送");
  expect(button("发送问题").disabled).toBe(true);
  await click("添加资料");
  const file = new File([text], "test-only-name.md");
  Object.defineProperty(file, "arrayBuffer", {value: async () => new TextEncoder().encode(text).buffer});
  const upload = document.querySelector<HTMLInputElement>('input[type="file"]')!;
  await act(async () => {fireEvent.change(upload, {target: {files: [file]}});});
  expect(field("资料正文").value).toBe(text);
  expect(screen.getByText("尚未应用")).toBeTruthy();
  expect(paths()).toEqual(["/visit/state"]);
  await click("使用资料");
  expect(body(1)).toEqual({text});
  expect(button("发送问题").disabled).toBe(false);
  await click("资料与图谱");
  await click("查看知识图谱");
  expect(screen.getByText("青山")).toBeTruthy();
  expect(screen.getByText("测试员")).toBeTruthy();
  await click("引用提问");
  expect(field("输入问题").value).toBe("保持未发送");
  await click("引用提问");
  expect(confirm).toHaveBeenCalledTimes(2);
  expect(field("输入问题").value).toContain("青山项目的负责人");
  expect(button("对话").getAttribute("aria-pressed")).toBe("true");
  expect(paths()).toEqual(["/visit/state", "/visit/text", "/visit/map"]);
  expect(viewers()).toEqual([null, viewer, viewer]);
  expect(body(2)).toEqual({});
});

it("clears applied notes, unsaved edits and turns only after confirmation and ignores a late poll", async () => {
  const previous = {text: "旧资料", turns: [turn], revision: 2};
  let finish!: (response: Response) => void;
  const pending = new Promise<Response>(resolve => {finish = resolve;});
  request.mockResolvedValueOnce(ok(previous)).mockReturnValueOnce(pending)
    .mockResolvedValueOnce(ok({revision: 3}));
  vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
  await open();
  type("输入问题", "旧问题");
  await click("资料与图谱");
  type("资料正文", "未保存的修改");
  await tick(5500);
  await click("清空");
  expect(field("资料正文").value).toBe("未保存的修改");
  expect(paths()).toEqual(["/visit/state", "/visit/state"]);
  await click("清空");
  await act(async () => {finish(ok(previous));});
  expect(paths()).toEqual(["/visit/state", "/visit/state", "/visit/clear"]);
  expect(field("输入问题").value).toBe("");
  expect(field("资料正文").value).toBe("");
  expect(screen.queryByText(turn.question)).toBeNull();
});

it("disables sending until reconnected, then locks and removes visit content on prolonged disconnection", async () => {
  const data = {text: "临时笔记", turns: [turn]};
  request.mockResolvedValueOnce(ok(data)).mockRejectedValueOnce(new TypeError("offline"))
    .mockResolvedValueOnce(ok(data)).mockRejectedValue(new TypeError("offline"));
  await open();
  type("输入问题", "离线草稿");
  await tick(5500);
  expect(button("发送问题").disabled).toBe(true);
  expect(screen.getByRole("alert").textContent).toMatch(/重试/);
  await tick(5500);
  expect(button("发送问题").disabled).toBe(false);
  expect(field("输入问题").value).toBe("离线草稿");
  await tick(33000);
  expect(screen.getByRole("alert").textContent).toMatch(/锁定/);
  expect(screen.queryByLabelText("输入问题")).toBeNull();
  expect(screen.queryByText(turn.answer)).toBeNull();
  expect(screen.queryByLabelText("资料正文")).toBeNull();
  expect(paths().every(path => path === "/visit/state")).toBe(true);
});

it("drops a late answer after the invitation expires without waiting for a new poll", async () => {
  let finish!: (response: Response) => void;
  request.mockResolvedValueOnce(ok({text: "临时资料", expires_at: "2031-01-01T10:00:01Z"}))
    .mockReturnValueOnce(new Promise<Response>(resolve => {finish = resolve;}));
  await open();
  type("输入问题", turn.question);
  await click("发送问题");
  await tick(1001);
  await act(async () => {finish(ok({revision: 1, turns: [turn]}));});
  expect(screen.getByRole("alert").textContent).toMatch(/到期/);
  expect(screen.queryByLabelText("资料正文")).toBeNull();
  expect(screen.queryByText(turn.answer)).toBeNull();
  expect(field("安全码").value).toBe("");
});

it("locks promptly when the host ends access during generation", async () => {
  request.mockResolvedValueOnce(ok({turns: [{...turn, state: "working"}]}))
    .mockResolvedValueOnce(rejected(410));
  await open();
  expect(screen.getByText(turn.answer)).toBeTruthy();
  await tick(500);
  expect(screen.queryByText(turn.answer)).toBeNull();
  expect(screen.getByRole("alert").textContent).toMatch(/结束/);
  expect(field("安全码").value).toBe("");
  await tick(11000);
  expect(paths()).toEqual(["/visit/state", "/visit/state"]);
});

it("binds destructive actions to the displayed viewer and locks on a replaced guest cookie", async () => {
  request.mockResolvedValueOnce(ok({text: "旧资料", viewer: "tab-one"})).mockResolvedValueOnce(rejected())
    .mockResolvedValueOnce(ok({text: "新资料", viewer: "tab-two"}))
    .mockResolvedValueOnce(ok({text: "新资料", viewer: "tab-two"}));
  vi.spyOn(window, "confirm").mockReturnValue(true);
  await open();
  await click("清空");
  expect(paths()).toEqual(["/visit/state", "/visit/clear"]);
  expect(body(1)).toEqual({});
  expect(viewers()).toEqual([null, "tab-one"]);
  expect(field("安全码").value).toBe("");
  expect(screen.queryByLabelText("资料正文")).toBeNull();
  await tick(5500);
  expect(request).toHaveBeenCalledTimes(2);
  await click("重新检查连接");
  await tick(5500);
  expect(paths()).toEqual(["/visit/state", "/visit/clear", "/visit/state", "/visit/state"]);
  expect(viewers()).toEqual([null, "tab-one", null, "tab-two"]);
  expect(field("资料正文").value).toBe("新资料");
});

it("does not discard a graph draft selected while the previous question is in flight", async () => {
  const text = "青山项目的负责人是测试员。";
  const viewer = "graph-guest";
  const fact = {phrase: text, kind: "负责人", links: [{kind: "project", label: "青山"}]};
  let finish!: (response: Response) => void;
  request.mockResolvedValueOnce(ok({text, viewer}))
    .mockResolvedValueOnce(Response.json({sources: [fact]}))
    .mockReturnValueOnce(new Promise<Response>(resolve => {finish = resolve;}));
  vi.spyOn(window, "confirm").mockReturnValue(true);
  await open();
  await click("资料与图谱");
  await click("查看知识图谱");
  await click("对话");
  type("输入问题", turn.question);
  await click("发送问题");
  await click("资料与图谱");
  const useFact = button("引用提问");
  const available = !useFact.disabled;
  if (available) await click("引用提问");
  await act(async () => {finish(ok({text, viewer, revision: 1, turns: [{...turn, id: body(2).id}]}));});
  if (!available) await click("引用提问");
  expect(paths()).toEqual(["/visit/state", "/visit/map", "/visit/ask"]);
  expect(field("输入问题").value).toContain("青山项目的负责人");
});

it("polls by the last complete revision and treats empty replies as successful reconnections", async () => {
  const viewer = "1".repeat(32);
  const unchanged = () => new Response(null, {status: 204});
  request.mockResolvedValueOnce(ok({viewer, text: "红日", revision: 5}))
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce(unchanged())
    .mockResolvedValueOnce(ok({viewer, revision: 7, turns: [turn], text: undefined}))
    .mockResolvedValueOnce(ok({viewer, revision: 7, turns: [turn], text: "海棠"}))
    .mockResolvedValueOnce(unchanged());
  await open();
  await tick(5500);
  expect(screen.getByRole("alert").textContent).toContain("正在重试");
  await tick(5500);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(field("资料正文").value).toBe("红日");
  type("输入问题", turn.question);
  await click("发送问题");
  await tick(5500);
  expect(field("资料正文").value).toBe("海棠");
  await tick(5500);
  const revisions = request.mock.calls.map(([,init]) => new Headers(init?.headers).get("X-AgentDemo-Revision"));
  expect(revisions).toEqual([null,"5","5",null,"5","7"]);
});

const project = {
  phrase: "青山项目的负责人是测试员。", kind: "负责人",
  links: [{kind: "project", label: "青山项目"}, {kind: "person", label: "测试员"}],
};

it.each([true, false])("brings the graph result heading into view, including empty results (%s)", async hasFacts => {
  request.mockResolvedValueOnce(ok({text: project.phrase}))
    .mockResolvedValueOnce(Response.json({sources: hasFacts ? [project] : []}));
  const scroll = vi.fn();
  Object.defineProperty(HTMLHeadingElement.prototype, "scrollIntoView", {value: scroll, configurable: true});
  try {
    await open();
    await click("资料与图谱");
    button("查看知识图谱").focus();
    await click("查看知识图谱");
    const heading = screen.getByRole("heading", {name: "知识图谱"});
    expect(document.activeElement).toBe(heading);
    expect(scroll.mock.contexts).toContain(heading);
    if (!hasFacts) expect(screen.getByText(/暂时没有识别到关系/)).toBeTruthy();
  } finally {
    Reflect.deleteProperty(HTMLHeadingElement.prototype, "scrollIntoView");
  }
});

it.each(["青山项目", "青山工程"])("keeps the %s suffix and invalidates the graph after edits in another tab", async label => {
  const source = {...project, links: [{kind:"project", label}, project.links[1]]};
  request.mockResolvedValueOnce(ok({text: project.phrase}))
    .mockResolvedValueOnce(Response.json({sources: [source]}))
    .mockResolvedValueOnce(ok({text: "另一份资料", revision: 1}));
  await open();
  await click("资料与图谱");
  await click("查看知识图谱");
  await click("引用提问");
  expect(field("输入问题").value).toBe(label + "的负责人是谁？");
  await tick(5500);
  await click("资料与图谱");
  expect(field("资料正文").value).toBe("另一份资料");
  expect(screen.queryByRole("button", {name: "引用提问"})).toBeNull();
});

it("ignores graph responses for replaced text without stealing the chat editor focus", async () => {
  let finish!: (value: Response) => void;
  request.mockResolvedValueOnce(ok({text: project.phrase})).mockReturnValueOnce(new Promise(resolve => {finish = resolve;}))
    .mockResolvedValueOnce(ok({text: "新项目", revision: 1}));
  await open();
  await click("资料与图谱");
  await click("查看知识图谱");
  await click("对话");
  field("输入问题").focus();
  await tick(5500);
  await act(async () => {finish(Response.json({sources: [project]}));});
  expect(document.activeElement).toBe(field("输入问题"));
  expect(screen.queryByRole("button", {name: "引用提问"})).toBeNull();
  expect(field("资料正文").value).toBe("新项目");
});

it("rejects an oversized replacement paste as a whole and keeps all 12,000 Unicode characters at the boundary", async () => {
  const insertion = "文".repeat(11997) + "🌱";
  const next = "前" + insertion + "尾";
  request.mockResolvedValueOnce(ok()).mockResolvedValueOnce(ok({text: next, revision: 1}));
  await open();
  await click("资料与图谱");
  type("资料正文", "前🌿尾");
  const editor = field("资料正文");
  const paste = (value: string) => fireEvent.paste(editor, {clipboardData: {getData: () => value}});
  editor.setSelectionRange(1, 3);
  expect(paste(insertion + "多")).toBe(false);
  expect(editor.value).toBe("前🌿尾");
  expect(screen.getByRole("alert").textContent).toMatch(/12,000/);
  expect(editor.hasAttribute("maxlength")).toBe(false);
  expect(paste(insertion)).toBe(true);
  // jsdom does not implement paste's default text insertion.
  type("资料正文", next);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText("12,000 / 12,000")).toBeTruthy();
  expect(editor.value.endsWith("🌱尾")).toBe(true);
  await click("使用资料");
  expect(body(1).text === next).toBe(true);
});

it("preserves unsent text on oversized or malformed edits and an invalid import", async () => {
  request.mockResolvedValueOnce(ok());
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
  await open();
  await click("资料与图谱");
  type("资料正文", "原稿");
  for (const invalid of ["多".repeat(12001), "断开\uD83C", "无效\0文字"]) {
    type("资料正文", invalid);
    expect(field("资料正文").value === "原稿").toBe(true);
    expect(screen.getByRole("alert")).toBeTruthy();
  }
  const long = "长".repeat(12001);
  const file = new File([long], "long.md");
  Object.defineProperty(file, "arrayBuffer", {value: async () => new TextEncoder().encode(long).buffer});
  const upload = document.querySelector<HTMLInputElement>('input[type="file"]')!;
  await act(async () => {fireEvent.change(upload, {target: {files: [file]}});});
  expect(confirm).not.toHaveBeenCalled();
  expect(screen.getByRole("alert").textContent).toContain("12,000");
  expect(field("资料正文").value).toBe("原稿");
  expect(paths()).toEqual(["/visit/state"]);
});

it("keeps typing focus in chat when a valid graph response arrives after changing panes", async () => {
  let finish!: (value: Response) => void;
  request.mockResolvedValueOnce(ok({text: project.phrase}))
    .mockReturnValueOnce(new Promise(resolve => {finish = resolve;}));
  await open();
  await click("资料与图谱");
  await click("查看知识图谱");
  await click("对话");
  field("输入问题").focus();
  type("输入问题", "正在输入的文字");
  await act(async () => {finish(Response.json({sources: [project]}));});
  expect(document.activeElement).toBe(field("输入问题"));
  expect(field("输入问题").value).toBe("正在输入的文字");
  await click("资料与图谱");
  expect(button("引用提问")).toBeTruthy();
});

it("does not overwrite a newer source with a file chosen before a refresh", async () => {
  request.mockResolvedValueOnce(ok({text: project.phrase})).mockResolvedValueOnce(ok({text: "更近的资料", revision: 1}));
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
  const file = new File(["文件中的文字"], "lagged.md");
  let finish!: (value: ArrayBuffer) => void;
  Object.defineProperty(file, "arrayBuffer", {value: () => new Promise(resolve => {finish = resolve;})});
  await open();
  await click("资料与图谱");
  fireEvent.change(document.querySelector('input[type="file"]')!, {target: {files: [file]}});
  await tick(5500);
  await act(async () => {finish(new TextEncoder().encode("文件中的文字").buffer);});
  expect(field("资料正文").value).toBe("更近的资料");
  expect(screen.getByRole("alert").textContent).toMatch(/未导入/);
  expect(confirm).not.toHaveBeenCalled();
  expect(paths()).toEqual(["/visit/state", "/visit/state"]);
});

const relayError = () => new Response("<html>synthetic relay diagnostic</html>", {
  status: 502, headers: {"Content-Type": "text/html"},
});
const previous = {viewer: "original-tab", text: "临时原文", revision: 2, turns: [turn]};
function expectHidden() {
  expect(screen.queryByText(turn.answer)).toBeNull();
  expect(screen.queryByLabelText("资料正文")).toBeNull();
  expect(screen.queryByLabelText("输入问题")).toBeNull();
  expect(document.body.textContent).not.toContain("synthetic relay diagnostic");
}

it("keeps initial 401 quiet and explains that initial 410 requires a new address and code", async () => {
  request.mockResolvedValueOnce(rejected()).mockResolvedValueOnce(rejected(410));
  await open();
  expect(field("安全码").value).toBe("");
  expect(screen.queryByRole("alert")).toBeNull();
  cleanup();
  await open();
  expect(screen.getByRole("alert").textContent).toMatch(/已结束.*地址.*安全码/);
  expect(paths()).toEqual(["/visit/state", "/visit/state"]);
});

it("hides the entire workspace as soon as sign-out is confirmed and ignores a late state reply", async () => {
  const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
  let poll!: (value: Response) => void, leave!: (value: Response) => void;
  request.mockResolvedValueOnce(ok(previous))
    .mockReturnValueOnce(new Promise(resolve => {poll = resolve;}))
    .mockReturnValueOnce(new Promise(resolve => {leave = resolve;}));
  await open();
  type("输入问题", "未发的草稿");
  await tick(5500);
  await click("退出");
  expect(field("输入问题").value).toBe("未发的草稿");
  await click("退出");
  expect(confirm).toHaveBeenCalledTimes(2);
  expectHidden();
  expect(screen.getByRole("status").textContent).toContain("退出");
  await act(async () => {poll(ok({...previous, revision: 3}));});
  expectHidden();
  await act(async () => {leave(new Response(null, {status: 204}));});
  expect(field("安全码").value).toBe("");
  expect(screen.getByRole("alert").textContent).toContain("已退出");
  expect(paths()).toEqual(["/visit/state", "/visit/state", "/visit/leave"]);
  expect(viewers()).toEqual([null, previous.viewer, previous.viewer]);
  expect(history.state).toBeNull();
});

it("retries only the original exit after an offline failure, with no automatic state restore", async () => {
  vi.spyOn(window, "confirm").mockReturnValue(true);
  request.mockResolvedValueOnce(ok(previous)).mockResolvedValueOnce(relayError())
    .mockResolvedValueOnce(relayError()).mockResolvedValueOnce(new Response(null, {status: 204}));
  await open();
  await tick(5500);
  expect(screen.getByRole("alert").textContent).toContain("重试");
  await click("退出");
  expectHidden();
  expect(screen.getByRole("alert").textContent).toMatch(/未能确认.*退出/);
  expect(screen.queryByText(/已清空/)).toBeNull();
  transition("pagehide");
  transition("pageshow");
  fireEvent(window, new Event("online"));
  await tick(61000);
  expectHidden();
  expect(paths()).toEqual(["/visit/state", "/visit/state", "/visit/leave"]);
  await click("重试退出");
  expect(paths().at(-1)).toBe("/visit/leave");
  expect(viewers()).toEqual([null, previous.viewer, previous.viewer, previous.viewer]);
  expect(field("安全码").value).toBe("");
  expect(history.state).toBeNull();
});

it("retains only a non-sensitive history flag after an unconfirmed exit and never revokes a different session on reload", async () => {
  vi.spyOn(window, "confirm").mockReturnValue(true);
  request.mockResolvedValueOnce(ok(previous)).mockRejectedValueOnce(new TypeError("offline"))
    .mockResolvedValueOnce(rejected(409)).mockResolvedValueOnce(ok({viewer: "replacement"}));
  await open();
  await click("退出");
  expect(Object.values(history.state ?? {})).toEqual([true]);
  cleanup();
  await open();
  expectHidden();
  expect(paths()).toEqual(["/visit/state", "/visit/leave"]);
  expect(screen.queryByRole("button", {name: "重试退出"})).toBeNull();
  expect(screen.queryByRole("button", {name: "重新检查连接"})).toBeNull();
  expect(screen.getByRole("alert").textContent).toContain("邀请人");
  type("安全码", "new-code");
  await click("进入访客空间");
  expectHidden();
  expect(screen.getByRole("alert").textContent).toContain("邀请人");
  type("安全码", "different-code");
  await click("进入访客空间");
  expect(paths()).toEqual(["/visit/state", "/visit/leave", "/visit/join", "/visit/join"]);
  expect(viewers()).toEqual([null, previous.viewer, null, null]);
  expect(history.state).toBeNull();
  expect(field("资料正文").value).toBe("");
});

it("bounds disconnection even when the last poll is stalled, without replaying a code or question", async () => {
  let finish!: (value: Response) => void;
  request.mockResolvedValueOnce(ok(previous)).mockResolvedValueOnce(relayError())
    .mockResolvedValueOnce(relayError()).mockResolvedValueOnce(relayError()).mockResolvedValueOnce(relayError())
    .mockReturnValueOnce(new Promise(resolve => {finish = resolve;}));
  await open();
  await tick(5500);
  await tick(24501);
  expectHidden();
  expect(screen.getByRole("alert").textContent).toMatch(/锁定/);
  await act(async () => {finish(ok(previous));});
  await tick(36000);
  expectHidden();
  expect(paths()).toEqual(Array(6).fill("/visit/state"));
});

it("does not issue a blind sign-out if the original viewer is unavailable", async () => {
  vi.spyOn(window, "confirm").mockReturnValue(true);
  request.mockResolvedValueOnce(ok({...previous, viewer: undefined}));
  await open();
  await click("退出");
  await tick(15000);
  expectHidden();
  expect(paths()).toEqual(["/visit/state"]);
  expect(screen.getByRole("alert").textContent).toMatch(/未能确认上次退出/);
  expect(screen.queryByRole("button", {name: "重试退出"})).toBeNull();
});

it("keeps a sign-out retry bound to the old viewer if the session changed in a second tab", async () => {
  vi.spyOn(window, "confirm").mockReturnValue(true);
  request.mockResolvedValueOnce(ok(previous)).mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce(rejected(401));
  await open();
  await click("退出");
  await click("重试退出");
  expectHidden();
  expect(screen.getByRole("alert").textContent).toMatch(/身份已失效或更换/);
  expect(screen.queryByRole("button", {name: "重新检查连接"})).toBeNull();
  cleanup();
  await open();
  expectHidden();
  expect(paths()).toEqual(["/visit/state", "/visit/leave", "/visit/leave"]);
  expect(viewers()).toEqual([null, previous.viewer, previous.viewer]);
});

it("does not claim sign-out succeeded when a relay returns HTTP 200 with a snapshot", async () => {
  vi.spyOn(window, "confirm").mockReturnValue(true);
  request.mockResolvedValueOnce(ok(previous)).mockResolvedValueOnce(ok(previous));
  await open();
  await click("退出");
  expectHidden();
  expect(screen.getByRole("alert").textContent).toContain("未能确认服务端退出");
  expect(button("重试退出").disabled).toBe(false);
});

it.each(["发送问题", "使用资料"])("locks on lost contact despite repeated failed %s attempts before the first poll", async action => {
  request.mockResolvedValueOnce(ok(previous));
  vi.spyOn(window, "confirm").mockReturnValue(true);
  await open();
  if (action === "使用资料") {
    await click("资料与图谱");
    type("资料正文", "未上传的原稿");
  } else type("输入问题", "我的问题");
  for (let attempt = 0; attempt < 7; attempt++) {
    await tick(4000);
    let finish!: (value: Response) => void;
    request.mockReturnValueOnce(new Promise(resolve => {finish = resolve;}));
    await click(action);
    await tick(100);
    await act(async () => {finish(relayError());});
  }
  expect(paths().filter(path => path === "/visit/state")).toHaveLength(1);
  expect(field("资料正文")).toBeTruthy();
  await tick(1301);
  expectHidden();
  expect(screen.getByRole("alert").textContent).toMatch(/锁定/);
});

it("extends the local privacy timeout after an unchanged but authenticated response", async () => {
  request.mockResolvedValueOnce(ok(previous))
    .mockImplementation(() => Promise.resolve(new Response(null, {status: 204})));
  await open();
  await tick(66000);
  expect(field("资料正文").value).toBe(previous.text);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(paths().length).toBeGreaterThan(10);
});
