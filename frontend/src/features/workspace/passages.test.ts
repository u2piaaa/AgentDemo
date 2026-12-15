import { expect, it } from "vitest";
import { citationRange, findMatches, maxMatches } from "./passages";

it("maps Unicode code point ranges from the backend without cutting surrogate pairs", () => {
  const text = "🌂读📄本a";
  expect(citationRange(text, 1, 3)).toEqual({ start: 2, end: 5 });
  expect(citationRange(text, 1, 20)).toBeUndefined();
  expect(citationRange(text, 0, 0)).toBeUndefined();
  expect(citationRange(text)).toBeUndefined();
});
it("searches literal text with no regex operators and keeps original offsets", () => {
  const needle = "^.+?[]{}()|*\\" + "$";
  expect(findMatches(needle + "x", needle)).toEqual([{ start: 0, end: needle.length }]);
  expect(findMatches("🪁ValueVALUE", " value ")).toEqual([
    { start: 2, end: 7 },
    { start: 7, end: 12 },
  ]);
  expect(findMatches("x", " ")).toEqual([]);
  expect(findMatches("字".repeat(50000), "字")).toHaveLength(maxMatches + 1);
});
