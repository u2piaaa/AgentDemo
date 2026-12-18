import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { describe as explain, readDocument, sessionError, visit, VisitError } from "./client";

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
