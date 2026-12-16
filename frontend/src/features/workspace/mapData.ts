import { terms } from "./topics";

export type SourceKind = "memory" | "document" | "episode";
export type TopicKind =
  "space" | "person" | "project" | "tag" | "topic" | "date" | "amount" | "entity" | "word";
export type Link = {
  label: string;
  kind: TopicKind;
  relation: string;
  space_id?: string | null;
  inferred?: boolean;
};
export type MapSource = {
  id: string;
  kind: SourceKind;
  title: string;
  preview: string;
  revision: number;
  updated_at: string;
  message_id?: string | null;
  conversation_id?: string | null;
  links: Link[];
};
export type Similar = { left: string; right: string; score: number };
export type Projection = {
  counts: Record<SourceKind, number>;
  sources: MapSource[];
  similar: Similar[];
  limited: boolean;
  window: number;
  memory_enabled: boolean;
};
export type Topic = {
  id: string;
  label: string;
  kind: TopicKind;
  score: number;
  connections: Map<string, Link>;
};
export type TopicIndex = ReturnType<typeof indexMap>;
export type NodeKind = TopicKind | SourceKind;
export type MapPoint = { id: string; label: string; kind: NodeKind; weight: number; count: number };
export type MapLine = { from: string; to: string; label: string; inferred?: boolean };
export const names: Record<NodeKind, string> = {
  document: "文档",
  memory: "记忆",
  episode: "片段",
  space: "空间",
  person: "人物",
  project: "项目",
  tag: "标签",
  topic: "类别",
  date: "日期",
  amount: "金额",
  entity: "信息",
  word: "主题",
};
export const hues: Record<NodeKind, string> = {
  space: "iris",
  project: "iris",
  person: "rose",
  entity: "rose",
  amount: "amber",
  date: "amber",
  document: "blue",
  memory: "teal",
  episode: "green",
  topic: "blue",
  tag: "teal",
  word: "slate",
};
const weight: Record<TopicKind, number> = {
  space: 3,
  project: 2.8,
  person: 2.5,
  tag: 2.3,
  entity: 2,
  date: 1.8,
  amount: 1.7,
  topic: 1.6,
  word: 1,
};
const stop = new Set(
  "一些 个人 有关 哪些 记住 确认 希望 这个 团队 喜欢 包括 主要 正式 最后 做好 记录 之后 作为 先后 需要 同时 回复 提问 时间 相关 已经 一起 目前 资料 原文 项目 对话 标题 会议 确定 负责 负责人的 说明 之后 其中 现在 相关 明确 这个 还是 改成 改为 发布 选择 使用 记得 所以 更改 作为 以及 就是 如何 对于 还是 提供 什么时候 帮我 位置 可能 问答 name how why what who when you can will".split(
    " ",
  ),
);

const keyOf = (label: string) => label.normalize("NFKC").toLowerCase().trim().replace(/\s+/g, " ");
const sourceKey = (id: string) => "s-" + id;
export const sourceId = (key: string) => (key.startsWith("s-") ? key.slice(2) : "");
export const sourcePoint = (id: string) => sourceKey(id);

/** Weighted TextRank over topics co-occurring in one visible source. Idle client only,
 * no remote segmentation, no stored copy. Membership is distinct from a mention. */
export function indexMap(data: Projection) {
  const nodes = new Map<string, Topic>();
  const perSource = new Map<string, Topic[]>();
  const bySource = new Map(data.sources.map((s) => [s.id, s]));
  const neighbours = new Map<string, Map<string, number>>();
  const tally = new Map<string, number>();
  const labels = new Map<string, string>();
  const words = data.sources.map((source) => {
    const unique = new Set<string>();
    for (const text of [source.kind === "memory" ? "" : source.title, source.preview]) {
      for (const word of terms(text)) {
        const key = keyOf(word);
        if (stop.has(key) || unique.has(key)) continue;
        unique.add(key);
        labels.set(key, labels.get(key) ?? word);
        tally.set(key, (tally.get(key) || 0) + 1);
        if (unique.size >= 36) break;
      }
    }
    return [...unique];
  });
  for (const [i, source] of data.sources.entries()) {
    const known = new Set(source.links.map((item) => keyOf(item.label)));
    const candidates = words[i]
      .filter((key) => ![...known].some((s) => s.includes(key)))
      .sort((a, b) => (tally.get(b) ?? 0) - (tally.get(a) ?? 0));
    const extra = candidates
      .filter((t) => source.kind !== "memory" || source.links.length <= 1 || (tally.get(t) ?? 0) > 1)
      .slice(0, source.kind === "memory" ? 2 : 6)
      .map<Link>((key) => ({ kind: "word", label: labels.get(key)!, relation: "原文提及" }));
    const associated: Topic[] = [];
    for (const link of [...source.links, ...extra]) {
      const id = link.space_id ? "p-" + link.space_id : "t-" + keyOf(link.label);
      const node: Topic = nodes.get(id) ?? {
        id,
        label: link.label,
        kind: link.kind,
        score: 0,
        connections: new Map(),
      };
      if (node.connections.has(source.id)) continue;
      if (weight[link.kind] > weight[node.kind]) node.kind = link.kind;
      node.connections.set(source.id, link);
      nodes.set(id, node);
      associated.push(node);
    }
    perSource.set(source.id, associated);
    for (const from of associated) {
      const links = neighbours.get(from.id) ?? new Map<string, number>();
      for (const to of associated) {
        if (to !== from) links.set(to.id, (links.get(to.id) ?? 0) + 1 / associated.length);
      }
      neighbours.set(from.id, links);
    }
  }
  const all = [...nodes.values()];
  const out = new Map([...neighbours].map(([id, adj]) => [id, [...adj.values()].reduce((a, b) => a + b, 0)]));
  let ranks = new Map(all.map((n) => [n.id, 1]));
  for (let pass = 0; pass < 15; pass++) {
    const next = new Map<string, number>();
    for (const node of all) {
      let score = 0;
      neighbours.get(node.id)?.forEach((amount, from) => {
        score += (amount * (ranks.get(from) ?? 1)) / (out.get(from) || 1);
      });
      next.set(node.id, 0.15 + 0.85 * score);
    }
    ranks = next;
  }
  for (const node of all) {
    node.score =
      (1 + Math.log1p(node.connections.size)) * weight[node.kind] * (1 + Math.log1p(ranks.get(node.id) ?? 0));
  }
  all.sort((a, b) => b.score - a.score || a.label.localeCompare(b.label, "zh-CN"));
  for (const list of perSource.values()) list.sort((a, b) => b.score - a.score);
  return { all, nodes, perSource, bySource, data };
}

