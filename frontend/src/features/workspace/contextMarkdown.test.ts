import { expect, it } from "vitest";
import { contextMarkdown } from "./contextMarkdown";
it("keeps excerpts and titles literal, preserves order and supports hiding titles", () => {
  const a = {
    title: "![](https://example.test/name)",
    version: 3,
    passage: 2,
    opening: false,
    content: "first\n~~~\n![image](https://example.test/t)\n~~~~",
  };
  const b = { ...a, title: "Notes", passage: 1, opening: true, content: "next" };
  const text = contextMarkdown([a, b], true);
  expect(text).toContain("资料 1 · v3 · 第 2 段 · 关键词匹配");
  expect(text).toContain("~~~~~text\n" + a.title + "\n\n" + a.content + "\n~~~~~\n");
  expect(text).toContain("资料 2 · v3 · 第 1 段 · 开头摘录");
  expect(contextMarkdown([a, b], false)).not.toContain(a.title);
  expect(contextMarkdown([a, b], false)).not.toContain(b.title);
});
