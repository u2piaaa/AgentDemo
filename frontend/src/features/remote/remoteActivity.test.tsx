// @vitest-environment jsdom
import { act, cleanup, fireEvent, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { clearAuthToken, type LocalReady } from "../../api";
import { useLocalAccount } from "../workspace/useLocalAccount";
import type { RemoteActivity } from "./remoteAccessApi";

const request = vi.fn<typeof fetch>();
const current = (state: RemoteActivity) => new Response(null, {status: 204, headers: {"X-AgentDemo-Remote": state}});
const ready = (username: string): LocalReady => ({
  locked: false, linked: true, protected: true, lost_link: false, user: {id: username, username},
  token: "local." + username, expires_at: "2031-01-01T10:00:00Z",
});
const tick = () => act(() => vi.advanceTimersByTimeAsync(2500));

async function open() {
  const {result} = renderHook(() => useLocalAccount(vi.fn(), vi.fn(), vi.fn(), vi.fn()));
  await act(async () => {result.current.restore(ready("original"));});
  return result;
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("fetch", request.mockReset());
});
afterEach(() => {
  cleanup();
  clearAuthToken();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("reuses the session check and keeps the last reported activity when a check is inconclusive", async () => {
  request.mockResolvedValueOnce(current("off")).mockResolvedValueOnce(current("starting"))
    .mockRejectedValueOnce(new TypeError("temporarily offline"))
    .mockResolvedValueOnce(current("active")).mockResolvedValueOnce(current("off"));
  const result = await open();
  const activity = () => result.current.identity?.remote.activity;
  expect(activity()).toBe("off");
  await tick();
  expect(activity()).toBe("starting");
  await tick();
  expect(activity()).toBe("starting");
  await act(async () => {fireEvent.focus(window);});
  expect(activity()).toBe("active");
  await tick();
  expect(activity()).toBe("off");
  expect(request).toHaveBeenCalledTimes(5);
  expect(request.mock.calls.every(([url]) => url === "/api/auth/local/current")).toBe(true);
});

it("discards older checks after a direct stop and does not start a second check on focus", async () => {
  let finish!: (response: Response) => void;
  request.mockResolvedValueOnce(current("active")).mockReturnValueOnce(new Promise(resolve => {finish = resolve;}));
  const result = await open();
  await tick();
  fireEvent.focus(window);
  expect(request).toHaveBeenCalledTimes(2);
  act(() => {result.current.identity?.remote.report("off");});
  await act(async () => {finish(current("active"));});
  expect(result.current.identity?.remote.activity).toBe("off");
});

it("forgets navigation and sharing status on account change even if the previous window check arrives late", async () => {
  let finish!: (response: Response) => void;
  request.mockResolvedValueOnce(current("active")).mockReturnValueOnce(new Promise(resolve => {finish = resolve;}))
    .mockResolvedValueOnce(Response.json(ready("new-user"))).mockResolvedValueOnce(current("off"));
  const result = await open();
  expect(result.current.identity?.remote.activity).toBe("active");
  act(() => {result.current.identity?.remote.setFocus(true);});
  await tick();
  await act(async () => {
    await result.current.identity?.change({action: "link", username: "new-user", password: "synthetic"});
  });
  expect(request.mock.calls[1][1]?.signal?.aborted).toBe(true);
  await act(async () => {finish(current("active"));});
  expect(result.current.identity?.username).toBe("new-user");
  expect(result.current.identity?.remote).toMatchObject({activity: "off", focus: false});
  expect(request.mock.calls.map(([path]) => path)).toEqual([
    "/api/auth/local/current", "/api/auth/local/current", "/api/auth/local/link", "/api/auth/local/current",
  ]);
});
