import { it, expect } from "vitest";
import { mergeComparison, parseComparison } from "./comparison";
import { parseSseChunk } from "../../api";
const models = ["slow", "fast"].map((id) => ({ id, name: id, host: "here", provider: "test" }));
it("previews completed lanes without mixing answers or changing their order", () => {
  const before = mergeComparison([], { models, completed: 0, result: null });
  expect(before.every((m) => m.pending)).toBe(true);
  const event = {
    label: "comparing",
    comparison: { models, completed: 1, result: { ...models[1], content: "fast first" } },
  };
  const [step] = parseSseChunk("event: status\ndata: " + JSON.stringify(event));
  if (step.event !== "status" || !step.data.comparison) throw new Error("step missing");
  const next = mergeComparison(before, step.data.comparison);
  expect(next[0].pending).toBe(true);
  expect(next[1].content).toEqual("fast first");
  const failed = mergeComparison(next, {
    models,
    completed: 2,
    result: { ...models[0], content: "", error: "timeout" },
  });
  expect(failed[0].error).toEqual("timeout");
  expect(failed[1].content).toEqual("fast first");
});
it("rejects malformed route previews", () => {
  expect(parseComparison({ models, completed: 1, result: { id: "other", content: "x" } })).toBeUndefined();
  expect(parseComparison({ models: [models[0], models[0]], completed: 0, result: null })).toBeUndefined();
  expect(parseComparison({ models, completed: 4, result: null })).toBeUndefined();
});

it("streams distinct previews, discards failed partials and ignores late fragments", () => {
  const update = (id: string, text: string) =>
    parseComparison({ models, completed: 0, result: null, delta: { id, text } })!;
  let answers = mergeComparison([], update("slow", "first "));
  answers = mergeComparison(answers, update("fast", "other"));
  answers = mergeComparison(answers, update("slow", "second"));
  expect(answers.map((a) => a.content)).toEqual(["first second", "other"]);
  expect(answers.every((a) => a.pending)).toBe(true);
  answers = mergeComparison(answers, {
    models,
    completed: 1,
    result: { ...models[0], content: "", error: "lost" },
  });
  answers = mergeComparison(answers, update("slow", "late"));
  expect(answers[0].content).toBe("");
  expect(answers[0].error).toBe("lost");
  expect(answers[1].content).toBe("other");
  expect(update("bad", "text")).toBeUndefined();
  expect(update("fast", "")).toBeUndefined();
});
