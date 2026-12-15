import { describe, expect, it } from "vitest";
import { readTranscript } from "./transcript";

function lines(...items: unknown[]) {
  return items.map((x) => JSON.stringify(x)).join("\n");
}
function event(type: string, message: string, extra = {}) {
  return { type: "event_msg", payload: { type, message, ...extra } };
}
function claude(uuid: string, parentUuid: string | null, type: string, content: unknown, extra = {}) {
  return { uuid, parentUuid, type, sessionId: "local", message: { role: type, content }, ...extra };
}
describe("visible transcript reader", () => {
  it("imports only user and answer events once and applies rollbacks", () => {
    const result = readTranscript(
      lines(
        { type: "session_meta", payload: { id: "a", cwd: "private" }, timestamp: "2024-09-08T12:00:00Z" },
        event("user_message", "Question"),
        event("item_completed", "", {
          thread_id: "a",
          item: { type: "UserMessage", content: [{ type: "text", text: "Question" }] },
        }),
        { type: "response_item", payload: { role: "developer", content: "private" } },
        event("agent_reasoning", "private"),
        event("agent_message", "private", { phase: "commentary" }),
        event("item_completed", "", {
          item: { type: "AgentMessage", phase: "final_answer", content: [{ type: "Text", text: "Answer" }] },
        }),
        event("agent_message", "Answer"),
        event("user_message", "rollback"),
        event("agent_message", "rollback"),
        event("thread_rolled_back", "", { num_turns: 1 }),
        event("agent_message", "<invoke>private</invoke>"),
      ),
    );
    expect(result).toEqual({
      platform: "Codex",
      created_at: "2024-09-08T12:00:00.000Z",
      messages: [
        { role: "user", content: "Question" },
        { role: "assistant", content: "Answer" },
      ],
    });
  });
  it("keeps only the selected Claude Code parent chain and no tool or thinking text", () => {
    const result = readTranscript(
      lines(
        claude("a", null, "user", "question"),
        claude("b", "a", "assistant", "abandoned"),
        claude("c", "a", "assistant", [
          { type: "thinking", text: "private" },
          { type: "tool_use", input: "private" },
        ]),
        claude("d", "c", "user", [
          { type: "tool_result", text: "private" },
          { type: "text", text: "auxiliary" },
        ]),
        claude("e", "d", "assistant", [{ type: "text", text: "answer" }]),
        claude("f", "a", "assistant", "subagent", { isSidechain: true }),
        claude("g", "e", "user", "system memory", { isMeta: true }),
      ),
    );
    expect(result.platform).toBe("Claude Code");
    expect(result.messages).toEqual([
      { role: "user", content: "question" },
      { role: "assistant", content: "answer" },
    ]);
  });
  it("rejects mixed, ambiguous, cyclic or unreadable records", () => {
    for (const text of [
      "invalid",
      "{}",
      lines(event("thread_rolled_back", "", { num_turns: 1 })),
      lines(claude("a", "a", "user", "hi")),
      lines(claude("a", "missing", "user", "hi")),
      lines(claude("a", null, "user", "alpha"), event("agent_message", "ok")),
      lines(
        { type: "session_meta", payload: { id: "a" } },
        { type: "session_meta", payload: { id: "b" } },
        event("user_message", "question"),
      ),
    ])
      expect(() => readTranscript(text)).toThrow();
  });
});
