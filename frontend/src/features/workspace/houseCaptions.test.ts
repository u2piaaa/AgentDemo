import { expect, it } from "vitest";
import { bodyCloud, houseClues, type BodyNode } from "./bodyLayout";

function shape(value: string, predicate: "家徽" | "驻地" | "族语" = "家徽") {
  const excerpt = "纹样手记。" + value;
  const evidence = { item_id: "22222222-2222-4222-8222-222222222222", title: "港城图谱", version: 1, start: 5,
    end: 5 + Array.from(excerpt).length, tags: [], excerpt };
  const node: BodyNode = { id: "house:白杉家族", kind: "house", label: "白杉家族",
    score: 0.8, mentions: 2, documents: 1, evidence: [evidence],
    house_facts: [{ value, predicate, alternatives: false, evidence }] };
  const caption = bodyCloud([node], "", 650, 400)[0].caption;
  expect(caption?.label).toBe(predicate);
  expect(houseClues(node)[0].readings[0].value).toBe(value);
  expect(houseClues(node)[0].readings[0].evidence).toBe(evidence);
  const hint = caption!.text;
  const raw = hint.replace(/^…|…$/g, "");
  expect(raw).not.toBe("");
  expect(value.includes(raw)).toBe(true);
  if (!hint.startsWith("…")) expect(value.startsWith(raw)).toBe(true);
  if (!hint.endsWith("…")) expect(value.endsWith(raw)).toBe(true);
  return hint;
}

it.each([
  ["a silver star on a pale blue background", "star"],
  ["a three-tailed copper fox on a white field", "fox"],
  ["a crowned green heron against white, over teal", "heron"],
  ["a golden wheel upon a field of snow", "wheel"],
  ["a small black gull on blue", "gull"],
  ["a rising sun on a crimson banner", "sun"],
  ["A bronze fish set on an indigo field", "fish"],
  ["a heron carrying a twig on a black field", "heron"],
  ["a crowned ram with copper horns upon red", "ram"],
  ["a double-headed crane flying over gold", "crane"],
  ["A grey hound on a white ground, above red", "hound"],
  ["a tall red lighthouse on gold", "lighthouse"],
  ["a sea eagle against a silver background", "eagle"],
  ["a fern on a moss-green field", "fern"],
  ["a flying heron on blue", "heron"],
  ["a flying heron carrying a bell on blue", "heron"],
  ["a copper horse running over a grassy plain", "horse"],
  ["an eagle standing on a wheel", "eagle"],
  ["a great silver ox breathing fire, white on black", "ox"],
  ["a scarlet poppy against a pearl field", "poppy"],
])("keeps a literal heraldic subject and marks omitted words in %s", (value, word) => {
  const hint = shape(value);
  expect(hint).toContain(word);
  expect(hint).toMatch(/…$/);
  expect(hint.length).toBeLessThanOrEqual(13);
  expect(hint).not.toMatch(/(on|a|an|the|,|with|set) …$/);
});

it.each([
  ["a bronze petal", "petal"],
  ["on a field of indigo, a white heron", "heron"],
  ["a gold field with a blue thistle", "thistle"],
  ["a field of blue bearing a silver bell", "bell"],
  ["a flaming star above two silver geese", "geese"],
  ["大海上浮现的一只双尾白鹭", "双尾白鹭"],
  ["暗红色原野上金黄色的振翅白鹭", "振翅白鹭"],
  ["湖绿色锦缎上的一只彩凤", "彩凤"],
])("keeps a trailing literal emblem, including inverted descriptions, in %s", (value, word) => {
  const hint = shape(value);
  expect(hint.endsWith(word)).toBe(true);
  expect(hint).not.toMatch(/^…(?:[的上]|一只)/);
  expect(hint.length).toBeLessThanOrEqual(/^[ -~]+$/.test(value) ? 13 : 8);
});

it("does not shorten brief marks or apply emblem order to seats and words", () => {
  expect(shape("a blue crown")).toBe("a blue crown");
  expect(shape("青色海浪")).toBe("青色海浪");
  expect(shape("Light against the wind", "族语")).toBe("Light…");
  expect(shape("Salt Bridge on the Coast", "驻地")).toBe("Salt Bridge…");
  expect(shape("岸边青色的船与🌅")).toBe("岸边青色的船与🌅");
  const emoji = "⚓️";
  expect(shape("记载着蓝色海湾" + emoji + "与海草")).toContain(emoji);
});
