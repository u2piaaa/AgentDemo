// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { getChatWindow } from "../../api";
import type { MessageWindow } from "../../types";
import { approvalMessage, useChatWindow } from "./useChatWindow";

vi.mock("../../api", () => ({ getChatWindow: vi.fn() }));
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const live = {
  id: "approval",
  role: "assistant",
  content: "",
  metadata: {
    approval: { message: "original query" },
    tool_calls: [
      {
        tool_name: "read_file",
        requires_confirmation: true,
        result: { status: "failed", error: "Tool requires confirmation before execution" },
      },
    ],
  },
} as const;

function page(id: string, offset = 0): MessageWindow {
  return {
    total: offset + 1,
    offset,
    items: [{ id, conversation_id: "c1", created_at: "2024-01-01", role: "user", content: "visible" }],
    earlier_tools: offset ? [live] : [],
    matches: [],
  };
}

it("restores a pending tool and its actual prompt when the corresponding question is outside the window", () => {
  const { result } = renderHook(useChatWindow);
  act(() => result.current.replace(page("new", 1)));
  const { pending, messages } = result.current;
  expect(pending).toHaveLength(1);
  expect(approvalMessage("approval", messages, pending)).toBe("original query");
  expect(approvalMessage("approval", [...messages, live], [])).toBe("original query");
  expect(approvalMessage("unknown", messages, pending)).toBe("");
  expect(approvalMessage("draft", [...messages, { role: "assistant", id: "draft", content: "" }], [])).toBe(
    "visible",
  );
});
it("drops an older load if the reader already changed conversations", async () => {
  let finish!: (data: MessageWindow) => void;
  vi.mocked(getChatWindow).mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  const { result } = renderHook(useChatWindow);
  act(() => result.current.replace(page("new", 1)));
  let loading!: Promise<void>;
  act(() => {
    loading = result.current.loadEarlier("c1");
  });
  act(() => result.current.replace(page("other")));
  await act(async () => {
    finish(page("earlier"));
    await loading;
  });
  expect(result.current.messages.map((m) => m.id)).toEqual(["other"]);
  expect(result.current.pending).toEqual([]);
  expect(result.current.loading).toBe(false);
});
it("appends pages in chronological order and rejects stale offsets", async () => {
  const { result } = renderHook(useChatWindow);
  act(() => result.current.replace(page("new", 1)));
  vi.mocked(getChatWindow).mockResolvedValueOnce(page("wrong", 2)).mockResolvedValueOnce(page("earlier"));
  await act(() => result.current.loadEarlier("c1"));
  expect(result.current.error).toContain("记录已变化");
  await act(() => result.current.loadEarlier("c1"));
  expect(result.current.error).toBe("");
  expect(result.current.messages.map((m) => m.id)).toEqual(["earlier", "new"]);
  expect(result.current.offset).toBe(0);
  expect(result.current.pending).toEqual([]);
});
