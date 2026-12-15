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
