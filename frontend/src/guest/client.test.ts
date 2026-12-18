import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { describe as explain, readDocument, sessionError, visit, VisitError, type Snapshot, type Turn } from "./client";

const request = vi.fn<typeof fetch>();
beforeEach(() => {vi.stubGlobal("fetch", request.mockReset());});
afterEach(() => {vi.unstubAllGlobals();});

it("uses same-origin, uncached visitor-only JSON requests for every action", async () => {
  const actions = ["state", "join", "text", "map", "ask", "stop", "clear", "leave"] as const;
  for (const action of actions) {
    const payload: Record<string, string> = {};
    if (action === "join") payload.code = "fixture-key";
    if (action === "text") payload.text = "临时文档";
    if (action === "ask") Object.assign(payload, {question: "测试问题", id: "d".repeat(32)});
    const data = {expires_at: "2031-01-01T10:15:00Z", revision: 2, local: false, external: false, turns: []};
    const response = action === "leave" ? new Response(null, {status: 204})
      : Response.json(action === "map" ? {sources: []} : data);
    request.mockResolvedValueOnce(response);
    const result = await visit(action, payload);
    expect(request).toHaveBeenLastCalledWith("/visit/" + action, {
      method: "POST", headers: {"Content-Type": "application/json", "X-AgentDemo-Visitor": "1"},
      credentials: "same-origin", cache: "no-store", redirect: "error",
      signal: expect.any(AbortSignal), body: JSON.stringify(payload),
    });
    if (action === "leave") expect(result).toBeUndefined();
    else expect(result).toEqual(action === "map" ? {sources: []} : data);
  }
  expect(request).toHaveBeenCalledTimes(actions.length);
});

it("distinguishes guest expiry from service failures without exposing server or browser details", async () => {
  for (const status of [401, 410, 429, 503]) {
    request.mockResolvedValueOnce(Response.json({detail: "请稍后重试。"}, {status}));
    const error = await visit("state").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(VisitError);
    expect(sessionError(error)).toBe([401, 410].includes(status));
    expect(explain(error)).toBe("请稍后重试。");
  }
  request.mockResolvedValueOnce(new Response("<html>upstream details</html>", {status: 401}));
  await expect(visit("state")).rejects.toMatchObject({status: 0, message: expect.stringContaining("中断")});
  expect(explain(new TypeError("sensitive address"))).not.toContain("sensitive address");
});

it.each([
  {revision: 0, turns: [], expires_at: "not a date"},
  {revision: "1", turns: [], expires_at: "2031-01-01T10:15:00Z"},
  {revision: 1, turns: {}, expires_at: "2031-01-01T10:15:00Z"},
])("rejects unrecognizable workspace state %o", async invalid => {
  request.mockResolvedValueOnce(Response.json(invalid));
  await expect(visit("state")).rejects.toMatchObject({status: 0});
});

it("reads UTF-8 Markdown and text locally, retaining whitespace and accepting 12,000 characters", async () => {
  const text = "  第一行\r\n    缩进\n\n";
  await expect(readDocument(new File([text], "fixture.MD"))).resolves.toBe(text);
  await expect(readDocument(new File(["测".repeat(12000)], "fixture.txt"))).resolves.toHaveLength(12000);
  expect(request).not.toHaveBeenCalled();
});

it.each([
  ["note.md.pdf", "unsupported", "TXT"],
  ["big.md", "a".repeat(48001), "48 KB"],
  ["long.txt", "测".repeat(12001), "12,000"],
  ["blank.txt", " \t\r\n ", "可读"],
  ["binary.md", "abc\0def", "可读"],
  ["damaged.md", new Uint8Array([0xc3, 0x28]), "UTF-8"],
] as const)("rejects %s locally", async (name, data, reason) => {
  await expect(readDocument(new File([data], name))).rejects.toThrow(reason);
  expect(request).not.toHaveBeenCalled();
});

it("accepts a full 48 KB of astral characters when the file has exactly 12,000 Unicode code points", async () => {
  const text = "🌱".repeat(12000);
  const file = new File([text], "garden.txt");
  expect(file.size).toBe(48000);
  expect(await readDocument(file) === text).toBe(true);
  await expect(readDocument(new File(["字".repeat(12000) + "🌱"], "long.md"))).rejects.toThrow("12,000");
});

const viewer = "only-this-tab";
const version = {viewer, revision: 5, turns: [], expires_at: "2031-01-01T10:15:00Z"};
const lastHeaders = () => new Headers(request.mock.calls.at(-1)?.[1]?.headers);

