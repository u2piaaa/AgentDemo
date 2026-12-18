import { describe, expect, it } from "vitest";
import { fetchedSources } from "./fetchedSources";
import { freshOptions, sameScope, selectionOptions, spaceLabel } from "./types";

const tool = {
  tool_name: "mcp.fetch.fetch",
  provider: "mcp_server",
  arguments: { url: "https://example.org/sources" },
  result: { status: "success", provider: "mcp_server", output: { content: "网页段落" } },
};

function savedPage(output: object) {
  return fetchedSources([{...tool, result: {...tool.result, output}}]).map(item => item.content);
}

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
  it("recognizes old Fetch empty-page envelopes without discarding real pages about errors", () => {
    const header = "Content type text/plain cannot be simplified to markdown, but here is the raw content:\r\n" +
      "Contents of " + tool.arguments.url + ":\r\n";
    const empty = "<error>No more content available.</error>";
    const entry = (content: string) => ({...tool, result: {...tool.result, output: {content}}});
    expect(fetchedSources([entry(header + empty), entry(empty), entry(header + "  ")])).toEqual([]);
    const real = "服务可能返回 " + empty;
    expect(fetchedSources([entry(header + real)])[0].content).toBe(real);
  });

  it("does not treat an SDK copy of metadata in earlier Fetch calls as a page", () => {
    const entry = (value: object, content = JSON.stringify(value, null, 2)) => ({
      ...tool, result: {...tool.result, output: {content, structuredContent: value}},
    });
    const info = {title: "not a page", details: {code: 200}};
    expect(fetchedSources([entry(info, JSON.stringify({details: info.details, title: info.title}))])).toEqual([]);
    expect(fetchedSources([entry({...info, markdown: "正文"})])[0].content).toBe("正文");
    const page = '{"title":"real JSON page"}';
    expect(fetchedSources([entry(info, page)])[0].content).toBe(page);
  });

  it("keeps Markdown indentation, line endings and original JSON pages", () => {
    const markdown = "    indented code\r\n\r\n  next  \n";
    const header = "Contents of " + tool.arguments.url + ":\r\n";
    expect(savedPage({content: header + markdown})).toEqual([markdown]);
    const structuredContent = {title: "metadata", markdown};
    const json = '  {"markdown":"a real page","title":"metadata"}\n';
    expect(savedPage({content: json, structuredContent})).toEqual([json]);
    const mirror = "  " + JSON.stringify({markdown, title: "metadata"}) + "\n";
    expect(savedPage({content: mirror, structuredContent})).toEqual([markdown]);
  });

  it("recovers only plain page fields when old Fetch content is empty", () => {
    const markdown = "    original body\n";
    const empty = "Contents of " + tool.arguments.url + ":\n<error>No more content available.</error>\n";
    for (const output of [{}, {content: ""}, {content: "  "}, {content: []}, {content: empty}]) {
      expect(savedPage({...output, structuredContent: {markdown, text: "second"}})).toEqual([markdown]);
    }
    for (const key of ["content", "text", "body", "result"]) {
      expect(savedPage({structuredContent: {markdown: empty, [key]: markdown}})).toEqual([markdown]);
    }
    expect(savedPage({structuredContent: {title: "metadata", body: {text: "nested"}}})).toEqual([]);
  });

  it("recognizes a resource label only when attachments reproduce the old output exactly", () => {
    const uri = "https://example.org/a";
    const label = "Resource: " + uri + "\n";
    const resource = (text: string) => ({type: "resource", resource: {uri, text}});
    const content = label + "  ";
    expect(savedPage({content, attachments: [resource("  ")]})).toEqual([]);
    expect(savedPage({content})).toEqual([content]);
    expect(savedPage({content, attachments: [resource("different")]})).toEqual([content]);
    const body = "    preserved\r\n";
    expect(savedPage({content: content + "\n" + label + body,
      attachments: [resource("  "), resource(body)]})).toEqual([body]);
    expect(savedPage({content: [resource("  "), {type: "text", text: body}]})).toEqual([body]);
  });

  it("does not bypass size, error or tool protocol checks via structured fields", () => {
    const tooLong = " ".repeat(1_000_001);
    const structuredContent = {markdown: "valid-looking replacement"};
    for (const content of [tooLong, [{type: "text", text: tooLong}], "<tool_use>", "</function_call>"]) {
      expect(savedPage({content, structuredContent})).toEqual([]);
    }
    for (const markdown of [tooLong, "<tool_use>", "<function_call>", "</function_calls>"]) {
      expect(savedPage({structuredContent: {markdown, text: "replacement"}})).toEqual([]);
    }
    expect(savedPage({isError: true, structuredContent})).toEqual([]);
    expect(savedPage({raw: {isError: true}, structuredContent})).toEqual([]);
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
