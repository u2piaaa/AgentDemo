import { useState } from "react";
import { reindexDocument } from "../../api";
import type { KnowledgeDocument } from "../../types";

export function DocumentCard({ document, onUpdated, onRead, embeddingHost }: {
  onRead: () => void;
  document: KnowledgeDocument;
  onUpdated: (document: KnowledgeDocument) => void;
  embeddingHost?: string | null;
}) {
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [embed, setEmbed] = useState(false);
  async function reindex() {
    if (busy) return;
    setBusy(true);
    setNotice("");
    try {
      const updated = await reindexDocument(document.id, !!embeddingHost && embed);
      onUpdated(updated);
      setNotice(embed && embeddingHost && updated.retrieval_mode === "keyword"
        ? "向量服务不可用，已保留本地关键词检索。" : "索引已更新。");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "重建索引失败");
    } finally {
      setBusy(false);
      setEmbed(false);
    }
  }
  return <div className="mini-card">
    <strong className="attachment-name">{document.title}</strong>
    <button className="text-link" type="button" disabled={busy} onClick={onRead}>
      查阅与管理附件
    </button>
    <span>{document.source_type.toUpperCase()} · {document.status === "indexed" ? "已索引" : document.status}</span>
    <p>{document.retrieval_mode === "hybrid" ? "语义与关键词" : "关键词检索"}</p>
    {embeddingHost && <label className="check-option">
      <input type="checkbox" disabled={busy} checked={embed} onChange={e => setEmbed(e.target.checked)} />
      同时将正文发至 {embeddingHost} 更新向量
    </label>}
    <button type="button" className="text-link" onClick={() => void reindex()} disabled={busy}>
      {busy ? "正在重建索引…" : "重建索引"}
    </button>
    {notice && <p role="status">{notice}</p>}
  </div>;
}
