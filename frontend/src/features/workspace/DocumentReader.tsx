import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronUp, ScanText, Search } from "lucide-react";
import { citationRange, findMatches, maxMatches } from "./passages";
import type { Sheet } from "./types";

type DetailSheet = Extract<Sheet, { type: "detail" }>;

export function SearchPreview({ text, query }: { text: string; query: string }) {
  const hit = findMatches(text, query, 1)[0];
  if (!hit) return <>{text}</>;
  const left = text.slice(0, hit.start).replace(/\s+/gu, " ");
  return (
    <>
      {left}
      <mark>{text.slice(hit.start, hit.end)}</mark>
      {text.slice(hit.end)}
    </>
  );
}

export function DocumentReader({
  text,
  sheet,
  version,
  query,
  update,
}: {
  text: string;
  sheet: Pick<DetailSheet, "version" | "start" | "end">;
  version?: number;
  query: string;
  update: (v: string) => void;
}) {
  const [index, setIndex] = useState(0);
  const [jumped, jump] = useState(0);
  const reader = useRef<HTMLPreElement>(null);
  const highlight = useRef<HTMLElement>(null);
  const source = useMemo(
    () => (version === sheet.version ? citationRange(text, sheet.start, sheet.end) : undefined),
    [version, sheet, text],
  );
  const matches = useMemo(() => findMatches(text, query), [text, query]);
  const active = !!query.trim();
  const count = Math.min(matches.length, maxMatches);
  const hit = active ? matches[index] : source;

  useLayoutEffect(() => {
    const group = reader.current,
      mark = highlight.current;
    if (!group || !mark) return;
    group.scrollTop +=
      mark.getBoundingClientRect().top -
      group.getBoundingClientRect().top -
      Math.max(12, (group.clientHeight - mark.offsetHeight) / 2);
  }, [hit, jumped]);

  function next(delta: number) {
    if (count) {
      setIndex((i) => (i + delta + count) % count);
      jump((j) => j + 1);
    }
  }
  function change(value: string) {
    update(value);
    setIndex(0);
  }

  return (
    <section className="document-reader" aria-label="阅读资料">
      <div className="reader-controls">
        <label className="work-search">
          <Search size={16} />
          <input
            type="search"
            value={query}
            aria-label="在正文中查找"
            placeholder="在正文中查找"
            maxLength={160}
            onChange={(e) => change(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.nativeEvent.isComposing) {
                e.preventDefault();
                next(e.shiftKey ? -1 : 1);
              }
            }}
          />
        </label>
        {active && (
          <>
            <small role="status">
              {count ? `${index + 1} / ${count}${matches.length > count ? "+" : ""}` : "正文未匹配"}
            </small>
            <button
              type="button"
              className="icon-button"
              disabled={!count}
              aria-label="上一个匹配"
              onClick={() => next(-1)}
            >
              <ChevronUp size={17} />
            </button>
            <button
              type="button"
              className="icon-button"
              disabled={!count}
              aria-label="下一个匹配"
              onClick={() => next(1)}
            >
              <ChevronDown size={17} />
            </button>
          </>
        )}
        {source && (
          <button
            type="button"
            className="text-link"
            onClick={() => {
              change("");
              jump((j) => j + 1);
            }}
          >
            <ScanText size={16} />
            回到引用
          </button>
        )}
      </div>
      <pre className="document-text" tabIndex={0} ref={reader} aria-label="资料正文" role="region">
        {hit ? (
          <>
            {text.slice(0, hit.start)}
            <mark ref={highlight}>{text.slice(hit.start, hit.end)}</mark>
            {text.slice(hit.end)}
          </>
        ) : (
          text
        )}
      </pre>
    </section>
  );
}
