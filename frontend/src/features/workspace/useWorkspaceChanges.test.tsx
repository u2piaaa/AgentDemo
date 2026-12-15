// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { workspaceApi } from "../../api";
import { consumeChatLink } from "./LocalAccess";
import { useWorkspaceChanges } from "./useWorkspaceChanges";

vi.mock("../../api", () => ({ workspaceApi: vi.fn() }));

beforeEach(() => {
  vi.useFakeTimers();
  vi.resetAllMocks();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  history.replaceState(null, "", "/");
});

it("consumes only a plain conversation id and keeps credentials out of the destination", () => {
  const id = "01234567-89ab-cdef-0123-456789abcdef";
  history.replaceState(null, "", "/#chat/" + id + "?token=invalid");
  expect(consumeChatLink()).toBeUndefined();
  history.replaceState(null, "", "/#chat/" + id);
  expect(consumeChatLink()).toBe(id);
  expect(location.hash).toBe("#chat");
  expect(consumeChatLink()).toBeUndefined();
});

it("retries a peer change after editing and keeps the cursor on an interrupted refresh", async () => {
  vi.mocked(workspaceApi).mockResolvedValueOnce({ cursor: "first" }).mockResolvedValue({
    cursor: "second", chats: true, library: false,
  });
  const apply = vi.fn().mockResolvedValueOnce(false).mockResolvedValue(true);
  const { rerender } = renderHook((editing: boolean) => useWorkspaceChanges("owner", editing, apply),
    { initialProps: false });
  await act(() => vi.advanceTimersByTimeAsync(1));
  rerender(true);
  await act(() => vi.advanceTimersByTimeAsync(6500));
  expect(apply).not.toHaveBeenCalled();
  rerender(false);
  await act(() => vi.advanceTimersByTimeAsync(14000));
  expect(apply).toHaveBeenCalledTimes(3);
  expect(vi.mocked(workspaceApi).mock.calls.map((args) => args[0])).toEqual([
    "changes", "changes?after=first", "changes?after=first", "changes?after=second",
  ]);
});

it("discards the previous account's response and cancels its timer", async () => {
  let resolve!: (value: unknown) => void;
  vi.mocked(workspaceApi).mockImplementationOnce(() => new Promise((r) => { resolve = r; }));
  const apply = vi.fn();
  const { rerender } = renderHook((owner: string | undefined) => useWorkspaceChanges(owner, false, apply),
    { initialProps: "owner" as string | undefined });
  rerender(undefined);
  resolve({ cursor: "external", chats: true, library: false });
  await act(() => vi.advanceTimersByTimeAsync(30000));
  expect(apply).not.toHaveBeenCalled();
  expect(workspaceApi).toHaveBeenCalledTimes(1);
});

it("surfaces repeated connection failures and recovers without a page reload", async () => {
  vi.mocked(workspaceApi).mockRejectedValueOnce(new Error()).mockRejectedValueOnce(new Error())
    .mockResolvedValue({ cursor: "ok", chats: false, library: false });
  const { result } = renderHook(() => useWorkspaceChanges("owner", false, vi.fn()));
  await act(() => vi.advanceTimersByTimeAsync(3800));
  expect(result.current.offline).toBe(true);
  result.current.retry();
  await act(() => vi.advanceTimersByTimeAsync(100));
  expect(result.current.offline).toBe(false);
});
