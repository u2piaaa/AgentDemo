// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { GuestApp } from "./GuestApp";
import type { Snapshot } from "./client";

const viewer = "a".repeat(32);
const expires_at = "2031-01-01T11:00:00Z";
const saved = {
  viewer, expires_at, local: true, external: false, revision: 5, text: "只属于原访客的资料",
  turns: [{id: "c".repeat(32), serial: 5, question: "会议在哪里？", answer: "旧回答在青云厅",
    sources: ["旧引文在青云厅"], state: "done"}],
} satisfies Snapshot;
const previous = {...saved, revision: 2, text: "当前页面已确认的资料", turns: []};
const checked = (changes = {}) => Response.json({
  check: true, viewer, revision: 5, text_revision: 4, expires_at, ...changes,
});
const state = vi.fn<() => Promise<Response>>();
const check = vi.fn<() => Promise<Response>>();
const command = vi.fn<() => Promise<Response>>();
const requests = vi.fn<typeof fetch>();
const tick = (ms = 0) => act(() => vi.advanceTimersByTimeAsync(ms));
const open = async () => {render(<GuestApp/>); await tick();};
const button = (name: string) => screen.getByRole("button", {name}) as HTMLButtonElement;
const click = (name: string) => act(async () => {fireEvent.click(button(name));});
const checks = () => requests.mock.calls.filter(([, init]) =>
  new Headers(init?.headers).get("X-AgentDemo-Check") === "1");
const viewers = () => checks().map(([, init]) => new Headers(init?.headers).get("X-AgentDemo-Viewer"));

function pending() {
  let finish!: (response: Response) => void;
  const reply = new Promise<Response>(resolve => {finish = resolve;});
  return {reply, finish: (response: Response) => act(async () => {finish(response);})};
}

// An active stream can outlast the privacy clock without proving the session is still valid.
function download(snapshot: Snapshot = saved) {
  const bytes = new TextEncoder().encode(JSON.stringify(snapshot));
  const size = Math.floor(bytes.length / 10);
  let stream!: ReadableStreamDefaultController<Uint8Array>;
  let offset = 0;
  let closed = false;
  const body = new ReadableStream<Uint8Array>({
    start(controller) { stream = controller; },
    cancel() { closed = true; },
  });
  state.mockResolvedValueOnce(new Response(body, {headers: {"Content-Type": "application/json"}}));
  return {
    chunk: () => act(async () => {
      if (closed) return;
      stream.enqueue(bytes.slice(offset, offset + size));
      offset += size;
    }),
    finish: () => act(async () => {
      if (closed) return;
      stream.enqueue(bytes.slice(offset));
      stream.close();
    }),
  };
}

function expectPrivate() {
  expect(screen.queryByDisplayValue(saved.text)).toBeNull();
  expect(document.body.textContent).not.toContain(saved.text);
  expect(document.body.textContent).not.toContain(saved.turns[0].question);
  expect(document.body.textContent).not.toContain(saved.turns[0].answer);
  expect(document.body.textContent).not.toContain(saved.turns[0].sources[0]);
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2031-01-01T10:00:00Z"));
  history.replaceState(null, "");
  state.mockReset().mockImplementation(() => new Promise(() => {}));
  check.mockReset().mockImplementation(async () => checked());
  command.mockReset().mockRejectedValue(new Error("Unexpected command"));
  vi.stubGlobal("fetch", requests.mockReset().mockImplementation((url, init) => {
    if (url !== "/visit/state") return command();
    return new Headers(init?.headers).get("X-AgentDemo-Check") === "1" ? check() : state();
  }));
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

async function openPrevious() {
  state.mockResolvedValueOnce(Response.json(previous));
  check.mockResolvedValueOnce(checked({revision: previous.revision, text_revision: previous.revision}));
  await open();
  expect(screen.getByDisplayValue(previous.text)).toBeTruthy();
  expect(viewers()).toEqual([viewer]);
  requests.mockClear();
}

it("loads an empty snapshot and accepts a fast 204 poll without extra session checks", async () => {
  state.mockResolvedValueOnce(Response.json({...previous, text: "", revision: 0}))
    .mockResolvedValueOnce(new Response(null, {status: 204}));
  await open();
  expect(requests).toHaveBeenCalledTimes(1);
  await tick(6001);
  expect(requests.mock.calls.map(([url]) => url)).toEqual(["/visit/state", "/visit/state"]);
  expect(check).not.toHaveBeenCalled();
  expect(screen.getByLabelText("资料正文")).toBeTruthy();
});

it("holds off a rate-limited poll for six seconds and reconnects on 204", async () => {
  await openPrevious();
  state.mockResolvedValueOnce(Response.json({detail: "请求过多，请稍后重试。"}, {status: 429}))
    .mockResolvedValueOnce(new Response(null, {status: 204}));
  await tick(5500);
  expect(screen.getByRole("alert").textContent).toContain("请求较多，6 秒后重试");
  await tick(5999);
  expect(requests).toHaveBeenCalledTimes(1);
  await tick(1);
  expect(requests.mock.calls.map(([url]) => url)).toEqual(["/visit/state", "/visit/state"]);
  expect(viewers()).toEqual([]);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByDisplayValue(previous.text)).toBeTruthy();
});

