// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import page from "../../guest.html?raw";
import { GuestApp } from "./GuestApp";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows a static loading status before guest scripts run and only the real app asks for a code", async () => {
  const html = new DOMParser().parseFromString(page, "text/html");
  expect(html.querySelector("style, [style], script:not([src])")).toBeNull();
  const resources = [...html.querySelectorAll("[src], [href]")].map(node => node.getAttribute("src") ?? node.getAttribute("href"));
  expect(new Set(resources)).toEqual(new Set(["/mark.svg", "/src/guest/main.tsx"]));
  const root = document.body.appendChild(html.getElementById("root")!);
  const loading = within(root);
  expect(loading.getByRole("heading", {level: 1, name: "正在载入访客空间"})).toBeTruthy();
  expect(loading.getByRole("status").textContent).toMatch(/网络较慢.*稍候.*同一地址.*刷新/);
  expect(root.querySelector("input, textarea, form, button, a")).toBeNull();

  const fetcher = vi.fn().mockResolvedValue(new Response("{}", {
    status: 401, headers: {"Content-Type": "application/json"},
  }));
  vi.stubGlobal("fetch", fetcher);
  render(<GuestApp/>, {container: root});
  expect(await screen.findByLabelText("安全码")).toBeTruthy();
  expect(screen.queryByText("正在载入访客空间")).toBeNull();
  expect(fetcher.mock.calls.map(([path]) => path)).toEqual(["/visit/state"]);
});
