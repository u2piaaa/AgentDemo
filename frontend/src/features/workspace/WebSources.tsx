import { ChevronDown, ExternalLink, Globe2, BookOpen, BookmarkPlus } from "lucide-react";
import type { RefObject } from "react";
import type { WebExcerpt, WebSource } from "./fetchedSources";
import "./webSources.css";

const kind = { read: "已读正文", snippet: "仅有摘要", failed: "正文未取得" };

export function WebSources({ rows, list, onSave }: {
  rows: WebSource[];
  list: RefObject<HTMLDivElement | null>;
  onSave?: (entry: WebExcerpt) => void;
}) {
  if (!rows.length) return null;
  const count = rows.filter(r=>r.body).length;
  const source = (item: WebSource) => (
    <details key={item.id} className="web-source" data-source={item.id}>
      <summary>
        <span className="web-id">{item.id}</span>
        <span className="web-heading">
          <strong title={item.title}>{item.title}</strong>
          <span>{item.host}</span>
        </span>
        <span className={"web-status " + item.status}>{kind[item.status]}</span>
        <ChevronDown size={16} aria-hidden="true" />
      </summary>
      <div className="web-proof">
        {item.date && <p>来源标注时间 · {item.date}</p>}
        {item.snippet && <p><strong>搜索摘要</strong>　{item.snippet}</p>}
        {item.body ? <>
          <strong><BookOpen size={14} aria-hidden="true"/> 本次读取的正文片段</strong>
          <pre tabIndex={0} role="region" aria-label={item.id + " 正文片段"}>{item.body.content}</pre>
        </> : <p>{item.status === "failed"
          ? "本次未取得可用正文，请结合搜索摘要并自行核对原文。"
          : "本次未读取网页正文，摘要来自搜索服务。"}</p>}
        <div className="web-actions">
          <a className="text-link" href={item.url} rel="noopener noreferrer" target="_blank" title={item.url}
            aria-label={`打开原网页 ${item.id}，${item.host}`}>
            <ExternalLink size={15} aria-hidden="true" />打开原网页
          </a>
          {item.body && onSave && <button type="button" className="text-link"
            onClick={() => onSave(item.body!)}>
            <BookmarkPlus size={15} aria-hidden="true"/>保存网页内容
          </button>}
        </div>
      </div>
    </details>
  );
  return (
    <div ref={list} className="web-evidence" role="region" aria-label="网页来源">
      <div className="web-total">
        <Globe2 size={15} aria-hidden="true" /> 网页来源 · {rows.length}
        <span>{count ? `${count} 页已读正文` : "未读取正文"}</span>
      </div>
      {rows.slice(0,4).map(source)}
      {rows.length > 4 && <details className="web-more">
        <summary>其余 {rows.length - 4} 个来源</summary>
        {rows.slice(4).map(source)}
      </details>}
    </div>
  );
}
