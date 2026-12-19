import { useId, useLayoutEffect, useMemo, useRef, useState } from "react";

const graphemes = typeof Intl.Segmenter === "function"
  ? new Intl.Segmenter(undefined, { granularity: "grapheme" }) : null;
const east = /[\p{Script=Han}\p{Script=Katakana}\p{Script=Hiragana}\p{Script=Hangul}]/u;
const stop = /[。！？!?；;.\r\n]/;
const maxExcerpt = 104;

// Whole alphabetic words prevent matches inside unrelated longer words. Keep
// unspaced scripts searchable and retain original grapheme positions throughout.
function units(chars: string[]) {
  const terms: { key: string; start: number; end: number }[] = [];
  let word = false;
  chars.forEach((char, i) => {
    const part = /^[\p{L}\p{N}]/u.test(char) && !east.test(char);
    const key = part || east.test(char) ? char.normalize().toLowerCase() : /^[ \t]$/.test(char) ? " " : "";
    if (part && word) {
      const current = terms[terms.length - 1];
      current.key += key;
      current.end = i + 1;
    } else terms.push({ key, start: i, end: i + 1 });
    word = part;
  });
  return terms;
}

function meaningful(value: string) {
  if (east.test(value)) return value.length > 1 && !/^(?:什么|如何|哪些|哪里|是否|为什么|一个|可以|请问|的是)$/.test(value);
  const words = value.replace(/\b(?:the|and|for|that|with|what|when|where|which|who|how|was|were|are|does|did|from)\b/gi, "");
  return (words.match(/\p{L}/gu)?.length ?? 0) >= 3;
}

// A local reading aid, independent of retrieval score. Never manufacture a
// translation or show an unrelated sentence for a cross-language result.
export function locatePhrase(content: string, query: string) {
  if (!graphemes || !query.trim()) return;
  const split = (value: string) => Array.from(graphemes.segment(value), part => part.segment);
  const chars = split(content);
  const text = units(chars), question = units(split(query.trim()));
  const lengths = new Uint16Array(question.length + 1);
  let start = 0, end = 0;
  for (let i = 0; i < text.length; ++i) {
    const token = text[i];
    for (let j = question.length; j > 0; --j) {
      const n = token.key && token.key === question[j - 1].key ? lengths[j - 1] + 1 : 0;
      lengths[j] = n;
      if (!n || token.key === " ") continue;
      const first = i - n + 1;
      const left = text[first + Number(text[first].key === " ")].start;
      if (token.end - left <= Math.max(1, end - start)) continue;
      if (!meaningful(chars.slice(left, token.end).join("").toLowerCase())) continue;
      start = left;
      end = token.end;
    }
  }
  if (!end) return;
  let from = start, to = end;
  while (from > 0 && !stop.test(chars[from - 1])) from--;
  while (to < chars.length && !stop.test(chars[to])) to++;
  if (to < chars.length && !/\s/.test(chars[to])) to++;
  const left = Math.max(from, start - Math.max(0, Math.min(30, maxExcerpt - (end - start))));
  const right = Math.min(to, left + maxExcerpt);
  return {
    before: chars.slice(left, start).join(""),
    highlight: chars.slice(start, Math.min(end, right)).join(""),
    after: chars.slice(end, right).join(""),
    clippedLeft: left > from, clippedRight: right < to,
  };
}

export function ComparisonSpot({ content, query }: { content: string; query: string }) {
  const hit = useMemo(() => locatePhrase(content, query), [content, query]);
  if (!hit) return null;
  return (
    <div className="comparison-spot">
      <small>段内定位</small>
      <p data-left={hit.clippedLeft} data-right={hit.clippedRight}>
        {hit.before}<mark>{hit.highlight}</mark>{hit.after}
      </p>
    </div>
  );
}

export function ComparisonQuote({ name, text }: { name: string; text: string }) {
  const id = useId();
  const quote = useRef<HTMLQuoteElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [long, setLong] = useState(text.length > 160 || text.split("\n").length > 4);
  useLayoutEffect(() => {
    const node = quote.current!;
    if (typeof ResizeObserver === "undefined") return;
    const measure = () => {
      if (node.clientWidth) setLong(node.scrollHeight > parseFloat(getComputedStyle(node).lineHeight) * 4 + 1);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, [text]);
  const action = expanded ? "收起" : "展开";
  return (
    <>
      <blockquote id={id} className={long && !expanded ? "comparison-short" : ""} ref={quote}>{text}</blockquote>
      {long && (
        <button className="text-link comparison-expand" type="button" aria-controls={id} aria-expanded={expanded}
          aria-label={action + name + "全文"} onClick={() => {
            if (expanded) quote.current?.scrollIntoView?.({ block: "nearest" });
            setExpanded(!expanded);
          }}>
          {action}全文
        </button>
      )}
    </>
  );
}
