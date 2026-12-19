import { expect, it } from "vitest";
import { locatePhrase } from "./ComparisonSpot";

it("keeps an exact bounded source slice including whole emoji, combining marks and supplementary ideographs", () => {
  const before = "👩🏾‍🚀e\u0301".repeat(30);
  const after = "微光".repeat(90);
  const original = before + "𠀀夜航线" + after;
  const spot = locatePhrase(original, "𠀀夜航线在哪里")!;
  expect(spot.highlight).toBe("𠀀夜航线");
  expect(spot.before).toBe("👩🏾‍🚀e\u0301".repeat(15));
  const visible = spot.before + spot.highlight + spot.after;
  expect(original).toContain(visible);
  expect(Array.from(new Intl.Segmenter().segment(visible)).length).toBeLessThanOrEqual(104);
  expect(spot.clippedLeft && spot.clippedRight).toBe(true);
});

it("matches words without changing original casing or matching a substring of an unrelated word", () => {
  const hit = locatePhrase("Nothing found. Log of the Amber Lantern at dusk.", "Where was the amber lantern?")!;
  expect(hit.highlight).toBe("the Amber Lantern");
  expect(hit.before.trim()).toBe("Log of");
  expect(hit.after).toBe(" at dusk.");
  expect(locatePhrase("The compact unit is ready.", "Where is the pact?")).toBeUndefined();
  expect(locatePhrase("她还在等。", "他在什么地方？")).toBeUndefined();
  expect(locatePhrase("The lantern was lit.", "何时点灯？")).toBeUndefined();
  expect(locatePhrase("星河。", " ")).toBeUndefined();
});

it("does not synthesize phrases across punctuation or relocate a repeated answer to the first short match", () => {
  const short = "有记录，但未检修。";
  const source = short.repeat(40) + "西侧记录了检修时间。另一份记录稍晚。";
  const hit = locatePhrase(source, "西侧记录了检修时间吗")!;
  expect(hit.highlight).toBe("西侧记录了检修时间");
  expect(hit.after).toBe("。");
  expect(hit.before).toBe("");
  expect(locatePhrase("早。晨。", "早晨")).toBeUndefined();
});
