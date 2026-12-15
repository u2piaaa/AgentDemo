import { describe, expect, it } from "vitest";
import { fetchedSources } from "./fetchedSources";
import { freshOptions, sameScope, selectionOptions, spaceLabel } from "./types";

const tool = {
  tool_name: "mcp.fetch.fetch",
  provider: "mcp_server",
  arguments: { url: "https://example.org/sources" },
  result: { status: "success", provider: "mcp_server", output: { content: "网页段落" } },
};

describe("saving a web excerpt", () => {
  it("deduplicates successful fetch calls without turning a summary into evidence", () => {
    expect(
      fetchedSources([
        null,
        tool,
        tool,
        { ...tool, result: { ...tool.result, output: {}, output_summary: "summary" } },
      ]),
    ).toEqual([{ url: tool.arguments.url, host: "example.org", content: "网页段落" }]);
  });
  it("rejects credentials, failed calls, other providers and raw tool protocols", () => {
    const outputs = [
      { isError: true },
      { raw: { isError: true } },
      { content: " " },
      { content: "<｜｜DSML｜｜tool_calls>" },
      { content: "<invoke />" },
    ];
    expect(
      fetchedSources([
        ...["file:///hello", "https://name:pw@example.org", "bogus"].map((url) => ({
          ...tool,
          arguments: { url },
        })),
        ...outputs.map((output) => ({
          ...tool,
          result: { ...tool.result, output: { ...tool.result.output, ...output } },
        })),
        { ...tool, provider: "local" },
        { ...tool, tool_name: "mcp.other.fetch" },
        { ...tool, result: { ...tool.result, status: "failed" } },
        { ...tool, result: { ...tool.result, error: "blocked" } },
      ]),
    ).toEqual([]);
  });
});
describe("picking a chat boundary", () => {
  it("clears auto-capture, preserves ordering independence and recognizes old scope objects", () => {
    const start = { ...freshOptions(), remember: true };
    const a = selectionOptions(start, ["b", "a"]);
    expect(a.remember).toBe(false);
    expect(spaceLabel(a.scope, [])).toBe("已选 2 份资料");
    expect(sameScope(a.scope, selectionOptions(start, ["a", "b"]).scope)).toBe(true);
    expect(sameScope(a.scope, selectionOptions(start, ["a", "b"], "first").scope)).toBe(false);
    expect(sameScope(a.scope, selectionOptions(start, ["a"]).scope)).toBe(false);
    expect(sameScope(start.scope, { ...start.scope, item_ids: [] })).toBe(true);
  });
});