it.each(["document", "history"])("rechecks a fast first snapshot with only %s before displaying it", async kind => {
  const final = pending();
  state.mockResolvedValueOnce(Response.json(kind === "document" ? {...saved, turns: []} : {...saved, text: ""}));
  check.mockReturnValueOnce(final.reply);
  await open();
  expectPrivate();
  expect(viewers()).toEqual([viewer]);
  await final.finish(checked());
  if (kind === "document") expect(screen.getByDisplayValue(saved.text)).toBeTruthy();
  else expect(screen.getByText(saved.turns[0].answer)).toBeTruthy();
});

it("refuses to restore private content that has no viewer to revalidate", async () => {
  state.mockResolvedValueOnce(Response.json({...saved, viewer: undefined}));
  await open();
  expectPrivate();
  expect(screen.getByLabelText("安全码")).toBeTruthy();
  expect(check).not.toHaveBeenCalled();
});

it("rejects a buffered first snapshot revoked before it arrives in under five seconds", async () => {
  const first = pending();
  state.mockReturnValueOnce(first.reply);
  await open();
  await tick(4900);
  expect(check).not.toHaveBeenCalled();
  check.mockResolvedValueOnce(Response.json({detail: "访问已结束。"}, {status: 410}));
  await first.finish(Response.json(saved));
  expectPrivate();
  expect(viewers()).toEqual([viewer]);
  expect(screen.getByLabelText("安全码")).toBeTruthy();
});

it("cancels recovery and ignores its late response after retrying with a new visitor", async () => {
  const first = pending();
  const replacement = {...previous, viewer: "b".repeat(32)};
  state.mockReturnValueOnce(first.reply).mockResolvedValueOnce(Response.json(replacement))
    .mockResolvedValueOnce(new Response(null, {status: 204}));
  await open();
  await tick(7000);
  await click("取消恢复");
  expect(requests.mock.calls[0][1]?.signal?.aborted).toBe(true);
  expectPrivate();
  check.mockResolvedValueOnce(checked({viewer: replacement.viewer, revision: 2, text_revision: 2}));
  await click("重新检查连接");
  expect(screen.getByDisplayValue(replacement.text)).toBeTruthy();
  await first.finish(Response.json(saved));
  await tick(5500);
  expectPrivate();
  expect(screen.getByDisplayValue(replacement.text)).toBeTruthy();
  expect(command).not.toHaveBeenCalled();
  expect(viewers()).toEqual([null, replacement.viewer]);
  expect(requests.mock.calls.map(([, init]) => new Headers(init?.headers).get("X-AgentDemo-Viewer")))
    .toEqual([null, null, null, replacement.viewer, replacement.viewer]);
});

it.each(["poll", "conflict"])("lets the visitor exit while a slow %s sync is in progress", async reason => {
  const update = pending();
  const exit = pending();
  await openPrevious();
  state.mockReturnValueOnce(update.reply);
  vi.spyOn(window, "confirm").mockReturnValue(true);
  if (reason === "conflict") {
    command.mockResolvedValueOnce(Response.json({code: "text_changed", detail: "请核对资料。"}, {status: 409}));
    fireEvent.change(screen.getByLabelText("输入问题"), {target: {value: "谁负责？"}});
    await click("发送问题");
  } else await tick(5500);
  const transfer = requests.mock.calls.at(-1)?.[1]?.signal;
  expect(button("退出").disabled).toBe(false);
  await tick(7000);
  expect(viewers()).toEqual([viewer]);
  expect(button("清空").disabled).toBe(reason === "conflict");
  expect(button("退出").disabled).toBe(false);
  command.mockReturnValueOnce(exit.reply);
  await click("退出");
  expect(transfer?.aborted).toBe(true);
  expect(screen.queryByLabelText("资料正文")).toBeNull();
  const [url, options] = requests.mock.calls.at(-1)!;
  expect(url).toBe("/visit/leave");
  expect(new Headers(options?.headers).get("X-AgentDemo-Viewer")).toBe(viewer);
  await exit.finish(new Response(null, {status: 204}));
  await update.finish(Response.json(saved));
  await tick(12000);
  expectPrivate();
  expect(screen.queryByLabelText("资料正文")).toBeNull();
  expect(screen.getByLabelText("安全码")).toBeTruthy();
  expect(requests.mock.calls.at(-1)?.[0]).toBe("/visit/leave");
});

