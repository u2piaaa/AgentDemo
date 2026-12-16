/** Reuse only already-executed Fetch MCP output. Never follow a link or read a model summary. */
export type WebExcerpt = { url: string; host: string; content: string };

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && !!value && !Array.isArray(value);
}

export function fetchedSources(raw: unknown): WebExcerpt[] {
  if (!Array.isArray(raw)) return [];
  const excerpts: WebExcerpt[] = [];
  for (const entry of raw) {
    if (!record(entry) || entry.tool_name !== "mcp.fetch.fetch" || entry.provider !== "mcp_server") continue;
    const { result, arguments: args } = entry;
    if (
      !record(args) ||
      typeof args.url !== "string" ||
      args.url.length > 2048 ||
      !record(result) ||
      result.status !== "success" ||
      result.provider !== "mcp_server" ||
      result.error
    )
      continue;
    const output = result.output;
    if (
      !record(output) ||
      output.isError ||
      (record(output.raw) && output.raw.isError) ||
      typeof output.content !== "string"
    )
      continue;
    const content = output.content.trim();
    if (
      !content ||
      content.length > 1_000_000 ||
      /<\s*\/?\s*(?:[|｜]*DSML|tool_calls?\b|invoke\b)/i.test(content)
    )
      continue;
    let url: URL;
    try {
      url = new URL(args.url);
    } catch {
      continue;
    }
    if (!["https:", "http:"].includes(url.protocol) || url.username || url.password || url.href.length > 2048)
      continue;
    if (!excerpts.some((e) => e.url === url.href && e.content === content)) {
      excerpts.push({ url: url.href, host: url.hostname, content });
    }
  }
  return excerpts;
}

export type WebSource = {
  id: string;
  url: string;
  host: string;
  title: string;
  snippet: string;
  date?: string;
  body?: WebExcerpt;
  status: "read" | "snippet" | "failed";
};

export function webEvidence(raw: unknown, calls: unknown): WebSource[] {
  if (!Array.isArray(raw) || !Array.isArray(calls)) return [];
  // A number in model prose, pasted HTML or a stale metadata field cannot
  // introduce a link. Require the matching stored search or Fetch output.
  const excerpts = fetchedSources(calls);
  const returned = new Set<string>();
  for (const entry of calls) {
    if (!record(entry) || entry.tool_name !== "web_search" || !record(entry.result) ||
        entry.result.status !== "success" || entry.result.error || !record(entry.result.output)) continue;
    const rows = entry.result.output.results;
    if (Array.isArray(rows)) {
      for (const row of rows) if (record(row) && typeof row.url === "string") returned.add(row.url);
    }
  }
  const items: WebSource[] = [];
  const text = (value: unknown, limit: number) => typeof value === "string" &&
    !/<\s*\/?\s*(?:[|｜]*DSML|tool_calls?\b|invoke\b|tool_use\b|function_calls?\b)/i.test(value)
    ? value.slice(0, limit) : "";
  for (const item of raw.slice(0, 60)) {
    if (!record(item) || typeof item.id !== "string" || !/^W[1-9]\d?$/.test(item.id) ||
        typeof item.url !== "string" || item.url.length > 2048 || /[\s\\<>]/.test(item.url)) continue;
    let link: URL;
    try { link = new URL(item.url); } catch { continue; }
    if (!["http:", "https:"].includes(link.protocol) || link.username || link.password ||
        items.some(s => s.id === item.id || s.url === link.href)) continue;
    const body = excerpts.find(e => e.url === link.href);
    if (!body && !returned.has(item.url)) continue;
    const date = text(item.published_at, 80);
    items.push({
      id: item.id, url: link.href, host: link.hostname, title: text(item.title, 240) || link.hostname,
      snippet: text(item.snippet, 400), date: date || undefined, body,
      status: body ? "read" : item.status === "failed" || item.status === "read" ? "failed" : "snippet",
    });
  }
  return items;
}
