// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { McpServices, ToolCatalog } from "./ToolCatalog";
import * as api from "../../api";
import type { McpServer, ToolManifest } from "../../types";

vi.mock("../../api", () => ({
  getMcpServers: vi.fn(), getTools: vi.fn(), getMcpResources: vi.fn(),
  getMcpPrompts: vi.fn(), refreshMcpServers: vi.fn(),
}));

const server: McpServer = {
  name: "alpha", transport: "http", status: "ready",
  tool_count: 4, resource_count: 3, prompt_count: 1,
  registered_tool_count: 2, discovery_ms: 81, discovered: true,
};
const tool: ToolManifest = {
  name: "mcp.alpha.note", server_name: "alpha", description: "Read a note",
  permission: "network", provider: "mcp_server", transport: "http",
  requires_confirmation: true, enabled: true, parameters: {}, timeout_seconds: 10, output_strategy: {},
};

beforeEach(() => {
  vi.mocked(api.getMcpServers).mockResolvedValue([server, { ...server, name: "beta", status: "disabled" }]);
  vi.mocked(api.getTools).mockResolvedValue([tool]);
  vi.mocked(api.refreshMcpServers).mockResolvedValue([server]);
  vi.mocked(api.getMcpResources).mockResolvedValue([{ server_name: "alpha", uri: "ref://guide" }]);
  vi.mocked(api.getMcpPrompts).mockResolvedValue([{
    server_name: "alpha", name: "translate", arguments: [{ name: "language", required: true }],
  }]);
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("labels server search without mounting desktop discovery controls", () => {
  const search = { ...tool, name: "web_search", server_name: null, provider: "local_plugin" };
  render(<ToolCatalog tools={[search]} onTools={vi.fn()} server />);
  expect(screen.getByText("服务器")).toBeTruthy();
  expect(screen.queryByText("本机")).toBeNull();
  expect(screen.queryByText("MCP 服务")).toBeNull();
  expect(api.getMcpServers).not.toHaveBeenCalled();
});

it("loads metadata only, refreshes one service and reads catalogs on request", async () => {
  render(<McpServices/>);
  const alpha = within(await screen.findByRole("article", { name: "alpha" }));
  expect(alpha.getByText("2 个工具")).toBeTruthy();
  expect(alpha.getByText("发现耗时 81 ms")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "刷新服务 beta" })).toBeNull();
  expect(api.getMcpPrompts).not.toHaveBeenCalled();
  expect(api.getMcpResources).not.toHaveBeenCalled();
  fireEvent.click(alpha.getByRole("button", { name: "刷新服务 alpha" }));
  await waitFor(() => expect(api.getMcpServers).toHaveBeenCalledTimes(2));
  expect(api.refreshMcpServers).toHaveBeenCalledWith("alpha");
  fireEvent.click(alpha.getByRole("button", { name: "资源目录" }));
  expect(await screen.findByText("@resource(alpha) <ref://guide>")).toBeTruthy();
  expect(api.getMcpResources).toHaveBeenCalledWith("alpha");
  fireEvent.click(alpha.getByRole("button", { name: "提示词目录" }));
  expect(await screen.findByText(/需要额外参数/)).toBeTruthy();
  expect(screen.queryByText(/ref:\/\/guide/)).toBeNull();
});

it("narrows large tool lists by type, name, and confirmation policy", async () => {
  const local = { ...tool, name: "local.note", server_name: null, requires_confirmation: false };
  render(<ToolCatalog onTools={vi.fn()} tools={[tool, local]}/>);
  await screen.findByText("alpha");
  fireEvent.click(screen.getByText("只看需确认的工具"));
  expect(screen.queryByText("local.note")).toBeNull();
  expect(screen.getByText("mcp.alpha.note")).toBeTruthy();
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "other" } });
  expect(screen.getByText("没有符合条件的工具。")).toBeTruthy();
});

it("keeps a directory opened after refresh when the updated discovery timestamp arrives later", async () => {
  let publish!: (items: McpServer[]) => void;
  const delayedStatus = new Promise<McpServer[]>(resolve => { publish = resolve; });
  const next = { ...server, last_checked_at: "2026-12-16T12:11:12Z", discovery_ms: 42 };
  vi.mocked(api.getMcpServers)
    .mockResolvedValueOnce([{ ...server, last_checked_at: "2026-12-16T12:10:00Z" }])
    .mockReturnValueOnce(delayedStatus);
  vi.mocked(api.refreshMcpServers).mockResolvedValueOnce([next]);
  render(<McpServices/>);
  fireEvent.click(await screen.findByRole("button", { name: "刷新服务 alpha" }));
  await waitFor(() => expect(api.getMcpServers).toHaveBeenCalledTimes(2));
  const open = screen.getByRole("button", { name: "资源目录" });
  fireEvent.click(open);
  const resource = await screen.findByText("@resource(alpha) <ref://guide>");
  publish([next]);
  await screen.findByText("发现耗时 42 ms");
  expect(resource.isConnected).toBe(true);
  expect(open.getAttribute("aria-pressed")).toBe("true");
  expect(api.getMcpResources).toHaveBeenCalledTimes(1);
});

it("invalidates just the requested service and never fetches directory contents on a poll", async () => {
  const other = { ...server, name: "beta" };
  vi.mocked(api.getMcpServers).mockResolvedValue([server, other]);
  vi.mocked(api.getMcpResources).mockImplementation(async name => [
    { server_name: name!, uri: "ref://docs" },
  ]);
  let finish!: (items: McpServer[]) => void;
  vi.mocked(api.refreshMcpServers).mockReturnValueOnce(new Promise(resolve => { finish = resolve; }));
  render(<McpServices/>);
  const alpha = within(await screen.findByRole("article", {name: "alpha"}));
  const beta = within(screen.getByRole("article", {name: "beta"}));
  for (const section of [alpha, beta]) fireEvent.click(section.getByRole("button", {name: "资源目录"}));
  await screen.findByText("@resource(alpha) <ref://docs>");
  const second = await screen.findByText("@resource(beta) <ref://docs>");
  fireEvent.click(alpha.getByRole("button", {name: "刷新服务 alpha"}));
  expect(alpha.queryByText(/ref:\/\/docs/)).toBeNull();
  expect(alpha.getByRole("button", {name: "资源目录"}).hasAttribute("disabled")).toBe(true);
  expect(beta.getByRole("button", {name: "提示词目录"}).hasAttribute("disabled")).toBe(false);
  finish([server, other]);
  await waitFor(() => expect(api.getMcpServers).toHaveBeenCalledTimes(2));
  expect(second.isConnected).toBe(true);
  expect(alpha.queryByText(/ref:\/\/docs/)).toBeNull();
  expect(alpha.getByRole("button", {name: "资源目录"}).hasAttribute("disabled")).toBe(false);
  expect(api.getMcpResources).toHaveBeenCalledTimes(2);
  expect(api.getMcpPrompts).not.toHaveBeenCalled();
});