it("recovers a 49-second download only after another authenticated check at completion", async () => {
  // Twelve turns and their sources produce about 88 KB, as on a slow first visit.
  const sources = ["资料摘录", "工作记录", "会议摘要"].map(text => text.repeat(90));
  const extra = Array.from({length: 11}, (_, index) => ({
    ...saved.turns[0], serial: 6 + index, id: String(index + 1).padStart(32, "0"),
    question: "这是长问题".repeat(87), answer: sources.join("\n\n"), sources,
  }));
  const transfer = download({...saved, revision: 16, turns: [...saved.turns, ...extra]});
  check.mockImplementation(async () => checked({revision: 16}));
  const final = pending();
  await open();
  for (let elapsed = 5000; elapsed <= 45000; elapsed += 5000) {
    await tick(5000);
    await transfer.chunk();
    expectPrivate();
    expect(checks()).toHaveLength(Math.floor(elapsed / 6000));
  }
  await tick(4000);
  expect(checks()).toHaveLength(8);
  check.mockReturnValueOnce(final.reply);
  await transfer.finish();
  expectPrivate();
  expect(viewers()).toEqual([null, ...Array(8).fill(viewer)]);
  for (const [url, init] of checks()) {
    expect(url).toBe("/visit/state");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual({});
  }
  await final.finish(checked({revision: 16}));
  expect(screen.getByDisplayValue(saved.text)).toBeTruthy();
  expect(screen.getByText(saved.turns[0].answer)).toBeTruthy();
  expect(screen.getAllByRole("article")).toHaveLength(12);
});

it.each(["another viewer", "expired", "offline"])("keeps the downloaded text hidden on final check: %s", async reason => {
  const first = pending();
  state.mockReturnValueOnce(first.reply);
  await open();
  await tick(7000);
  if (reason === "offline") check.mockRejectedValueOnce(new TypeError("offline"));
  else check.mockResolvedValueOnce(checked(reason === "expired"
    ? {expires_at: new Date(Date.now() - 1).toISOString()} : {viewer: "b".repeat(32)}));
  await first.finish(Response.json(saved));
  expectPrivate();
  expect(viewers()).toEqual([null, viewer]);
});

it("discards a slow cross-tab snapshot cleared after the last check", async () => {
  const poll = pending();
  const cleared = pending();
  await openPrevious();
  state.mockReturnValueOnce(poll.reply).mockReturnValueOnce(cleared.reply);
  await tick(5500 + 7000);
  check.mockImplementation(async () => checked({revision: 6, text_revision: 6}));
  await poll.finish(Response.json(saved));
  expectPrivate();
  expect(viewers()).toEqual([viewer, viewer]);
  await cleared.finish(Response.json({...previous, revision: 6, text: ""}));
  expectPrivate();
  expect((screen.getByLabelText("资料正文") as HTMLTextAreaElement).value).toBe("");
  expect(viewers()).toEqual([viewer, viewer, viewer]);
});

it("locks on revocation during a slow poll even if the previous download still completes", async () => {
  const poll = pending();
  await openPrevious();
  state.mockReturnValueOnce(poll.reply);
  check.mockResolvedValueOnce(Response.json({detail: "访问已结束。"}, {status: 410}));
  await tick(5500 + 6000);
  expect(viewers()).toEqual([viewer]);
  expect(screen.queryByLabelText("资料正文")).toBeNull();
  await poll.finish(Response.json(saved));
  expectPrivate();
  expect(screen.queryByLabelText("资料正文")).toBeNull();
});

it("extends the 30-second privacy clock on a valid check but never on incoming bytes alone", async () => {
  await openPrevious();
  const transfer = download();
  check.mockResolvedValueOnce(checked()).mockImplementation(() => new Promise(() => {}));
  await tick(5500);
  for (let i = 0; i < 7; i++) {
    await tick(5000);
    await transfer.chunk();
  }
  // First successful check at 11.5s, then no authenticated contact.
  await tick(999);
  expect(screen.getByDisplayValue(previous.text)).toBeTruthy();
  await tick(2);
  expect(screen.queryByLabelText("资料正文")).toBeNull();
  await transfer.finish();
  expectPrivate();
});

it("ignores late success after pagehide and after the resumed download stalls for 15 seconds", async () => {
  const first = pending();
  const final = pending();
  const resumed = pending();
  state.mockReturnValueOnce(first.reply).mockReturnValueOnce(resumed.reply);
  await open();
  await tick(7000);
  check.mockReturnValueOnce(final.reply);
  await first.finish(Response.json(saved));
  expectPrivate();
  fireEvent(window, new Event("pagehide"));
  await final.finish(checked());
  expectPrivate();
  expect(viewers()).toEqual([null, viewer]);

  const event = new Event("pageshow");
  Object.defineProperty(event, "persisted", {value: true});
  fireEvent(window, event);
  await tick(1501);
  expect(screen.queryByLabelText("安全码")).toBeNull();
  expect(button("取消恢复")).toBeTruthy();
  await tick(13500);
  expect(state).toHaveBeenCalledTimes(2);
  expect(screen.getByRole("alert").textContent).toContain("超时");
  await resumed.finish(Response.json(saved));
  expectPrivate();
});
