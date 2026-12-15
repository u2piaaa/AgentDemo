import type { Answer, Comparison, Model } from "./types";

function record(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}
function model(v: unknown): v is Model {
  return (
    record(v) &&
    typeof v.id === "string" &&
    typeof v.name === "string" &&
    typeof v.host === "string" &&
    typeof v.provider === "string"
  );
}
export function parseComparison(data: unknown): Comparison | undefined {
  if (!record(data)) return;
  const { models, completed, result, delta } = data;
  if (
    !Array.isArray(models) ||
    models.length < 2 ||
    models.length > 3 ||
    !models.every(model) ||
    new Set(models.map((m) => m.id)).size !== models.length ||
    typeof completed !== "number" ||
    !Number.isInteger(completed) ||
    completed < 0 ||
    completed > models.length
  )
    return;
  if (delta !== undefined) {
    if (
      result !== null ||
      completed === models.length ||
      !record(delta) ||
      typeof delta.id !== "string" ||
      !models.some((m) => m.id === delta.id) ||
      typeof delta.text !== "string" ||
      !delta.text
    )
      return;
    return { models, completed, result: null, delta: { id: delta.id, text: delta.text } };
  }
  if (!completed && result === null) return { models, completed, result: null };
  if (
    !completed ||
    !record(result) ||
    typeof result.content !== "string" ||
    (result.error !== undefined && typeof result.error !== "string")
  )
    return;
  const target = models.find((m) => m.id === result.id);
  if (!target) return;
  return { models, completed, result: { ...target, content: result.content, error: result.error } };
}

export function mergeComparison(previous: unknown, step: Comparison): Answer[] {
  const answers: Array<Answer> = Array.isArray(previous) ? previous : [];
  return step.models.map((m) => {
    if (step.result?.id === m.id) return step.result;
    const last = answers.find((a) => a.id === m.id) ?? { ...m, content: "", pending: true };
    if (last.pending && step.delta?.id === m.id) return { ...last, content: last.content + step.delta.text };
    return last;
  });
}
