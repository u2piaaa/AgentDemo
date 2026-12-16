// @vitest-environment jsdom
import { createRef } from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { webEvidence } from "./fetchedSources";
import { WebSources } from "./WebSources";

afterEach(cleanup);
const [first, second, third] = ["a","b","c"].map(id => "https://example.org/" + id);
const rows = [first, second, third].map((url, i) => ({
  id:"W"+(i+1), url, title:"Report "+(i+1), snippet:"short", status:i === 1 ? "failed" : "read",
}));
const search = {tool_name:"web_search", result:{status:"success", output:{results:rows}}};
const read = {tool_name:"mcp.fetch.fetch", provider:"mcp_server", arguments:{url:first},
  result:{provider:"mcp_server",status:"success", output:{content:"actual read evidence"}}};

it("requires tool output for every source and body", () => {
  const parsed = webEvidence([...rows, rows[0], {id:"W4",url:"https://example.org/unverified"}], [search,read]);
  expect(parsed.map(s=>s.status)).toEqual(["read","failed","failed"]);
  expect(parsed[0].body?.content).toBe("actual read evidence");
  expect(webEvidence(rows, [])).toEqual([]);
  expect(webEvidence(rows, [{...search,result:{...search.result,status:"failed"}}])).toEqual([]);
});

it("displays excerpts as text, saves only a read body and never embeds external media", () => {
  const save = vi.fn();
  const items = webEvidence(rows.map(r=>({...r,snippet:"<img src='https://example.org/track'/>"})), [search,read]);
  const {container}=render(<WebSources list={createRef()} rows={items} onSave={save}/>);
  expect(container.querySelector("img,iframe")).toBeNull();
  const firstRow=container.querySelector("summary")!;
  fireEvent.click(firstRow);
  expect(screen.getByText("actual read evidence")).toBeTruthy();
  expect(container.querySelectorAll("button")).toHaveLength(1);
  fireEvent.click(screen.getByRole("button",{name:"保存网页内容"}));
  expect(save.mock.calls[0][0].content).toBe("actual read evidence");
  expect(container.querySelector("a")?.rel).toContain("noreferrer");
});
