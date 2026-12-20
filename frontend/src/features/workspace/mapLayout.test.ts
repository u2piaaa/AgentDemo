import { expect, it } from "vitest";
import type { Topic } from "./mapData";
import { cloudLayout } from "./mapLayout";

const names = [
  "星栈家族", "House Frostmarsh", "锦屿家族", "雾纹岸的升潮家族", "House Cloudgift", "松烟",
  "弦露家族", "斜日岭", "House Silverdew", "飞帆", "House Rainbell", "星露家族",
  "白潮河", "风帆堡", "弯角家族", "春雷谷", "清雁", "木萤",
];
const topics: Topic[] = names.map((label, i) => ({
  id: String(i), label, kind: "word", score: Math.sqrt(100 - 5 * i), connections: new Map(),
}));
const clues = ["银羽双尾鹤", "黑底白鹭", "月牙和蓝鹦鹉", "金叶高塔"];

it.each([
  { width: 720, height: 330, keep: 13, indices: [0, 1, 2, 3], count: 2 },
  { width: 720, height: 340, keep: 13, indices: [0, 1, 2, 3], count: 3 },
  { width: 720, height: 350, keep: 14, indices: [0, 3, 5, 10], count: 3 },
  { width: 720, height: 420, keep: 16, indices: [0, 1, 2, 3], count: 0 },
  { width: 320, height: 340, keep: 7, indices: [0, 1], count: 1 },
])("keeps $count ranked clues at $width × $height without shrinking priority names or targets", ({
  width, height, keep, indices, count,
}) => {
  const captions = new Map(indices.map((i, rank) => [topics[i].id, { label: "家徽", text: clues[rank] }]));
  const plain = cloudLayout(topics, width, height, keep);
  const words = cloudLayout(topics, width, height, keep, captions);
  expect(words.filter(w => w.caption).map(w => w.topic.id)).toEqual(indices.slice(0, count).map(String));
  expect(words.slice(0, keep).map(w => w.topic)).toEqual(topics.slice(0, keep));
  for (const [i, word] of words.entries()) {
    if (i < keep) {
      expect(word.label).toBe(plain[i].label);
      expect(word.font).toBeGreaterThanOrEqual(plain[i].font);
      expect(word.w).toBeGreaterThanOrEqual(plain[i].w);
      expect(word.h).toBeGreaterThanOrEqual(plain[i].h);
    }
    expect(Math.min(word.x, width - word.x)).toBeGreaterThanOrEqual(word.w / 2 + 6);
    expect(Math.min(word.y, height - word.y)).toBeGreaterThanOrEqual(word.h / 2 + 4);
    const gap = width < 480 ? 4 : 6;
    expect(words.slice(0, i).every(other =>
      Math.abs(other.x - word.x) >= (other.w + word.w) / 2 + gap ||
      Math.abs(other.y - word.y) >= (other.h + word.h) / 2 + gap,
    )).toBe(true);
  }
  if (!count) expect(words).toEqual(plain);
});

it("leaves an ordinary cloud unchanged for empty or unrelated captions", () => {
  const plain = cloudLayout(topics, 640, 380);
  expect(cloudLayout(topics, 640, 380, 0, new Map())).toEqual(plain);
  const unrelated = new Map([["outside", { label: "驻地", text: "绒叶湾" }]]);
  expect(cloudLayout(topics, 640, 380, 0, unrelated)).toEqual(plain);
});
