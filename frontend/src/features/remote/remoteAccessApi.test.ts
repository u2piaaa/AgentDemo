import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ApiError, clearAuthToken, manageRemoteAccess, setAccessToken, setAuthToken } from "../../api";
import { publicOrigin, validPort, type RemoteCommand } from "./remoteAccessApi";

const off = {
  state: "off", connector: "ready", mode: null, url: null, port: null, expires_at: null,
  share_id: null, model_id: null, guests: 0, invite_expires_at: null, message: null,
};
const fetchMock = vi.fn();
beforeEach(() => {
  fetchMock.mockReset().mockImplementation(async () => Response.json(off));
  vi.stubGlobal("fetch", fetchMock);
  setAuthToken("local.fixture");
  setAccessToken("fixture-gate");
});
afterEach(() => {
  clearAuthToken();
  setAccessToken("");
  vi.unstubAllGlobals();
});

it("rejects browser-blocked HTTPS ports without applying browser limits to the upstream", () => {
  for (const port of [22, 6000, 6667, 10080]) {
    expect(publicOrigin("https://guest.example.test:" + port + "/")).toBeNull();
  }
  expect(validPort("10080")).toBe(true);
  expect(publicOrigin("https://guest.example.test:10081/")).toBe("https://guest.example.test:10081");
});

it("uses only same-origin authenticated local POSTs and keeps parameters out of URLs", async () => {
  const commands: RemoteCommand[] = [
    {action: "status"},
    {action: "status", refresh: true},
    {action: "install", confirmed: true},
    {action: "cancel-install", install_id: "ab".repeat(16)},
    {action: "start", confirmed: true, mode: "quick", minutes: 15, model_id: "local"},
    {action: "start", confirmed: true, mode: "quick", minutes: 15, model_id: "local", transport: "http2"},
    {action: "start", confirmed: true, mode: "localhost_run", minutes: 60, model_id: "local"},
    {action: "start", confirmed: true, mode: "tunnl_gg", minutes: 15, model_id: "local"},
    {action: "start", confirmed: true, mode: "custom", minutes: 60, model_id: "chosen",
      origin: "https://guest.example.org", port: 17837},
    {action: "invite", share_id: "current"},
    {action: "stop", share_id: "current"},
  ];
  for (const command of commands) {
    await manageRemoteAccess(command);
    const [path, init] = fetchMock.mock.calls.at(-1)!;
    const {action, ...body} = command;
    expect(path).toBe("/api/auth/local/remote/" + action);
    expect(init).toMatchObject({
      mode: "same-origin", method: "POST", cache: "no-store", redirect: "error",
      headers: {
        "Content-Type": "application/json", "x-agentdemo-local": "1",
        Authorization: "Bearer local.fixture", "x-agent-access-token": "fixture-gate",
      },
    });
    expect(JSON.parse(init.body)).toEqual(body);
  }
  setAuthToken("ordinary-user");
  expect(fetchMock.mock.calls.every(([, init]) => init.signal.aborted)).toBe(true);
  await expect(manageRemoteAccess({action: "status"})).rejects.toBeInstanceOf(ApiError);
  expect(fetchMock).toHaveBeenCalledTimes(commands.length);
});

it("accepts only a live download with a well-formed install id and follows the server's current job", async () => {
  const first = "ab".repeat(16);
  const next = {...off, connector: "missing", state: "installing", install_id: "de".repeat(16)};
  fetchMock.mockResolvedValueOnce(Response.json(next));
  await expect(manageRemoteAccess({action: "cancel-install", install_id: first})).resolves.toEqual(next);
  expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({install_id: first});
  for (const install_id of [undefined, null]) {
    fetchMock.mockResolvedValueOnce(Response.json({...off, install_id}));
    await expect(manageRemoteAccess({action: "status"})).resolves.toEqual({...off, install_id});
  }
  for (const install_id of [null, undefined, "", 123, "a".repeat(31), "a".repeat(33), "A".repeat(32), "x".repeat(32)]) {
    fetchMock.mockResolvedValueOnce(Response.json({...next, install_id}));
    await expect(manageRemoteAccess({action: "status"})).rejects.toThrow("无法识别");
  }
  fetchMock.mockResolvedValueOnce(Response.json({...off, install_id: first}));
  await expect(manageRemoteAccess({action: "status"})).rejects.toThrow("无法识别");
});

it("propagates cancellation and gives a useful error without interpreting an error as an off state", async () => {
  const cancel = new AbortController();
  await manageRemoteAccess({action: "status"}, cancel.signal);
  cancel.abort();
  expect(fetchMock.mock.calls[0][1].signal.aborted).toBe(true);
  fetchMock.mockResolvedValueOnce(Response.json({detail: "入口已变更，请刷新。"}, {status: 409}));
  await expect(manageRemoteAccess({action: "stop", share_id: "old"})).rejects.toThrow("入口已变更");
  fetchMock.mockResolvedValueOnce(Response.json({state: "unknown"}));
  await expect(manageRemoteAccess({action: "status"})).rejects.toThrow();
});

