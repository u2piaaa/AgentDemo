// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { GuestApp } from "./GuestApp";
import type { Snapshot } from "./client";

const viewer = "a".repeat(32);
const expires_at = "2031-01-01T11:00:00Z";
const initial: Snapshot = {viewer, expires_at, local: true, external: false, revision: 0, text: "", turns: []};
const draft = "海棠项目的会议地点是青云厅。";
const saved = {...initial, revision: 1, text: draft};
const receipt = () => Response.json({...saved, text: undefined, text_accepted: true});
const checked = (revision: number, text_revision = revision) =>
  Response.json({check: true, viewer, revision, text_revision, expires_at});
const state = vi.fn<() => Promise<Response>>();
const check = vi.fn<() => Promise<Response>>();
const requests = vi.fn<typeof fetch>();
const uploads = () => requests.mock.calls.filter(([url]) => url === "/visit/text");
const tick = (ms = 0) => act(() => vi.advanceTimersByTimeAsync(ms));
const button = (name: string) => screen.getByRole("button", {name}) as HTMLButtonElement;
const click = (name: string) => act(async () => {fireEvent.click(button(name));});

function pending() {
  let finish!: (response: Response) => void;
  const reply = new Promise<Response>(resolve => {finish = resolve;});
  return {reply, finish: (response: Response) => act(async () => {finish(response);})};
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2031-01-01T10:00:00Z"));
  history.replaceState(null, "");
  state.mockReset().mockResolvedValueOnce(Response.json(initial));
  check.mockReset().mockImplementation(async () => checked(0));
  vi.spyOn(window, "confirm").mockReturnValue(true);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

async function start(idle = 0, text = draft) {
  const ack = pending();
  vi.stubGlobal("fetch", requests.mockReset().mockImplementation(async (url, init) => {
    if (url === "/visit/text") return ack.reply;
    if (url === "/visit/leave") return new Response(null, {status: 204});
    if (url !== "/visit/state") throw new Error("Unexpected request");
    return new Headers(init?.headers).get("X-AgentDemo-Check") === "1" ? check() : state();
  }));
  render(<GuestApp/>);
  await tick(idle);
  fireEvent.change(screen.getByLabelText("资料正文"), {target: {value: text}});
  await click("使用资料");
  return ack;
}

it("requires no additional check or snapshot for a prompt acknowledgement", async () => {
  const ack = await start();
  await tick(5999);
  await ack.finish(receipt());
  expect(screen.getByText("已应用")).toBeTruthy();
  expect(requests.mock.calls.map(([url]) => url)).toEqual(["/visit/state", "/visit/text"]);
});

it("keeps a 12,000-character upload live only on authenticated checks and verifies after receipt", async () => {
  const text = "资料".repeat(6000);
  const ack = await start(5400, text);
  await tick(5999);
  expect(check).not.toHaveBeenCalled();
  await tick(1);
  expect(screen.getByRole("status").textContent).toContain("正在提交资料");
  expect(button("退出").disabled).toBe(false);
  await tick(18601);
  expect(screen.getByDisplayValue(text)).toBeTruthy();
  expect(check).toHaveBeenCalledTimes(4);
  const proof = pending();
  check.mockReturnValueOnce(proof.reply);
  await ack.finish(receipt());
  expect(check).toHaveBeenCalledTimes(5);
  expect(screen.getByRole("status").textContent).toContain("正在核对资料");
  expect(screen.getByText("尚未应用")).toBeTruthy();
  await proof.finish(checked(1));
  expect(screen.getByText("已应用")).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(state).toHaveBeenCalledTimes(1);
  expect(uploads()).toHaveLength(1);
  for (const [, init] of requests.mock.calls.slice(2)) {
    expect(new Headers(init?.headers).get("X-AgentDemo-Viewer")).toBe(viewer);
    expect(init?.body).toBe("{}");
  }
});

it.each(["", "其他页面的新资料"])("does not display a late success after another tab saved %j", async text => {
  const ack = await start();
  await tick(8000);
  check.mockResolvedValueOnce(checked(2));
  const fresh = pending();
  state.mockReturnValueOnce(fresh.reply);
  await ack.finish(receipt());
  expect(screen.getByText("尚未应用")).toBeTruthy();
  expect(button("使用资料").disabled).toBe(true);
  await fresh.finish(Response.json({...initial, revision: 2, text}));
  expect(screen.getByDisplayValue(draft)).toBeTruthy();
  expect(screen.getByText("尚未应用")).toBeTruthy();
  if (text) expect(screen.getByText(text)).toBeTruthy();
  expect(screen.getByRole("alert").textContent).toContain("核对");
  expect(state).toHaveBeenCalledTimes(2);
  expect(uploads()).toHaveLength(1);
});

it.each([408, 504])("resolves an ambiguous %i using one read without a duplicate write or stale alert", async status => {
  const ack = await start();
  const fresh = pending();
  state.mockReturnValueOnce(fresh.reply);
  await ack.finish(new Response(status === 408 ? null : "relay", {status}));
  expect(screen.getByRole("status").textContent).toContain("正在核对资料");
  await click("使用资料");
  expect(uploads()).toHaveLength(1);
  await fresh.finish(Response.json(saved));
  expect(state).toHaveBeenCalledTimes(2);
  expect(button("使用资料").disabled).toBe(true);
  expect(screen.getByText("已应用")).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(uploads()).toHaveLength(1);
});

it("retains the draft after a 408 and 204 until a later poll confirms the exact text", async () => {
  const ack = await start();
  state.mockResolvedValueOnce(new Response(null, {status: 204})).mockResolvedValueOnce(Response.json(saved));
  await ack.finish(new Response(null, {status: 408}));
  expect(state).toHaveBeenCalledTimes(2);
  expect(screen.getByDisplayValue(draft)).toBeTruthy();
  expect(screen.getByRole("alert").textContent).toContain("上传超时");
  await tick(5500);
  expect(screen.getByText("已应用")).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(uploads()).toHaveLength(1);
});

const limited = () => Response.json({detail: "请求过多，请稍后重试。"}, {status: 429});

it("reads back an acknowledged write after a 429 on the final check", async () => {
  const ack = await start();
  await tick(6100);
  check.mockResolvedValueOnce(limited());
  state.mockResolvedValueOnce(Response.json(saved));
  await ack.finish(receipt());
  expect(check).toHaveBeenCalledTimes(2);
  expect(state).toHaveBeenCalledTimes(2);
  expect(screen.getByText("已应用")).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(uploads()).toHaveLength(1);
});

it("backs off when both final check and readback are limited, then clears the warning on confirmation", async () => {
  const ack = await start();
  await tick(6100);
  check.mockResolvedValueOnce(limited());
  state.mockResolvedValueOnce(limited()).mockResolvedValueOnce(Response.json(saved));
  await ack.finish(receipt());
  await tick(5999);
  expect(state).toHaveBeenCalledTimes(2);
  expect(screen.getByText("尚未应用")).toBeTruthy();
  expect(screen.getByRole("alert").textContent).toContain("6 秒后重试");
  await tick(1);
  expect(screen.getByText("已应用")).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(uploads()).toHaveLength(1);
});

it("reports a rejected text request without checking it as a possible success", async () => {
  const ack = await start();
  await tick(6100);
  await ack.finish(limited());
  expect(screen.getByRole("alert").textContent).toContain("请求过多");
  expect(screen.getByText("尚未应用")).toBeTruthy();
  expect(check).toHaveBeenCalledTimes(1);
  expect(state).toHaveBeenCalledTimes(1);
  expect(uploads()).toHaveLength(1);
});

it.each([401, 410])("hides content without a readback after a final %i", async status => {
  const ack = await start();
  await tick(6100);
  check.mockResolvedValueOnce(Response.json({detail: "访问已结束"}, {status}));
  await ack.finish(receipt());
  expect(screen.queryByLabelText("资料正文")).toBeNull();
  expect(state).toHaveBeenCalledTimes(1);
  expect(uploads()).toHaveLength(1);
});

it("never reads back a cancelled final check even if a 429 arrives late", async () => {
  const ack = await start();
  await tick(6100);
  const proof = pending();
  check.mockReturnValueOnce(proof.reply);
  await ack.finish(receipt());
  const active = requests.mock.calls.at(-1)![1]?.signal;
  await click("退出");
  expect(active?.aborted).toBe(true);
  await proof.finish(limited());
  expect(screen.queryByLabelText("资料正文")).toBeNull();
  expect(state).toHaveBeenCalledTimes(1);
  expect(uploads()).toHaveLength(1);
});

it("reads back an acknowledgement arriving after 36 seconds despite recent successful checks", async () => {
  const ack = await start();
  state.mockResolvedValueOnce(Response.json(saved));
  await tick(30000);
  vi.setSystemTime(Date.now() + 6100);
  await ack.finish(receipt());
  expect(state).toHaveBeenCalledTimes(2);
  expect(screen.getByText("已应用")).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(uploads()).toHaveLength(1);
});

it("preserves a new answer from another tab when the submitted text is still current", async () => {
  const ack = await start();
  await tick(6100);
  check.mockResolvedValueOnce(checked(2, 1));
  const turn = {id: "c".repeat(32), question: "在哪里？", answer: "青云厅。", sources: [], state: "done"};
  state.mockResolvedValueOnce(Response.json({...saved, revision: 2, turns: [turn]}));
  await ack.finish(receipt());
  expect(screen.getByText("已应用")).toBeTruthy();
  expect(screen.getByText(turn.answer)).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(uploads()).toHaveLength(1);
});

it("blocks repeated submissions and locks at 30 seconds after seven consecutive 504 relay errors", async () => {
  const ack = await start();
  state.mockImplementation(async () => new Response("relay", {status: 504}));
  await ack.finish(new Response("relay", {status: 504}));
  for (let attempt = 1; attempt < 7; attempt++) {
    await tick(4100);
    expect(button("使用资料").disabled).toBe(true);
    await click("使用资料");
  }
  await tick(29999 - 6 * 4100);
  expect(screen.getByDisplayValue(draft)).toBeTruthy();
  // One failed write, one immediate read and five polls failed after the initial state.
  expect(requests.mock.calls.slice(1).map(([url]) => url)).toEqual(["/visit/text", ...Array(6).fill("/visit/state")]);
  await tick(1);
  expect(screen.queryByLabelText("资料正文")).toBeNull();
  expect(screen.getByRole("alert").textContent).toContain("锁定");
  expect(uploads()).toHaveLength(1);
});

it("aborts an outstanding probe before the final check and never trusts a different viewer", async () => {
  const ack = await start();
  const pendingCheck = pending();
  check.mockReturnValueOnce(pendingCheck.reply).mockResolvedValueOnce(Response.json({
    check: true, viewer: "b".repeat(32), revision: 1, text_revision: 1, expires_at,
  }));
  await tick(6100);
  const probe = requests.mock.calls.at(-1)![1]?.signal;
  await ack.finish(receipt());
  expect(probe?.aborted).toBe(true);
  expect(check).toHaveBeenCalledTimes(2);
  expect(screen.queryByLabelText("资料正文")).toBeNull();
  await pendingCheck.finish(checked(1));
  expect(screen.queryByLabelText("资料正文")).toBeNull();
  expect(state).toHaveBeenCalledTimes(1);
  expect(uploads()).toHaveLength(1);
});

it("does not accept a readback older than a verified clear, or overwrite a newer unsent draft", async () => {
  const ack = await start();
  await tick(6300);
  check.mockResolvedValueOnce(checked(2));
  state.mockResolvedValueOnce(Response.json(saved)).mockResolvedValueOnce(Response.json({...initial, revision: 2}));
  await ack.finish(receipt());
  expect(screen.getByText("尚未应用")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("资料正文"), {target: {value: "刚改的草稿"}});
  await tick(5500);
  expect(screen.getByDisplayValue("刚改的草稿")).toBeTruthy();
  expect(screen.queryByText("查看当前已应用的资料")).toBeNull();
  expect(uploads()).toHaveLength(1);
});

it("keeps a slow readback bound to the original viewer and document, and allows immediate sign-out", async () => {
  const ack = await start();
  const fresh = pending();
  state.mockReturnValueOnce(fresh.reply);
  await tick(7000);
  await ack.finish(new Response("bad relay", {status: 504}));
  const read = requests.mock.calls.at(-1)![1];
  expect(new Headers(read?.headers).get("X-AgentDemo-Viewer")).toBe(viewer);
  expect(new Headers(read?.headers).get("X-AgentDemo-Revision")).toBe("0");
  await tick(8000);
  expect(button("使用资料").disabled).toBe(true);
  expect(button("退出").disabled).toBe(false);
  expect(check).toHaveBeenCalledTimes(2);
  await click("退出");
  expect(read?.signal?.aborted).toBe(true);
  expect(requests.mock.calls.at(-1)![0]).toBe("/visit/leave");
  expect(new Headers(requests.mock.calls.at(-1)![1]?.headers).get("X-AgentDemo-Viewer")).toBe(viewer);
  await fresh.finish(Response.json(saved));
  expect(screen.queryByLabelText("资料正文")).toBeNull();
  expect(uploads()).toHaveLength(1);
});

it.each(["退出", "pagehide", "unmount", "revoked"])("aborts on %s and ignores an eventual acknowledgement", async action => {
  const ack = await start();
  if (action === "revoked") check.mockResolvedValueOnce(Response.json({detail: "访问已结束"}, {status: 401}));
  await tick(6000);
  if (action === "退出") await click("退出");
  if (action === "pagehide") fireEvent(window, new Event("pagehide"));
  if (action === "unmount") cleanup();
  expect(uploads()[0][1]?.signal?.aborted).toBe(true);
  expect(screen.queryByDisplayValue(draft)).toBeNull();
  await ack.finish(receipt());
  await tick(12000);
  expect(screen.queryByLabelText("资料正文")).toBeNull();
  expect(check).toHaveBeenCalledTimes(1);
  expect(state).toHaveBeenCalledTimes(1);
  expect(uploads()).toHaveLength(1);
});