export function related(index: TopicIndex, key: string, showSimilar = true) {
  const source = sourceId(key);
  const selected = index.nodes.get(key);
  if (selected) return index.data.sources.filter((s) => selected.connections.has(s.id));
  if (!source) return index.data.sources;
  const ids = new Set([source]);
  for (const term of index.perSource.get(source) ?? []) {
    if (term.kind !== "space") term.connections.forEach((_, id) => ids.add(id));
  }
  if (showSimilar)
    for (const { left, right } of index.data.similar) {
      if (left === source) ids.add(right);
      if (right === source) ids.add(left);
    }
  return [...ids].map((id) => index.bySource.get(id)).filter((s): s is MapSource => !!s);
}

export function neighbourhood(
  index: TopicIndex,
  key: string,
  showSimilar: boolean,
  compact: boolean,
  page = 0,
) {
  const points = new Map<string, MapPoint>();
  const lines: MapLine[] = [];
  const selected = index.nodes.get(key);
  const primary = sourceId(key);
  let candidates = related(index, key, showSimilar);
  const quota = compact ? 5 : 9;
  // Keep small projects visible in the overview even when the newest ten
  // sources all came from a single space.
  if (!key && candidates.length > quota) {
    const representatives = index.all
      .filter((n) => n.kind === "space" || n.kind === "project")
      .map((t) => index.bySource.get(t.connections.keys().next().value ?? ""))
      .filter((s): s is MapSource => !!s);
    candidates = [...new Set([...representatives, ...candidates])];
  }
  // The selected source remains on each page. The other sources only appear once.
  const pinned = primary ? 1 : 0;
  const capacity = quota - pinned;
  const pages = Math.max(1, Math.ceil((candidates.length - pinned) / capacity));
  const current = Math.max(0, Math.min(page, pages - 1));
  const offset = pinned + current * capacity;
  const actual = [...candidates.slice(0, pinned), ...candidates.slice(offset, offset + capacity)];
  function add(t: Topic) {
    points.set(t.id, {
      id: t.id,
      kind: t.kind,
      label: t.label,
      count: t.connections.size,
      weight: t.id === key ? 1 : Math.min(1, 0.78 * (t.score / (index.all[0]?.score || 1))),
    });
  }
  if (selected) add(selected);
  for (const source of actual) {
    const id = sourceKey(source.id);
    points.set(id, {
      id,
      kind: source.kind,
      label: source.title,
      weight: source.id === primary ? 1 : 0.35,
      count: 1,
    });
  }
  const max = compact ? 13 : 23;
  for (let pass = 0; pass < 4 && points.size < max; pass++) {
    for (const source of actual) {
      const topics = (index.perSource.get(source.id) ?? []).filter(
        (t) => !(source.kind === "memory" && t.kind === "topic" && t.label === source.title && t.id !== key),
      );
      const term = topics[pass];
      if (term && points.size < max) add(term);
    }
  }
  for (const source of actual) {
    const from = sourceKey(source.id);
    for (const term of index.perSource.get(source.id) ?? []) {
      if (!points.has(term.id)) continue;
      const link = term.connections.get(source.id)!;
      lines.push({ from, to: term.id, label: link.relation, inferred: link.inferred });
    }
  }
  if (showSimilar)
    for (const edge of index.data.similar) {
      const from = sourceKey(edge.left),
        to = sourceKey(edge.right);
      if (points.has(from) && points.has(to))
        lines.push({ from, to, label: `语义相似 ${Math.round(edge.score * 100)}%`, inferred: true });
    }
  return {
    points: [...points.values()],
    lines,
    shown: actual.length,
    paging: { current, pages, total: candidates.length },
  };
}