it("requests compact snapshots only for authenticated text and state with a complete revision", async () => {
  const timeouts = vi.spyOn(AbortSignal, "timeout");
  try {
    for (const [action, identity, revision, compact, limit] of [
      ["state", undefined, 8, false, 36000], ["state", viewer, undefined, false, 9000],
      ["state", viewer, -1, false, 9000], ["state", viewer, 0.5, false, 9000],
      ["state", viewer, 1_000_000_000_000, false, 9000],
      ["state", viewer, Infinity, false, 9000], ["state", viewer, 0, true, 9000],
      ["text", undefined, 3, false, 36000], ["text", viewer, 3, true, 36000],
      ["ask", viewer, 3, false, 9000], ["join", undefined, 3, false, 9000],
      ["clear", viewer, 3, false, 9000], ["stop", viewer, 3, false, 9000],
    ] as const) {
      request.mockResolvedValueOnce(Response.json({...version, text: "规范化后的资料"}));
      const data = await visit(action, action === "text" ? {text: "原稿"} : {}, identity, revision);
      expect(data.text).toBe("规范化后的资料");
      expect(lastHeaders().get("X-AgentDemo-Compact")).toBe(compact ? "1" : null);
      const command = identity && ["ask", "text", "clear"].includes(action);
      expect(lastHeaders().get("X-AgentDemo-Revision")).toBe(command ? "3" : compact && action === "state" ? "0" : null);
      expect(timeouts).toHaveBeenLastCalledWith(limit);
    }
  } finally { timeouts.mockRestore(); }
});

it("uses exactly the submitted text after an explicit acceptance, including removal", async () => {
  for (const text of ["室内 🌱\r\n第二行", ""]) {
    const payload = {text};
    request.mockResolvedValueOnce(Response.json({...version, text_accepted: true}));
    const result = visit("text", payload, viewer);
    payload.text = "修改后的草稿";
    expect((await result).text).toBe(text);
    expect(lastHeaders().get("X-AgentDemo-Compact")).toBe("1");
  }
});

it("discards unsolicited, ambiguous or stale compact replies without treating them as complete snapshots", async () => {
  const accepted = {text_accepted: true};
  const unchanged = {text_unchanged: true};
  for (const [action, identity, rev, marker] of [
    ["join", undefined, undefined, unchanged], ["state", undefined, 1, unchanged],
    ["state", viewer, -1, unchanged], ["state", viewer, 6, unchanged],
    ["state", viewer, version.revision, unchanged],
    ["state", viewer, 1, accepted], ["state", viewer, 1, {}],
    ["ask", viewer, 1, unchanged], ["clear", viewer, 1, unchanged],
    ["text", undefined, undefined, accepted], ["text", viewer, undefined, unchanged],
    ["text", viewer, undefined, {...accepted, ...unchanged}],
    ["text", viewer, undefined, {text_accepted: "true"}],
    ["state", viewer, 1, {...unchanged, viewer: "other"}],
    ["text", viewer, undefined, {...accepted, viewer: "other"}],
  ] as const) {
    request.mockResolvedValueOnce(Response.json({...version, ...marker}));
    await expect(visit(action, {text: "不能覆盖"}, identity, rev)).rejects.toBeInstanceOf(VisitError);
  }
  request.mockResolvedValueOnce(new Response(null, {status: 204}));
  await expect(visit("state", {}, viewer, NaN)).rejects.toBeInstanceOf(VisitError);
});

it("identifies a stalled state body even when the stream only reports AbortError", async () => {
  const stalled = new AbortController();
  const timeout = vi.spyOn(AbortSignal, "timeout").mockReturnValueOnce(stalled.signal);
  try {
    const response = Response.json({...version, text: "另一窗口提交的长资料"});
    vi.spyOn(response, "json").mockImplementationOnce(async () => {
      stalled.abort(new DOMException("slow transfer", "TimeoutError"));
      throw new DOMException("stream aborted", "AbortError");
    });
    request.mockResolvedValueOnce(response);
    await expect(visit("state", {}, viewer, 4)).rejects.toMatchObject({name: "TimeoutError"});
  } finally { timeout.mockRestore(); }
});

