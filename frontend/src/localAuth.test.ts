// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import {
  checkLocalSession, clearAccessToken, clearAuthToken, lockLocalWorkspace, openLocalWorkspace, openModelSettings,
  setAccessToken, setAuthToken, updateLocalWorkspace,
} from "./api";

afterEach(() => {
  clearAuthToken();
  clearAccessToken();
  vi.unstubAllGlobals();
});

it("requests same-origin access without forwarding an old browser login or keeping local tokens", async () => {
  const request = vi.fn().mockResolvedValueOnce(Response.json({ locked: true }))
    .mockResolvedValueOnce(new Response(null, { status: 204 }));
  vi.stubGlobal("fetch", request);
  setAuthToken("old-password-login");
  setAccessToken("project-gate");
  expect(await openLocalWorkspace()).toEqual({ locked: true });
  expect(request.mock.calls[0][0]).toBe("/api/auth/local/open");
  const init = request.mock.calls[0][1];
  expect(init.mode).toBe("same-origin");
  expect(init.body).toBe("{}");
  expect(init.headers).toMatchObject({
    "Content-Type": "application/json", "x-agentdemo-local": "1", "x-agent-access-token": "project-gate",
  });
  expect(init.headers.Authorization).toBeUndefined();
  setAuthToken("local.synthetic");
  expect(localStorage.getItem("agent_auth_token")).toBeNull();
  await lockLocalWorkspace();
  expect(request.mock.calls[1][1].headers.Authorization).toBe("Bearer local.synthetic");
  expect(request.mock.calls[1][1].body).toBe("{}");
});

it("preserves the current workspace after a rejected association", async () => {
  const request = vi.fn().mockResolvedValueOnce(Response.json({ detail: "关联失败" }, { status: 403 }))
    .mockResolvedValueOnce(Response.json({ linked: false }));
  vi.stubGlobal("fetch", request);
  setAuthToken("local.original");
  await expect(updateLocalWorkspace({ action: "link", username: "test", password: "wrong" }))
    .rejects.toThrow("关联失败");
  await updateLocalWorkspace({ action: "unlink" });
  expect(request.mock.calls[1][1].headers.Authorization).toBe("Bearer local.original");
  expect(request.mock.calls[1][1].body).toBe("{}");
});

it.each([["1", "agent-local-reopen"], ["0", "agent-local-expired"]])(
  "distinguishes cross-window invalidation from an ordinary expiry (%s)", async (flag, name) => {
    setAuthToken("local.synthetic");
    const handler = vi.fn();
    window.addEventListener(name, handler, { once: true });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({}, {
      status: 401, headers: { "X-AgentDemo-Reopen": flag },
    })));
    await expect(checkLocalSession(new AbortController().signal)).rejects.toMatchObject({ status: 401 });
    expect(handler).toHaveBeenCalledOnce();
  },
);


it("opens the native settings dialog with an empty same-origin request", async () => {
  const post = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
  vi.stubGlobal("fetch", post);
  setAuthToken("local.test");
  await openModelSettings();
  expect(post).toHaveBeenCalledWith("/api/auth/local/model-settings", expect.objectContaining({
    method: "POST", mode: "same-origin", body: "{}",
    headers: expect.objectContaining({ Authorization: "Bearer local.test", "x-agentdemo-local": "1" }),
  }));
});

it("reads only the allowed remote states from successful local session checks", async () => {
  const request = vi.fn();
  vi.stubGlobal("fetch", request);
  setAuthToken("local.synthetic");
  for (const value of ["off", "starting", "active", "https://ignored.example.org", null]) {
    request.mockResolvedValueOnce(new Response(null, {status: 204,
      headers: value ? {"X-AgentDemo-Remote": value} : {}}));
    const state = await checkLocalSession(new AbortController().signal);
    expect(state).toEqual(value && !value.includes("://") ? value : undefined);
  }
  request.mockResolvedValueOnce(new Response(null, {status: 503, headers: {"X-AgentDemo-Remote": "off"}}));
  await expect(checkLocalSession(new AbortController().signal)).resolves.toBeUndefined();
  expect(request).toHaveBeenCalledTimes(6);
  expect(request).toHaveBeenLastCalledWith("/api/auth/local/current", expect.objectContaining({
    mode: "same-origin", cache: "no-store", headers: {Authorization: "Bearer local.synthetic"},
  }));
});
