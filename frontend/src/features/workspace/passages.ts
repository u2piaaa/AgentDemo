export type Range = { start: number; end: number };
export const maxMatches = 10_000;

// Retrieval offsets count Unicode code points. The browser slices UTF-16 strings.
export function citationRange(text: string, start?: number, end?: number): Range | undefined {
  if (start == null || end == null || start < 0 || end <= start) return;
  let index = 0,
    offset = 0,
    from = 0;
  for (const char of text) {
    if (index === start) from = offset;
    offset += char.length;
    if (++index === end) return { start: from, end: offset };
  }
}

export function findMatches(text: string, value: string, limit = maxMatches + 1): Range[] {
  const query = value.trim();
  if (!query) return [];
  // Escape every regexp operator; this is literal substring search.
  const pattern = new RegExp(query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "giu");
  const hits: Range[] = [];
  for (const hit of text.matchAll(pattern)) {
    const start = hit.index!;
    hits.push({ start, end: start + hit[0].length });
    if (hits.length >= limit) break;
  }
  return hits;
}