it("binds source actions to a valid revision without turning a command into a 204 poll", async () => {
  for (const action of ["ask", "map", "text", "clear"] as const) {
    for (const [identity, revision, expected] of [
      [viewer, 0, "0"], [viewer, 5, "5"], [viewer, 0.5, null], [undefined, 2, null],
      [viewer, undefined, null], [viewer, -1, null], [viewer, 1e12, null],
    ] as const) {
      request.mockResolvedValueOnce(new Response(null, {status: 204}));
      await expect(visit(action, {text: "资料"}, identity, revision)).rejects.toBeInstanceOf(VisitError);
      expect(lastHeaders().get("X-AgentDemo-Revision")).toBe(expected);
      expect(lastHeaders().get("X-AgentDemo-Compact")).toBe(action === "text" && identity ? "1" : null);
    }
  }
});

function record(serial: number, state: Turn["state"] = "done"): Turn {
  return {serial, id: String(serial).padStart(32, "0"), state, question: "问题" + serial,
    answer: "内容" + serial, sources: ["引文" + serial]};
}
const historyView = (...turns: Turn[]): Snapshot => ({...version, turns, local: false, external: false, text: "原资料"});

it("offers only terminal serials from the same rendered viewer and a known source version", async () => {
  const history = historyView(record(1), record(2, "error"), record(3, "stopped"), record(4, "working"));
  const legacy = historyView({...record(5), serial: undefined});
  for (const [action, identity, revision, shown, expected] of [
    ["ask", viewer, 2, history, "1,2,3"], ["state", viewer, 5, history, "1,2,3"],
    ["text", viewer, 5, history, "1,2,3"], ["stop", viewer, 5, history, "1,2,3"],
    ["state", undefined, 5, history, null], ["state", viewer, 5, undefined, null],
    ["state", viewer, 5, historyView(), null], ["state", viewer, 5, legacy, null],
    ["state", "different", 5, history, null], ["ask", viewer, -1, history, null],
    ["state", viewer, undefined, history, null], ["join", viewer, 5, history, null],
    ["map", viewer, 5, history, null], ["clear", viewer, 5, history, null],
    ["leave", viewer, 5, history, null],
  ] as const) {
    request.mockResolvedValueOnce(action === "leave" ? new Response(null, {status: 204})
      : Response.json({...version, viewer: identity, text: "重传资料"}));
    await visit(action, {text: "重传资料"}, identity, revision, shown);
    expect(lastHeaders().get("X-AgentDemo-Known-Turns")).toBe(expected);
    if (expected) expect(lastHeaders().get("X-AgentDemo-Revision")).toBe(String(revision));
  }
});

it("fills only declared placeholders in server order, honoring a truncated window and live answers", async () => {
  const history = historyView(...Array.from({length: 12}, (_, i) => record(i + 1)));
  const working = record(13, "working");
  request.mockResolvedValueOnce(Response.json({...version, revision: 6, text_unchanged: true,
    turns: [{serial: 12}, {serial: 4}, working]}));
  const pending = visit("state", {}, viewer, 5, history);
  history.turns[3].answer = "本地已替换";
  history.turns[3].sources[0] = "本地已替换";
  history.turns = [];
  expect((await pending).turns).toEqual([record(12), record(4), working]);
  expect(lastHeaders().get("X-AgentDemo-Known-Turns")).toBe("1,2,3,4,5,6,7,8,9,10,11,12");
});

it("rejects invalid, unannounced, duplicate, stale and cross-viewer placeholders", async () => {
  const history = historyView(record(1), record(2, "working"));
  for (const fields of [
    {turns: [{serial: 2}]}, {turns: [{serial: 3}]}, {turns: [{serial: "1"}]},
    {turns: [{serial: 1, answer: "伪造"}]}, {turns: [{serial: 1}, {serial: 1}]},
    {turns: [record(1), {serial: 1}]}, {turns: [record(0)]}, {turns: [record(1e12)]},
    {turns: [record(1.5)]}, {turns: Array.from({length: 13}, (_, i) => record(i+1))},
    {turns: [{serial: 1}], viewer: undefined}, {turns: [{serial: 1}], viewer: "another"},
    {turns: [{serial: 1}], revision: 4},
  ]) {
    request.mockResolvedValueOnce(Response.json({...version, text: "资料", revision: 6, ...fields}));
    await expect(visit("state", {}, viewer, 2, history)).rejects.toBeInstanceOf(VisitError);
  }
  request.mockResolvedValueOnce(Response.json({...version, turns: [{serial: 1}], text: "资料"}));
  await expect(visit("state")).rejects.toBeInstanceOf(VisitError);
});