it("does not expose unexpected codes on status or copy a credential-bearing guest address", async () => {
  fetchMock.mockResolvedValueOnce(Response.json({...off, code: "untrusted"}));
  expect((await manageRemoteAccess({action: "status"})).code).toBeUndefined();
  for (const url of ["https://secret@guest.example.org", "http://guest.example.org",
    "https://guest.example.org/?code=secret", "https://guest.example.org/#secret"]) {
    fetchMock.mockResolvedValueOnce(Response.json({
      ...off, state: "active", share_id: "x", mode: "quick", model_id: "local", url,
      expires_at: "2031-01-01T10:00:00Z",
    }));
    await expect(manageRemoteAccess({action: "status"})).rejects.toThrow();
  }
});

it("decodes the short-lived invite during startup and a later status without a code", async () => {
  const starting = {
    ...off, state: "starting", mode: "quick", model_id: "local", share_id: "a".repeat(32),
    expires_at: "2031-01-01T10:15:00.938491+00:00", invite_expires_at: "2031-01-01T10:10:00.123456+00:00",
  };
  fetchMock.mockResolvedValueOnce(Response.json({...starting, code: "synthetic"}));
  await expect(manageRemoteAccess({
    action: "start", mode: "quick", minutes: 15, confirmed: true, model_id: "local",
  })).resolves.toMatchObject({state: "starting", code: "synthetic", url: null, port: null});
  const active = {...starting, state: "active", url: "https://guest.example.org", port: 31795};
  fetchMock.mockResolvedValueOnce(Response.json(active));
  await expect(manageRemoteAccess({action: "status"})).resolves.toEqual(active);
});

it("requires a bare HTTPS origin and a separate high port for custom forwarding", () => {
  expect(publicOrigin("  https://GUEST.example.org/ ")).toBe("https://guest.example.org");
  expect(publicOrigin("https://guest.example.org:8443")).toBe("https://guest.example.org:8443");
  expect(publicOrigin("https://guest.example.org:443")).toBe("https://guest.example.org");
  for (const value of ["https://guest.example.org/path", "http://guest.example.org",
    "https://user:secret@guest.example.org", "https://guest.example.org?key", "https://guest.example.org#",
    "https://guest.example.org/../", "https://localhost", "https://127.0.0.1", "https://[::1]", "",
    "https://bad-.example.org", "https://a.internal", "https://a.onion", "https://example.org:0",
    "https://example.org:65536", "https://..org", "https://a_b.org", "https://example.org:08443"]) {
    expect(publicOrigin(value)).toBeNull();
  }
  for (const port of ["1023", "65536", "5173", "5432", "8000", "1e4", "1732.5", ""]) expect(validPort(port)).toBe(false);
  for (const port of ["1024", "17837", "65535"]) expect(validPort(port)).toBe(true);
});

it("recognizes the requested quick tunnel transports, older responses and idle nulls", async () => {
  const live = {...off, state: "active", mode: "quick", model_id: "local", share_id: "fixture",
    url: "https://guest.example.org", port: 31337, expires_at: "2031-01-01T10:15:00Z"};
  for (const state of [live, {...off, transport: null}, {...live, transport: "auto"},
    {...live, transport: "http2"}, {...live, mode: "custom", transport: null}]) {
    fetchMock.mockResolvedValueOnce(Response.json(state));
    await expect(manageRemoteAccess({action: "status"})).resolves.toEqual(state);
  }
  for (const state of [{...live, transport: "tcp"}, {...live, transport: true},
    {...live, mode: "custom", transport: "http2"}]) {
    fetchMock.mockResolvedValueOnce(Response.json(state));
    await expect(manageRemoteAccess({action: "status"})).rejects.toThrow("无法识别");
  }
});

it.each(["localhost_run", "tunnl_gg"])("accepts %s status without exposing a code, and rejects incompatible transports or OpenSSH states", async mode => {
  const live = {...off, state: "active", mode, model_id: "local", share_id: "fixture",
    url: "https://generated.example.test", port: 31337, expires_at: "2031-01-01T10:15:00Z", transport: null};
  for (const openssh of [undefined, "ready", "missing", "unsupported", "unverified"]) {
    fetchMock.mockResolvedValueOnce(Response.json({...live, openssh, code: "synthetic"}));
    await expect(manageRemoteAccess({action: "status"})).resolves.toEqual({...live, openssh});
  }
  for (const state of [{...live, transport: "auto"}, {...live, transport: "http2"},
    {...off, openssh: "storage"}, {...off, openssh: true}]) {
    fetchMock.mockResolvedValueOnce(Response.json(state));
    await expect(manageRemoteAccess({action: "status"})).rejects.toThrow("无法识别");
  }
});

it("accepts optional provider issue codes and rejects malformed ones", async () => {
  for (const issue of [null, "quick_rate_limit", "ssh_timeout"]) {
    const response = {...off, state: "error", issue};
    fetchMock.mockResolvedValueOnce(Response.json(response));
    await expect(manageRemoteAccess({action: "status"})).resolves.toEqual(response);
  }
  fetchMock.mockResolvedValueOnce(Response.json({...off, issue: 429}));
  await expect(manageRemoteAccess({action: "status"})).rejects.toThrow("无法识别");
});
