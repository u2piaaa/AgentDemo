import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { checkSession, describe as explain, readDocument, sessionError, visit, VisitError,
  type SessionCheck, type Snapshot, type Turn } from "./client";

const request = vi.fn<typeof fetch>();
beforeEach(() => {vi.stubGlobal("fetch", request.mockReset());});
afterEach(() => {vi.restoreAllMocks(); vi.unstubAllGlobals();});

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

it("requires the visitor listener's 204 for logout even when the tunnel returns an HTML success page", async () => {
  request.mockResolvedValueOnce(new Response("<html>external portal</html>", {status: 200}));
  await expect(visit("leave")).rejects.toMatchObject({status: 0, message: "未能确认服务端退出。"});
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
      ["ask", viewer, 3, false, 9000], ["join", undefined, 3, false, 36000],
      ["join", viewer, 3, false, 9000], ["leave", viewer, 3, false, 9000],
      ["clear", viewer, 3, false, 9000], ["stop", viewer, 3, false, 9000],
    ] as const) {
      request.mockResolvedValueOnce(action === "leave" ? new Response(null, {status: 204}) :
        Response.json({...version, text: "规范化后的资料"}));
      const data = await visit(action, action === "text" ? {text: "原稿"} : {}, identity, revision);
      if (action === "leave") expect(data).toBeUndefined();
      else expect(data.text).toBe("规范化后的资料");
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

const session: SessionCheck = {check: true, viewer: "ab".repeat(16), revision: 4, text_revision: 1,
  expires_at: "2099-01-01T10:15:00.123456+00:00"};
const transfer = (signal = new AbortController().signal) => ({signal, progress: vi.fn()});
const json = {"content-type": "application/json; charset=utf-8"};

it("requests only a fresh lightweight session proof, before and after identifying the viewer", async () => {
  const timeout = vi.spyOn(AbortSignal, "timeout");
  for (const identity of [undefined, session.viewer]) {
    request.mockResolvedValueOnce(Response.json(session));
    await expect(checkSession(identity, new AbortController().signal)).resolves.toEqual(session);
    expect(timeout).toHaveBeenLastCalledWith(9000);
    expect(request).toHaveBeenLastCalledWith("/visit/state", {
      method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", body: "{}",
      signal: expect.any(AbortSignal), headers: {"Content-Type": "application/json", "X-AgentDemo-Visitor": "1",
        "X-AgentDemo-Check": "1", ...(identity && {"X-AgentDemo-Viewer": identity})},
    });
  }
});

it("fails closed on stripped headers, partial replies, invalid identities, versions and expiry times", async () => {
  const {signal} = new AbortController();
  for (const response of [
    Response.json({...version, viewer: session.viewer, text: "完整快照"}),
    new Response(null, {status: 204}), Response.json(session, {status: 206}),
    Response.json(session, {status: 202}), new Response("隧道提示页", {status: 401}),
    ...[{check: 1}, {check: undefined}, {text: "多余字段"}, {turns: []}, {viewer: "g".repeat(32)},
      {viewer: ""}, {viewer: undefined}, {revision: 1e12}, {revision: "4"}, {text_revision: 4.5},
      {text_revision: undefined}, {text_revision: -1}, {text_revision: 5}, {expires_at: "2099"},
      {expires_at: "2099-02-31T00:00:00Z"}, {expires_at: 99999}].map(fields => Response.json({...session, ...fields})),
  ]) {
    request.mockResolvedValueOnce(response);
    await expect(checkSession(undefined, signal)).rejects.toMatchObject({status: 0});
  }
  for (const status of [401, 410, 429, 503]) {
    request.mockResolvedValueOnce(Response.json({detail: "无法访问"}, {status}));
    await expect(checkSession(session.viewer, signal)).rejects.toMatchObject({status});
  }
  request.mockResolvedValueOnce(Response.json(session))
    .mockResolvedValueOnce(Response.json({...session, expires_at: "2001-01-01T12:00:00Z"}));
  await expect(checkSession("bc".repeat(16), signal)).rejects.toMatchObject({status: 401});
  await expect(checkSession(undefined, signal)).rejects.toMatchObject({status: 410});
});

it("counts actual downloaded bytes across split Unicode code points without affecting normal actions", async () => {
  const timeout = vi.spyOn(AbortSignal, "timeout");
  const data = {...version, text: "🌱访客空间" + "林".repeat(11995), turns: [record(4)]};
  const bytes = new TextEncoder().encode(JSON.stringify(data));
  const split = bytes.indexOf(0xf0) + 1;
  const stream = new ReadableStream({start(stream) {
    stream.enqueue(bytes.slice(0, split));
    stream.enqueue(bytes.slice(split));
    stream.close();
  }});
  const options = transfer();
  request.mockResolvedValueOnce(new Response(stream, {headers: {...json, "content-length": String(bytes.length)}}))
    .mockResolvedValueOnce(new Response(null, {status: 204})).mockResolvedValueOnce(Response.json(version));
  await expect(visit("state", {}, undefined, undefined, null, options)).resolves.toEqual(data);
  expect(timeout).toHaveBeenLastCalledWith(180000);
  expect(options.progress.mock.calls).toEqual([[split, bytes.length], [bytes.length, bytes.length]]);
  await expect(visit("state", {}, viewer, 5, historyView(record(1)), options)).resolves.toBeUndefined();
  expect(lastHeaders().get("X-AgentDemo-Known-Turns")).toBe("1");
  expect(lastHeaders().get("X-AgentDemo-Revision")).toBe("5");
  expect(timeout).toHaveBeenLastCalledWith(180000);
  await visit("ask", {}, viewer, undefined, null, options);
  expect(timeout).toHaveBeenLastCalledWith(9000);
  expect(options.progress).toHaveBeenCalledTimes(2);
});

it("omits a misleading total for compressed, chunked and unknown-length responses", async () => {
  const bytes = new TextEncoder().encode(JSON.stringify(version));
  for (const extra of [[], [["content-length", "12"], ["content-encoding", "gzip"]],
    [["content-length", "12"], ["transfer-encoding", "chunked"]], [["content-length", "42.1"]]]) {
    const options = transfer();
    request.mockResolvedValueOnce(new Response(bytes, {headers: {...json, ...Object.fromEntries(extra)}}));
    await expect(visit("state", {}, undefined, undefined, null, options)).resolves.toEqual(version);
    expect(options.progress.mock.calls[0][0]).toBe(bytes.length);
    expect(options.progress.mock.calls[0][1]).toBeUndefined();
  }
});

it("bounds the advertised and decoded size, including an unexpected full workspace during a check", async () => {
  for (const response of [
    Response.json(version, {headers: {"content-length": "9000000"}}),
    Response.json({...version, text: "a".repeat(2 * 1024 * 1024)}, {headers: {"content-encoding": "gzip"}}),
  ]) {
    const options = transfer();
    request.mockResolvedValueOnce(response);
    const attempt = visit("state", {}, undefined, undefined, null, options);
    await expect(attempt.then(() => true, error => error)).resolves.toMatchObject({status: 0});
    expect(options.progress).not.toHaveBeenCalled();
  }
  request.mockResolvedValueOnce(new Response(JSON.stringify(session) + " ".repeat(8192), {headers: json}));
  await expect(checkSession(undefined, new AbortController().signal)).rejects.toMatchObject({status: 0});
});

it("stops a stalled body or a pending check immediately when cancelled", async () => {
  const controller = new AbortController();
  const cancelled = vi.fn();
  const stream = new ReadableStream({start(c) {c.enqueue(new Uint8Array([123]));}, cancel: cancelled});
  request.mockResolvedValueOnce(new Response(stream, {headers: json}));
  const options = transfer(controller.signal);
  const read = visit("state", {}, undefined, undefined, null, options);
  await vi.waitFor(() => expect(options.progress).toHaveBeenCalledTimes(1));
  controller.abort();
  await expect(read).rejects.toMatchObject({name: "AbortError"});
  expect(cancelled).toHaveBeenCalledTimes(1);
  const auth = new AbortController();
  request.mockReturnValueOnce(new Promise(() => {}));
  const pending = checkSession(undefined, auth.signal);
  auth.abort();
  await expect(pending).rejects.toMatchObject({name: "AbortError"});
  await expect(checkSession(undefined, auth.signal)).rejects.toMatchObject({name: "AbortError"});
  expect(request).toHaveBeenCalledTimes(2);
});

it("rejects a late success after sleep even when the browser paused its active-time timeout", async () => {
  let now = Date.now();
  vi.spyOn(Date, "now").mockImplementation(() => now);
  request.mockImplementationOnce(async () => {now += 9000; return Response.json(session);});
  await expect(checkSession(undefined, new AbortController().signal)).rejects.toMatchObject({name: "TimeoutError"});
  request.mockImplementationOnce(async () => {now += 36000; return Response.json(version);});
  await expect(visit("join", {code: "demo"})).rejects.toMatchObject({name: "TimeoutError"});
  request.mockImplementationOnce(async () => {now += 36000; return Response.json(session);});
  await expect(visit("text", {text: "example"}, viewer)).rejects.toMatchObject({name: "TimeoutError"});
  request.mockImplementationOnce(async () => {now += 180000; return new Response(null, {status: 204});});
  await expect(visit("state", {}, viewer, 3, null, transfer())).rejects.toMatchObject({name: "TimeoutError"});
});

it.each([35999, 36000])("checks the initial join deadline after the entire reply at %i ms", async elapsed => {
  const started = Date.now();
  const time = vi.spyOn(Date, "now").mockReturnValue(started);
  const reply = Response.json(version);
  vi.spyOn(reply, "json").mockImplementation(async () => {
    time.mockReturnValue(started + elapsed);
    return version;
  });
  request.mockResolvedValueOnce(reply);
  const pending = visit("join", {code: "one-time"});
  if (elapsed < 36000) await expect(pending).resolves.toEqual(version);
  else await expect(pending).rejects.toMatchObject({name: "TimeoutError"});
  expect(request).toHaveBeenCalledTimes(1);
});

it.each([8999, 9000])("checks the session deadline when reading the body at %i ms", async elapsed => {
  const started = Date.now();
  const time = vi.spyOn(Date, "now").mockReturnValue(started);
  const bytes = new TextEncoder().encode(JSON.stringify(session));
  const stalled = new ReadableStream({pull(controller) {
    time.mockReturnValue(started + elapsed);
    controller.enqueue(bytes);
    controller.close();
  }}, {highWaterMark: 0});
  request.mockResolvedValueOnce(new Response(stalled, {headers: json}));
  const pending = checkSession(session.viewer, new AbortController().signal);
  if (elapsed < 9000) await expect(pending).resolves.toEqual(session);
  else await expect(pending).rejects.toMatchObject({name: "TimeoutError"});
});

const uploadView = (): Snapshot => ({
  ...historyView(record(1)), viewer: session.viewer, upload_encoding: "gzip", expires_at: session.expires_at,
});
const largeText = "海棠🌱项目正文与引文。\r\n".repeat(650);
const lastBody = () => request.mock.calls.at(-1)?.[1]?.body;

it("compresses just the frozen UTF-8 text JSON and preserves the original acknowledgement and revision headers", async () => {
  const shown = uploadView();
  const sent = {text: largeText};
  request.mockResolvedValueOnce(Response.json({...version, viewer: session.viewer, revision: 6,
    text_accepted: true, turns: [{serial: 1}]}));
  const result = visit("text", sent, session.viewer, 5, shown);
  sent.text = "编辑中的下一份资料";
  shown.upload_encoding = undefined;
  const saved = await result;
  expect(saved.text === largeText).toBe(true);
  expect(saved.upload_encoding).toBe("gzip");
  expect(saved.turns).toEqual([record(1)]);
  expect(request).toHaveBeenCalledTimes(1);
  expect(request.mock.calls[0][0]).toBe("/visit/text");
  const headers = lastHeaders();
  expect(headers.get("Content-Type")).toBe("application/json");
  expect(headers.get("Content-Encoding")).toBe("gzip");
  expect(headers.get("X-AgentDemo-Viewer")).toBe(session.viewer);
  expect(headers.get("X-AgentDemo-Revision")).toBe("5");
  expect(headers.get("X-AgentDemo-Known-Turns")).toBe("1");
  expect(headers.get("X-AgentDemo-Compact")).toBe("1");
  const packed = new Response(lastBody());
  const json = JSON.stringify({text: largeText});
  expect((await packed.clone().blob()).size).toBeLessThan(new Blob([json]).size * .9);
  const decoded = await new Response(packed.body!.pipeThrough(new DecompressionStream("gzip"))).text();
  expect(decoded === json).toBe(true);
});

it("retains negotiated compression across later snapshots only within the same viewer and without version rollback", async () => {
  const current = uploadView();
  request.mockResolvedValueOnce(Response.json(current));
  let displayed = await visit("join", {code: "one-time"});
  for (const action of ["ask", "stop", "clear", "state"] as const) {
    const payload: Record<string, string> = action === "ask" ? {question: "文".repeat(1800)} : {};
    request.mockResolvedValueOnce(Response.json({...current, upload_encoding: undefined, revision: displayed.revision + 1}));
    displayed = await visit(action, payload, session.viewer, displayed.revision, displayed);
    expect(lastHeaders().has("Content-Encoding")).toBe(false);
    expect(displayed.upload_encoding).toBe("gzip");
  }
  for (const [action, identity, incoming] of [
    ["state", session.viewer, {...version, viewer: session.viewer}],
    ["join", undefined, {...version, revision: 11, viewer: "de".repeat(16)}],
    ["state", undefined, {...version, revision: 11, viewer: session.viewer}],
    ["state", session.viewer, {...version, revision: 11, viewer: session.viewer, upload_encoding: null}],
  ] as const) {
    request.mockResolvedValueOnce(Response.json({...incoming, text: "回退或变更"}));
    const next = await visit(action, {}, identity, undefined, displayed);
    expect(next.upload_encoding).not.toBe("gzip");
  }
});

it("uses the size of the entire serialized UTF-8 JSON, with inclusive 4 KiB and 64 KiB bounds", async () => {
  const fixed = JSON.stringify({text: ""}).length;
  const upper = "\u0001".repeat(10920) + "abcde";
  for (const [text, expected] of [
    ["x".repeat(4095 - fixed), false], ["x".repeat(4096 - fixed), true],
    ["园".repeat(1500), true], [upper, true], [upper + "!", false],
  ] as const) {
    request.mockResolvedValueOnce(Response.json(uploadView()));
    await visit("text", {text}, session.viewer, 5, uploadView());
    expect(lastHeaders().has("Content-Encoding")).toBe(expected);
  }
});

it("sends plain JSON for legacy, unconfirmed and different viewers and for requests carrying any other fields", async () => {
  const shown = uploadView();
  for (const [identity, current, payload] of [
    [undefined, shown, {text: largeText}], [session.viewer, undefined, {text: largeText}],
    [session.viewer, {...shown, upload_encoding: undefined}, {text: largeText}],
    [session.viewer, {...shown, expires_at: "2001-01-01T00:00:00Z"}, {text: largeText}],
    [session.viewer, {...shown, viewer: "de".repeat(16)}, {text: largeText}],
    ["legacy", {...shown, viewer: "legacy"}, {text: largeText}],
    [session.viewer, shown, {text: largeText, code: "other"}],
  ] as const) {
    request.mockResolvedValueOnce(Response.json({...shown, viewer: identity}));
    await visit("text", payload, identity, 5, current);
    expect(lastHeaders().has("Content-Encoding")).toBe(false);
    expect(lastBody() === JSON.stringify(payload)).toBe(true);
  }
});

it("falls back before the only request on unsupported, failed or ineffective compression", async () => {
  for (const implementation of [
    undefined, class { constructor() {throw new Error("unavailable");} },
    class extends TransformStream<Uint8Array, Uint8Array> {},
  ]) {
    vi.stubGlobal("CompressionStream", implementation);
    request.mockResolvedValueOnce(Response.json(uploadView()));
    await visit("text", {text: largeText}, session.viewer, 5, uploadView());
    expect(lastHeaders().has("Content-Encoding")).toBe(false);
    expect(lastBody() === JSON.stringify({text: largeText})).toBe(true);
  }
  expect(request).toHaveBeenCalledTimes(3);
});

it("never retries a dispatched compressed upload, including revocation, source conflicts and a non-JSON relay", async () => {
  for (const status of [401, 410, 409, 415, 502]) {
    request.mockResolvedValueOnce(status === 502 ? new Response("relay", {status})
      : Response.json({detail: "本次更新已拒绝", code: "text_changed"}, {status}));
    const result = visit("text", {text: largeText}, session.viewer, 5, uploadView());
    await expect(result).rejects.toMatchObject({status: status === 502 ? 0 : status,
      code: status === 409 ? "text_changed" : undefined});
    expect(lastHeaders().get("Content-Encoding")).toBe("gzip");
  }
  request.mockRejectedValueOnce(new TypeError("lost response"));
  await expect(visit("text", {text: largeText}, session.viewer, 5, uploadView())).rejects.toThrow("lost response");
  expect(request).toHaveBeenCalledTimes(6);
});

it("does not start a late fetch if the original 36-second deadline elapses while preparing the upload", async () => {
  const now = Date.now();
  const time = vi.spyOn(Date, "now").mockReturnValue(now);
  vi.stubGlobal("CompressionStream", class {
    constructor() {time.mockReturnValue(now + 36000); throw new Error("compression interrupted");}
  });
  request.mockResolvedValueOnce(Response.json(uploadView()));
  await expect(visit("text", {text: largeText}, session.viewer, 5, uploadView()))
    .rejects.toMatchObject({name: "TimeoutError"});
  expect(request).not.toHaveBeenCalled();
});

function upload(signal: AbortSignal, text = largeText) {
  return visit("text", {text}, session.viewer, 5, uploadView(), undefined, signal);
}

it("distinguishes a bodyless text 408 from a relay page or a normal JSON error", async () => {
  const {signal} = new AbortController();
  for (const response of [new Response(null, {status: 408}), new Response("", {status: 408}),
    new Response("", {status: 408, headers: json})]) {
    request.mockResolvedValueOnce(response);
    await expect(upload(signal, "短资料")).rejects.toMatchObject({
      status: 408, message: "上传超时，请核对保存状态，必要时缩短资料再试。",
    });
  }
  request.mockResolvedValueOnce(new Response(null, {status: 408}))
    .mockResolvedValueOnce(Response.json({detail: "指定的提示"}, {status: 408}))
    .mockResolvedValueOnce(new Response("<html>gateway timeout</html>", {status: 408}))
    .mockResolvedValueOnce(new Response(null, {status: 408}));
  await expect(visit("text", {text: "旧版"}, session.viewer)).rejects.toMatchObject({status: 408});
  await expect(upload(signal)).rejects.toMatchObject({status: 408, message: "指定的提示"});
  await expect(upload(signal)).rejects.toMatchObject({status: 0, message: expect.stringContaining("中断")});
  await expect(visit("ask", {}, session.viewer)).rejects.toMatchObject({status: 0});
  expect(request).toHaveBeenCalledTimes(7);
});

it("never dispatches the upload after cancellation before or during compression", async () => {
  const before = new AbortController();
  before.abort();
  await expect(upload(before.signal, "简短文本")).rejects.toMatchObject({name: "AbortError"});
  const preparing = new AbortController();
  const reason = new VisitError(401, "访客身份已撤销。");
  vi.stubGlobal("CompressionStream", class {
    constructor() { preparing.abort(reason); throw new Error("stopped"); }
  });
  await expect(upload(preparing.signal)).rejects.toBe(reason);
  expect(request).not.toHaveBeenCalled();
});

it("abandons a pending compressor immediately and ignores its eventual output after cancellation", async () => {
  const controller = new AbortController();
  let finish!: (blob: Blob) => void;
  const pending = new Promise<Blob>(resolve => {finish = resolve;});
  const prepare = vi.spyOn(Response.prototype, "blob").mockReturnValueOnce(pending);
  const result = upload(controller.signal);
  expect(prepare).toHaveBeenCalledTimes(1);
  controller.abort();
  await expect(result).rejects.toMatchObject({name: "AbortError"});
  finish(new Blob(["late"]));
  await new Promise(resolve => setTimeout(resolve, 0));
  expect(request).not.toHaveBeenCalled();
});

it("aborts pending upload transport and stalled acknowledgements without replaying any text", async () => {
  const sending = new AbortController();
  request.mockReturnValueOnce(new Promise(() => {}));
  const first = upload(sending.signal);
  await vi.waitFor(() => expect(request).toHaveBeenCalledTimes(1));
  expect(lastHeaders().get("Content-Encoding")).toBe("gzip");
  sending.abort();
  await expect(first).rejects.toMatchObject({name: "AbortError"});
  expect(request.mock.calls[0][1]?.signal?.aborted).toBe(true);
  const receiving = new AbortController();
  const cancelled = vi.fn();
  const body = new ReadableStream({start(c) {c.enqueue(new Uint8Array([123]));}, cancel: cancelled});
  request.mockResolvedValueOnce(new Response(body, {headers: json}));
  const second = upload(receiving.signal, "短资料");
  await vi.waitFor(() => expect(body.locked).toBe(true));
  const reason = new VisitError(410, "已关闭分享。");
  receiving.abort(reason);
  await expect(second).rejects.toBe(reason);
  expect(cancelled).toHaveBeenCalledTimes(1);
  expect(request).toHaveBeenCalledTimes(2);
});

it("uses the snapshot limit even for short plain uploads and ignores upload cancellation on other actions", async () => {
  const control = new AbortController();
  request.mockResolvedValueOnce(Response.json({...uploadView(), text: "规范结果", turns: Array.from(
    {length: 12}, (_, i) => ({...record(i + 1), answer: "引文".repeat(8000)}))}))
    .mockResolvedValueOnce(Response.json(uploadView(), {headers: {"content-length": "2097153"}}))
    .mockResolvedValueOnce(Response.json(uploadView()));
  const accepted = await upload(control.signal, "短资料");
  expect(accepted.turns).toHaveLength(12);
  expect(accepted.text).toEqual("规范结果");
  await expect(upload(control.signal, "下一份资料")).rejects.toMatchObject({status: 0});
  control.abort();
  await expect(visit("state", {}, session.viewer, 4, uploadView(), undefined, control.signal)).resolves.toEqual(uploadView());
});

const lockBusy = "另一页正在进入或退出，请稍后再试。";
function lockPage(browser: object) {
  vi.stubGlobal("location", {protocol: "https:"});
  vi.stubGlobal("isSecureContext", true);
  vi.stubGlobal("navigator", browser);
}

function lockManager() {
  const held = new Set<string>();
  const acquire = vi.fn(async (name: string, options: LockOptions, callback: (lock: object | null) => unknown) => {
    if (!options.ifAvailable) throw new Error("The visitor must not queue a code");
    if (held.has(name)) return callback(null);
    held.add(name);
    try {return await callback({name});} finally {held.delete(name);}
  });
  lockPage({locks: {request: acquire}});
  return acquire;
}

it("rejects competing cookie mutations instead of queuing a code while leave headers are delayed", async () => {
  const acquire = lockManager();
  let finish!: (response: Response) => void;
  request.mockReturnValueOnce(new Promise(resolve => {finish = resolve;}))
    .mockResolvedValueOnce(Response.json(session))
    .mockResolvedValueOnce(Response.json(uploadView()))
    .mockResolvedValueOnce(Response.json(uploadView()));
  const leaving = visit("leave", {}, session.viewer);
  try {
    await expect(visit("join", {code: "discard-this-code"})).rejects.toMatchObject({message: lockBusy});
    await expect(visit("leave", {}, session.viewer)).rejects.toMatchObject({message: lockBusy});
    expect(request).toHaveBeenCalledTimes(1);
    await expect(checkSession(session.viewer, new AbortController().signal)).resolves.toEqual(session);
    await expect(visit("state")).resolves.toEqual(uploadView());
    expect(acquire).toHaveBeenCalledTimes(3);
  } finally {
    finish(new Response(null, {status: 204}));
    await leaving;
  }
  expect(request.mock.calls.map(([path]) => path)).toEqual(["/visit/leave", "/visit/state", "/visit/state"]);
  await visit("join", {code: "explicit-new-code"});
  expect(request).toHaveBeenCalledTimes(4);
  expect(lastBody()).toBe(JSON.stringify({code: "explicit-new-code"}));
  for (const [name, options] of acquire.mock.calls) {
    expect(name).toBe("agentdemo-visitor-session");
    expect(options).toMatchObject({ifAvailable: true, mode: "exclusive"});
  }
});

it("holds the same lock while reading join JSON, then allows an explicit leave", async () => {
  const acquire = lockManager();
  let release!: (data: Snapshot) => void;
  const response = Response.json(uploadView());
  const reading = vi.spyOn(response, "json").mockReturnValueOnce(new Promise(resolve => {release = resolve;}));
  request.mockResolvedValueOnce(response).mockResolvedValueOnce(new Response(null, {status: 204}));
  const joining = visit("join", {code: "one-time-code"});
  try {
    await vi.waitFor(() => expect(reading).toHaveBeenCalledTimes(1));
    await expect(visit("leave", {}, session.viewer)).rejects.toMatchObject({message: lockBusy});
    expect(request).toHaveBeenCalledTimes(1);
  } finally {
    release(uploadView());
    await joining;
  }
  await expect(visit("leave", {}, session.viewer)).resolves.toBeUndefined();
  expect(request).toHaveBeenCalledTimes(2);
  expect(acquire).toHaveBeenCalledTimes(3);
});

it("does not replay a dispatched join or leave when its callback rejects or the session is revoked", async () => {
  const acquire = lockManager();
  const lost = new DOMException("request denied", "SecurityError");
  request.mockRejectedValueOnce(lost).mockRejectedValueOnce(new TypeError("lost leave"))
    .mockResolvedValueOnce(Response.json({detail: "访客已变化"}, {status: 401}))
    .mockResolvedValueOnce(Response.json({detail: "访问已结束"}, {status: 410}));
  await expect(visit("join", {code: "one-use"})).rejects.toBe(lost);
  await expect(visit("leave", {}, session.viewer)).rejects.toThrow("lost leave");
  await expect(visit("join", {code: "new-code"})).rejects.toMatchObject({status: 401});
  await expect(visit("leave", {}, session.viewer)).rejects.toMatchObject({status: 410});
  expect(acquire).toHaveBeenCalledTimes(4);
  expect(request.mock.calls.map(([url]) => url)).toEqual(["/visit/join", "/visit/leave", "/visit/join", "/visit/leave"]);
});

it("preserves one server-verified request per action when Web Locks is absent or blocked before acquisition", async () => {
  for (const browser of [
    {},
    {get locks() {throw new DOMException("storage disabled", "SecurityError");}},
    {locks: {request: async () => {throw new DOMException("policy", "NotAllowedError");}}},
  ]) {
    lockPage(browser);
    request.mockResolvedValueOnce(Response.json(uploadView())).mockResolvedValueOnce(new Response(null, {status: 204}));
    await expect(visit("join", {code: "one-code"})).resolves.toEqual(uploadView());
    await expect(visit("leave", {}, session.viewer)).resolves.toBeUndefined();
    expect(lastHeaders().get("X-AgentDemo-Viewer")).toBe(session.viewer);
  }
  expect(request).toHaveBeenCalledTimes(6);
});
