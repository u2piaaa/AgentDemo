import type { Item } from "./types";

type Sample = Pick<Item, "id" | "title" | "tags" | "preview">;
export type Topic = { label: string; count: number; emphasis: number };

const common = new Set(
  (
    "the this that and for from your are has with have only use our but was which text markdown docx json txt pdf " +
    "一个 我们 你们 他们 这个 这些 这次 本次 以及 目前 不是 没有 什么 怎样 可以 如何 是否 " +
    "问题 回答 已经 自己 还有 进行 来自 相关 需要 分别 自动 保存 用户 请问 文档 笔记 内容 资料"
  ).split(" "),
);
const segmenter =
  typeof Intl.Segmenter === "function" ? new Intl.Segmenter("zh-CN", { granularity: "word" }) : null;

function terms(text: string): string[] {
  const cleaned = text
    .replace(/(?:https?:\/\/|www\.)\S+|[\w.+-]+@[\w.-]+|`{1,3}[^`]*`{1,3}/giu, " ")
    .replace(/\d+\s*[家个条份名项位](?=\p{Script=Han})/gu, " ")
    .replace(/[a-zA-Z_-]*\d[\da-zA-Z_-]*/gu, " ");
  const words = segmenter
    ? [...segmenter.segment(cleaned)].filter((s) => s.isWordLike).map((s) => s.segment)
    : (cleaned.match(/[\p{L}]{2,18}/gu) ?? []);
  return words.filter(
    (word) =>
      /^[\p{L}]{2,16}$/u.test(word) &&
      (word.length > 2 ||
        /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]/u.test(word)) &&
      !common.has(word.toLowerCase()),
  );
}

/** Count each source only once. Only the visible preview data is used. */
export function sampleTopics(items: Sample[], matched: string[]): Topic[] {
  const counts = new Map<string, { label: string; count: number; inHeading: number }>();
  const excluded = new Set(matched.map((x) => x.toLowerCase()));
  for (const item of items) {
    const seen = new Set<string>();
    for (const [text, heading] of [
      [item.title + " " + item.tags.join(" "), true],
      [item.preview, false],
    ] as const) {
      for (const term of terms(text)) {
        const key = term.toLowerCase();
        if (excluded.has(key) || seen.has(key)) continue;
        seen.add(key);
        const entry = counts.get(key) ?? { label: term, count: 0, inHeading: 0 };
        entry.count++;
        if (heading) entry.inHeading++;
        counts.set(key, entry);
      }
    }
  }
  const ranked = [...counts.values()]
    .sort((a, b) => b.count - a.count || b.inHeading - a.inHeading)
    .slice(0, Math.min(16, 6 + items.length * 2));
  return ranked.map(({ label, count }) => ({
    label,
    count,
    emphasis: count === 1 ? 0 : Math.max(1, Math.round((3 * count) / ranked[0].count)),
  }));
}

export function groupUpdates(items: Item[]) {
  const groups = new Map<string, Item[]>();
  const formatter = new Intl.DateTimeFormat("zh-CN", { day: "numeric", month: "long", year: "numeric" });
  for (const item of items) {
    const label = formatter.format(new Date(item.updated_at));
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label)!.push(item);
  }
  return [...groups];
}
