import { Layers3 } from "lucide-react";
import { allowsGraphRecall, spaceLabel, type WorkspaceTrace } from "../workspace/types";

/** Older tasks have no route snapshot. Never infer one from the current composer. */
export function TaskScope({ value }: { value: unknown }) {
  const trace = value as WorkspaceTrace | null;
  if (!trace?.options?.scope || !Array.isArray(trace.models) || !Array.isArray(trace.spaces)) return null;
  return <p className="task-scope">
    <Layers3 size={14} aria-hidden="true" />
    {spaceLabel(trace.options.scope, trace.spaces)} · {trace.models.map(model => model.name).join(" / ")}
    {trace.persona && " · " + trace.persona}
    {allowsGraphRecall(trace.options.scope) && trace.options.graph_recall === false && " · 关联检索关闭"}
    {trace.options.remember && " · 保存问答"}
  </p>;
}
