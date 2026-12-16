import { isValidElement, memo, useDeferredValue, useState, type ReactNode } from "react";
import { Check, Copy } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { linkSourceNumbers, type SourceLinks } from "./sourceLinks";

export function safeMessageUrl(value: string): string | undefined {
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) && !url.username && !url.password ? url.href : undefined;
  } catch {
    return undefined;
  }
}

export function CopyButton({ text, label = "复制回答" }: { text: string; label?: string }) {
  const [notice, setNotice] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setNotice("已复制");
    } catch {
      setNotice("无法自动复制，请手动选择文字。");
    }
  }
  return <span className="copy-control">
    <button className="icon-button copy-button" type="button" aria-label={label}
      title={label} onClick={() => void copy()}>
      {notice === "已复制" ? <Check size={16} /> : <Copy size={16} />}
    </button>
    <span className="copy-notice" role="status">{notice}</span>
  </span>;
}

export const MessageContent = memo(function MessageContent({ text, sources }: { text: string; sources?: SourceLinks }) {
  const renderedText = useDeferredValue(text);
  return <div className="markdown-body">
    <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={sources ? [linkSourceNumbers] : []} skipHtml urlTransform={safeMessageUrl}
      components={{
        cite: ({node,children}) => {
          const id = String(node?.properties.value);
          if (id.startsWith("W")) {
            const title = sources?.web?.titles.get(id);
            if (!title) return <span className="missing-source">{children}<span>无对应网页</span></span>;
            return <button type="button" className="inline-source" title={title}
              aria-label={`查看网页来源 ${id}，${title}`} onClick={() => sources?.web?.show(id)}>{children}</button>;
          }
          const number = Number(id);
          const title = sources?.titles.get(number);
          if (!title) return <span className="missing-source" title="本轮资料中找不到这个编号">{children}<span>无对应资料</span></span>;
          return <button type="button" className="inline-source"
            title={title} aria-label={`查看资料 ${number}，${title}`}
            onClick={()=>sources?.show(number)}>{children}</button>;
        },
        a: ({ href, children }) => href
          ? <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
          : <span>{children}</span>,
        // Remote images can carry tracking URLs. Show their descriptions without fetching them.
        img: ({ alt }) => <span className="image-description">{alt ? `[图片 · ${alt}]` : "[图片]"}</span>,
        pre: ({ children }) => <CodeBlock>{children}</CodeBlock>,
        table: ({ children }) => <div className="markdown-table" tabIndex={0} role="region"
          aria-label="回答中的表格"><table>{children}</table></div>,
      }}>
      {renderedText}
    </ReactMarkdown>
  </div>;
});

function CodeBlock({ children }: { children: ReactNode }) {
  const code = isValidElement<{ children?: ReactNode; className?: string }>(children) ? children : null;
  const text = typeof code?.props.children === "string" ? code.props.children : "";
  return <div className="code-block">
    <div className="code-toolbar"><span>{code?.props.className?.replace("language-", "") || "代码"}</span>
      <CopyButton text={text} label="复制代码" /></div>
    <pre tabIndex={0}>{children}</pre>
  </div>;
}
