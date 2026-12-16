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
