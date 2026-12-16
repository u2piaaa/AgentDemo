import type { Item } from "./types";

const common = new Set(
  (
    "the this that and for from your are has with have only use our but was which text markdown docx json txt pdf " +
    "一个 我们 你们 他们 这个 这些 这次 本次 以及 目前 不是 没有 什么 怎样 可以 如何 是否 " +
    "问题 回答 已经 自己 还有 进行 来自 相关 需要 分别 自动 保存 用户 请问 文档 笔记 内容 资料"
  ).split(" "),
);
const segmenter =
  typeof Intl.Segmenter === "function" ? new Intl.Segmenter("zh-CN", { granularity: "word" }) : null;

export function terms(text: string): string[] {
  const negative: string[] = [];
  const cleaned = text
    .replace(/(?:https?:\/\/|www\.)\S+|[\w.+-]+@[\w.-]+|`{1,3}[^`]*`{1,3}/giu, " ")
    .replace(/\d+\s*[家个条份名项位](?=\p{Script=Han})/gu, " ")
    .replace(/[a-zA-Z_-]*\d[\da-zA-Z_-]*/gu, " ")
    // Keep short negated preferences intact. ICU splits "不加糖" into
    // "不" and "加糖", reversing its meaning after the length filter.
    .replace(
      /(?:不再|不能|不要|不想|不爱|不喜欢|不|从不|讨厌|避免)(?:加|放|喝|吃|用|选|带|含|要)?(?:(?!不|的|和|或|也)\p{Script=Han}){1,7}(?=[的和或也不]|[^\p{Script=Han}]|$)/gu,
      (phrase) => {
        negative.push(phrase);
        return " ";
      },
    );
  const words = segmenter
    ? [...segmenter.segment(cleaned)].filter((s) => s.isWordLike).map((s) => s.segment)
    : (cleaned.match(/[\p{L}]{2,18}/gu) ?? []);
  return [...negative, ...words].filter(
    (word) =>
      /^[\p{L}]{2,16}$/u.test(word) &&
      (word.length > 2 ||
        /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]/u.test(word)) &&
      !common.has(word.toLowerCase()),
  );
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
