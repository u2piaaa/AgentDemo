import type { Citation } from "../../types";

/** A source number identifies a quotation, not a step in the retrieval path. */
export function graphEvidence(citations: Citation[]) {
  const labels = new Map<Citation, string>();
  const pair = citations.filter((c) => c.retrieval_method === "graph");
  if (pair.length !== 2 || !pair.some((c) => c.metadata?.graph_step === 1) ||
      !pair.some((c) => c.metadata?.graph_step === 2)) return labels;
  for (const c of pair) {
    const predicate = c.metadata?.graph_predicate;
    if (c.metadata?.truncated || typeof c.content !== "string" || !c.content.trim() || typeof predicate !== "string" ||
        !predicate.trim() || predicate.length > 40) return new Map<Citation, string>();
    labels.set(c, `关联依据 ${c.metadata?.graph_step}/2 · ${predicate.trim()}`);
  }
  return labels;
}

export function retrievalLabel(citation: Citation) {
  switch (citation.retrieval_method) {
    case "graph": return "关联检索";
    case "hybrid_rrf": return "混合检索 (RRF)";
    case "vector": return "语义";
    case "keyword": return "关键词";
    case "memory": return "长期记忆";
    case "local_multilingual": return "多语匹配";
    case "local_vector": return "向量匹配";
    case "selected_excerpt": return "所选资料开头";
    case "conversation_context": return "附件上下文";
    default: return citation.metadata?.attachment ? "附件上下文" : "资料检索";
  }
}
