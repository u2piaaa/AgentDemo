import { it, expect } from "vitest";
import { terms, groupUpdates } from "./topics";
import type { Item } from "./types";

it("keeps negated preferences intact and excludes identifiers, markup and links", () => {
  const words = terms(
    "我喜欢喝燕麦拿铁，不加糖不加冰，不喝酒，不要香菜。Paper https://host.org/Hidden hello@example.org Token456",
  );
  expect(words).toContain("不加糖");
  expect(words).toContain("不加冰");
  expect(words).toContain("不喝酒");
  expect(words).toContain("不要香菜");
  expect(words).not.toContain("加糖");
  expect(words).not.toContain("喝酒");
  expect(words).toContain("Paper");
  expect(words.join(" ")).not.toMatch(/token|hidden|host|example|hello/iu);
});

it("keeps distinct calendar days and incoming recency order", () => {
  const result = groupUpdates(
    ["2030-03-02T23:23:01", "2030-03-02T13:10:01", "2029-03-02T10:10:00"].map(
      (updated_at, i) => ({ id: String(i), updated_at }) as Item,
    ),
  );
  expect(result.map(([, values]) => values.map((v) => v.id))).toEqual([["0", "1"], ["2"]]);
});
