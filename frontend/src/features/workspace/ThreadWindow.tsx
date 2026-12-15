import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight, ArrowUp, ArrowDown } from "lucide-react";
import type { MessageWindow } from "../../types";
import { useResource } from "./Workspace";

const step = 48;

export function useThreadWindow(id: string, query: string, anchor?: string | null) {
  const [at, setAt] = useState<{ offset: number; target?: number }>();
  const preview = useRef<HTMLDivElement>(null);
  const params = new URLSearchParams({ limit: String(step) });
  if (query.trim()) params.set("q", query.trim());
  if (at) params.set("offset", String(at.offset));
  else if (anchor) params.set("anchor", anchor);
  const { data, error, loading } = useResource<MessageWindow>(`history/${id}/window?${params}`);
  const { total = 0, offset = 0, matches = [] } = data ?? {};
  const target = at?.target ?? matches.find((m) => m >= offset && m < offset + step);
  const current = target === undefined ? -1 : matches.indexOf(target);

  useEffect(() => {
    const node = preview.current;
    if (!node || !data) return;
    const match = node.querySelector(target === undefined ? "article.match" : `[data-index="${target}"]`);
    if (match) {
      const box = match.getBoundingClientRect();
      const panel = node.getBoundingClientRect();
      node.scrollTop += box.top - panel.top - Math.max(8, (node.clientHeight - box.height) / 2);
      match.scrollIntoView?.({ block: "nearest" });
    } else node.scrollTop = 0;
  }, [data, target]);

  function jump(position: number) {
    setAt({ offset: Math.floor(position / step) * step, target: position });
  }
  const before = matches.filter((m) => m < (target ?? offset)).at(-1);
  const after = matches.find((m) => m > (target ?? offset - 1));
  const controls = (total > step || matches.length > 1) && (
    <div className="thread-navigation">
      {total > step && (
        <div className="pagination" role="group" aria-label="分页查看消息">
          <button
            className="icon-button"
            aria-label="最早消息"
            disabled={!offset}
            onClick={() => setAt({ offset: 0 })}
          >
            <ChevronsLeft size={16} />
          </button>
          <button
            className="icon-button"
            aria-label="上一页消息"
            disabled={!offset}
            onClick={() => setAt({ offset: Math.max(0, offset - step) })}
          >
            <ChevronLeft size={16} />
          </button>
          <span role="status">
            {offset + 1}–{Math.min(total, offset + step)} / {total}
          </span>
          <button
            className="icon-button"
            aria-label="下一页消息"
            disabled={offset + step >= total}
            onClick={() => setAt({ offset: offset + step })}
          >
            <ChevronRight size={16} />
          </button>
          <button
            className="icon-button"
            aria-label="最新消息"
            disabled={offset + step >= total}
            onClick={() => setAt({ offset: Math.floor((total - 1) / step) * step })}
          >
            <ChevronsRight size={16} />
          </button>
        </div>
      )}
      {!!matches.length && (
        <div className="pagination" role="group" aria-label="定位匹配消息">
          <button
            className="icon-button"
            aria-label="上条匹配消息"
            disabled={before === undefined}
            onClick={() => before !== undefined && jump(before)}
          >
            <ArrowUp size={15} />
          </button>
          <span role="status">
            {current >= 0 ? `匹配 ${current + 1} / ${matches.length}` : `共 ${matches.length} 条匹配`}
          </span>
          <button
            className="icon-button"
            aria-label="下条匹配消息"
            disabled={after === undefined}
            onClick={() => after !== undefined && jump(after)}
          >
            <ArrowDown size={15} />
          </button>
        </div>
      )}
    </div>
  );

  return { messages: data?.items, controls, preview, target, offset, loading, error };
}
