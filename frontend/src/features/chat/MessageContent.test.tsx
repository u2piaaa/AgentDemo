// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { CopyButton, MessageContent } from "./MessageContent";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("answer rendering", () => {
  it("renders headings, lists, code and GFM tables as semantic content", () => {
    const { container } = render(<MessageContent text={'## Summary\n\n- First point\n- Second point\n\n| Name | Value |\n| --- | --- |\n| A | 1 |\n\n```ts\nconst n = 1;\n```'} />);
    expect(screen.getByRole("heading", { name: "Summary" })).toBeTruthy();
    expect(container.querySelectorAll("li")).toHaveLength(2);
    expect(screen.getByRole("table").textContent).toContain("NameValueA1");
    expect(container.querySelector("pre")?.textContent).toContain("const n = 1;");
  });

  it("disallows active HTML, executable links and remote image requests", () => {
    const { container } = render(<MessageContent text={'<script>alert(1)</script>\n\n<img src="https://tracker.example/pixel">\n\n[unsafe](javascript:alert%281%29)\n\n[data](data:text/html,test)\n\n![pixel](https://tracker.example/pixel)\n\n[Source](https://example.com/source)'} />);
    expect(container.querySelector("script, img, iframe")).toBeNull();
    const links = container.querySelectorAll("a");
    expect(links).toHaveLength(1);
    expect(links[0].href).toBe("https://example.com/source");
    expect(links[0].rel).toContain("noopener");
    expect(screen.getByText("[图片 · pixel]")).toBeTruthy();
  });

  it("copies the original code, not its rendered toolbar", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
    render(<MessageContent text={'```js\nconsole.log("hello");\n```'} />);
    fireEvent.click(screen.getByRole("button", { name: "复制代码" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith('console.log("hello");\n'));
    expect(screen.getByRole("status").textContent).toBe("已复制");
  });

  it("provides a useful recovery message when clipboard permission is denied", async () => {
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: vi.fn().mockRejectedValue(new Error("denied")) } });
    render(<CopyButton text="answer" />);
    fireEvent.click(screen.getByRole("button", { name: "复制回答" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("请手动选择文字"));
  });
});

it("links available citation numbers only in prose and leaves Markdown code and links intact", () => {
  const show=vi.fn();
  const text="**Facts [1]** and [2] and [9].\n\n`code [1]`\n\n> source [2]\n\n[external [2]](https://example.org/)\n\n```py\ndata[1]\n```";
  const {container}=render(<MessageContent text={text} sources={{titles:new Map([[1,"Library"],[2,"Notes"]]),show}} />);
  expect(container.querySelectorAll(".inline-source")).toHaveLength(2);
  expect(container.querySelector(".missing-source")?.textContent).toBe("[9]无对应资料");
  expect(container.querySelector("pre")?.textContent).toContain("data[1]");
  expect(container.querySelector("a button, blockquote button")).toBeNull();
  fireEvent.click(screen.getByRole("button",{name:"查看资料 2，Notes"}));
  expect(show).toHaveBeenCalledWith(2);
});

it("keeps web references and local citations separate and cannot turn missing IDs into links", () => {
  const show=vi.fn(), web=vi.fn();
  const {container}=render(<MessageContent text={"Local [1] Web [W1], [W3]. Code `[W1]`."} sources={{
    titles:new Map([[1,"Notes"]]),show,web:{ titles:new Map([["W1","Report"]]), show:web },
  }} />);
  expect(container.querySelectorAll(".inline-source")).toHaveLength(2);
  expect(container.querySelector(".missing-source")?.textContent).toBe("[W3]无对应网页");
  fireEvent.click(screen.getByRole("button",{name:"查看网页来源 W1，Report"}));
  expect(web).toHaveBeenCalledWith("W1");
  expect(show).not.toHaveBeenCalled();
});
