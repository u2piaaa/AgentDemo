// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ApprovalArguments, ApprovalTime, actionTitle } from "./ActionDetails";
import { ExecutionTraceCard } from "./ExecutionTraceCard";
import { traceFromMessage, type ToolTrace } from "./runtimeTrace";

afterEach(cleanup);
const call = {
  tool_name: "web_search", provider: "local_plugin", approval_id: "id",
  arguments: {query:"星云系统", recency_days:7},
  review: {permission:"network", transport:"python", service:"searxng", host:"data.example.org"},
  approval_status:"pending", approval_expires_at:"2099-05-01T03:04:00Z",
  result:{status:"failed", approval_required:true, error:"Tool requires confirmation before execution"},
  requires_confirmation:true,
};

it("restores the exact service, arguments and approval from persisted metadata", () => {
  const trace = traceFromMessage({id:"m", role:"assistant", content:"",metadata:{tool_calls:[call]}})!;
  const submit = vi.fn();
  render(<ExecutionTraceCard trace={trace} decisions={{}} active={false} busy={false}
    onConfirm={submit} onCancel={vi.fn()}/>);
  for (const text of ["搜索公开网页","data.example.org","网络访问","searxng","查询词","query","\"星云系统\"","7"]) {
    expect(screen.getByText(text)).toBeTruthy();
  }
  expect(screen.getByText(/有效至/).getAttribute("datetime")).toBe(call.approval_expires_at);
  fireEvent.click(screen.getByRole("button",{name:"确认执行"}));
  expect(submit.mock.calls[0][0].arguments).toEqual(call.arguments);
});

it("shows exact nested arguments without executing HTML or cutting the tail", () => {
  const params = {nested: {value:"<img src=x>"+"7".repeat(1200)+"end"}};
  const {container} = render(<ApprovalArguments args={params}/>);
  expect(container.querySelector("pre")?.textContent).toBe(JSON.stringify(params,null,2));
  expect(container.querySelector("img")).toBeNull();
});

it("makes bidi changes visible and handles missing optional metadata", () => {
  const {container} = render(<><ApprovalArguments args={{url:"example.\u202eorg"}}/>
    <ApprovalTime date="bad"/></>);
  expect(container.textContent).toContain("example.\\u202eorg");
  expect(container.querySelector("time")).toBeNull();
  expect(actionTitle({tool_name:"constructor", provider:"mcp_server"} as ToolTrace)).toBe("调用 MCP 工具");
});

it("waits for a stored approval id before exposing any confirmation actions", () => {
  const initial = { ...call, approval_id: undefined, approval_status: undefined,
    approval_expires_at: undefined, search_enrichment: true };
  const pending = traceFromMessage({id:"live", role:"assistant", content:"",
    metadata:{tool_calls:[initial]}})!;
  const saved = traceFromMessage({id:"saved", role:"assistant", content:"",
    metadata:{tool_calls:[call]}})!;
  const actions = {onConfirm: vi.fn(), onCancel: vi.fn(), decisions: {}};
  const {rerender} = render(<ExecutionTraceCard trace={pending} {...actions} active busy/>);
  expect(screen.getAllByText("正在保存审批请求").length).toBeGreaterThan(0);
  expect(screen.queryByRole("button", {name:"确认执行"})).toBeNull();
  expect(screen.queryByRole("button", {name:"用已有内容回答"})).toBeNull();
  expect(screen.queryByRole("button", {name:"取消"})).toBeNull();
  rerender(<ExecutionTraceCard trace={saved} {...actions} active={false} busy={false}/>);
  expect(screen.getByRole("button", {name:"确认执行"}).hasAttribute("disabled")).toBe(false);
  rerender(<ExecutionTraceCard trace={pending} {...actions} active={false} busy={false}/>);
  expect(screen.getByText(/缺少可用的审批编号/)).toBeTruthy();
  expect(screen.queryByRole("button", {name:"确认执行"})).toBeNull();
});
