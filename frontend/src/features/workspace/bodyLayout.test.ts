import { expect, it } from "vitest";
import {
  articleReadings, bodyCloud, bodyGraph, cloudMatches, filterProjection, rankNames, relationChoices,
  type BodyNode, type BodyProjection,
} from "./bodyLayout";

function sample(count: number): BodyProjection {
  const nodes = Array.from({ length: count }, (_, i) => ({
    id: String(i),
    kind: i % 2 ? "place" as const : "person" as const,
    label: i % 2 ? "微光织影台与浮岛的信标" + i : "Starweave-" + i,
    documents: 1,
    mentions: count - i,
    score: count - i,
    evidence: [],
  }));
  const edges = nodes.slice(1).map(({ id }, i) => ({
    left: "0", right: id, predicate: i % 2 ? "同段出现" : "造访",
    inferred: !!(i % 2), evidence: [], documents: 1,
  }));
  return { nodes, edges };
}

const articleTopics = ["器物", "文化", "史事", "人物", "领地", "族语", "家徽"] as const;
const reading = {
  item_id: "99999999-9999-9999-9999-999999999999", title: "月铃册", version: 5,
  excerpt: "帆🌙影", start: 42, end: 45, tags: ["泛舟录"],
};
const passages = articleTopics.map(topic => ({ topic, evidence: reading }));
const subject = (kind: BodyNode["kind"], id = kind + ":月铃") => ({
  ...sample(1).nodes[0], kind, id, label: "月铃", article_passages: passages,
});

it.each([
  ["house", "家徽 族语 领地 人物 史事 文化 器物"],
  ["place", "史事 文化 领地 人物 器物"],
  ["region", "史事 文化 领地 人物 器物"],
  ["person", "史事 人物 器物 领地 文化"],
  ["object", "人物 器物 史事 文化 领地"],
  ["event", "人物 领地 史事 文化 器物"],
] as const)("orders article leads for %s without depending on server order", (kind, ordered) => {
  expect(articleReadings(subject(kind)).map(row => row.topic)).toEqual(ordered.split(" "));
});

it("checks both entity type and id, retaining untyped legacy houses alone", () => {
  expect(articleReadings(subject("house", "ledger"))).toHaveLength(7);
  for (const kind of ["culture", "group", "topic"] as const) expect(articleReadings(subject(kind))).toEqual([]);
  for (const id of ["", "ledger", "house:月铃", "person:", "person:  ", "object:月铃"]) {
    expect(articleReadings(subject("person", id))).toEqual([]);
  }
  expect(articleReadings(subject("house", "event:月铃"))).toEqual([]);
  expect(articleReadings({ ...subject("event"), article_passages: passages.slice(-2) })).toEqual([]);
});

it("counts up to two readable passages per available topic after validation", () => {
  const evidence = [reading, { ...reading, version: 6 }, { ...reading, version: 7 }];
  const node = subject("object");
  node.article_passages = [
    { topic: "文化", evidence: { ...reading, end: reading.end + 1 } },
    { topic: "人物", evidence: { ...reading, version: 0 } },
    ...evidence.map(evidence => ({ topic: "人物" as const, evidence })),
    { topic: "器物", evidence: reading },
  ];
  expect(articleReadings(node)).toEqual([
    { topic: "人物", sources: evidence.slice(0, 2) }, { topic: "器物", sources: [reading] },
  ]);
});

it("distinguishes directed statements and nearby mentions, including incoming statements", () => {
  const data = sample(5);
  const only = filterProjection(data, "1", "person", "造访", true);
  expect(only.nodes.map(n => n.id)).toEqual(["1", "0"]);
  expect(only.edges).toEqual([data.edges[0]]);
  expect(filterProjection(data, "", "", "", true).edges).toEqual([data.edges[0], data.edges[2]]);
  expect(filterProjection(data, "0", "", "同段出现", false).edges).toEqual([data.edges[1], data.edges[3]]);
  expect(filterProjection(data, "", "place", "", false).nodes.map(n => n.id)).toEqual(["1", "3"]);
});

it("sizes cloud words by the displayed ranking even when raw mention counts differ", () => {
  const nodes = sample(2).nodes;
  Object.assign(nodes[0], { label: "雾港", score: 5, mentions: 91 });
  Object.assign(nodes[1], { label: "霞城", score: 15, mentions: 20 });
  const words = bodyCloud(nodes, "", 680, 430);
  expect(words.map(word => word.node.id)).toEqual(["1", "0"]);
  expect(words[0].font).toBeGreaterThan(words[1].font);
  expect(nodes[0].mentions).toBe(91);
});

it("groups people and objects by the statement's actual verb and ordered endpoint kinds", () => {
  const kinds: BodyNode["kind"][] = ["person", "house", "object", "group", "place", "region", "event"];
  const { nodes, edges } = sample(kinds.length);
  nodes.forEach((n, i) => { n.kind = kinds[i]; n.id = kinds[i]; });
  const rows = (left: string, right: string, predicates: string) => predicates.split(" ").map(predicate => ({
    ...edges[0], left, right, predicate, inferred: false,
  }));
  const people = [
    ...rows("person", "house", "出身于 隶属于 曾隶属于 当时隶属于 家族骑士 曾任家族骑士 加入 选择加入 任职于 曾任职于 时任族长 曾任族长"),
    ...rows("house", "person", "族长 现任族长"),
    ...rows("person", "house", "效忠 封臣 结盟 敌对"),
    ...rows("house", "person", "效忠 封臣 结盟 敌对"),
  ];
  const equipment = [
    ...rows("person", "object", "持有 使用过 曾手持 曾持有 交付 收到 获赠 赠出"),
    ...rows("house", "object", "持有 祖传器物 昔日祖传器物"),
    ...rows("group", "object", "持有"),
  ];
  const excluded = [
    ...rows("person", "house", "现任族长 族长 当时任职于 文中对译 见过"),
    ...rows("house", "person", "出身于 加入 隶属于 任职于 时任族长 曾任族长"),
    ...rows("person", "group", "隶属于 任职于 效忠"), ...rows("person", "place", "出身于"),
    ...rows("person", "object", "祖传器物 昔日祖传器物 文中对译 使用"), ...rows("house", "object", "家徽 交付"),
    ...rows("group", "object", "收到"), ...rows("object", "person", "持有 交付 曾持有"),
    ...rows("region", "event", "居民参与"), ...rows("event", "place", "发生于"),
    ...rows("person", "event", "参与"), ...rows("person", "region", "收到"),
    { ...equipment[0], inferred: true }, { ...people[0], inferred: true },
  ];
  const groups = relationChoices({ nodes, edges: [...people, ...equipment, ...excluded] }).groups;
  expect(groups.get("人物与家族")?.edges).toEqual(people);
  expect(groups.get("器物持有与使用")?.edges).toEqual(equipment);
  const partial = relationChoices({ nodes, edges: [...excluded, people[0], equipment[0], equipment.at(-1)!] });
  expect(partial.groups.has("人物与家族")).toBe(false);
  expect(partial.groups.has("器物持有与使用")).toBe(false);
});

it("keeps family care separate from regional events, beliefs and their origins", () => {
  const { nodes, edges } = sample(7);
  const kinds: BodyNode["kind"][] = ["person", "person", "place", "region", "event", "culture", "group"];
  nodes.forEach((n, i) => { n.kind = kinds[i]; });
  const rows = (left: string, right: string, words: string) => words.split(" ").map(predicate => ({
    ...edges[0], left, right, predicate, inferred: false,
  }));
  const family = rows("0", "1", "父亲 母亲 儿子 女儿 子女 配偶 兄弟 姐妹 收养 抚养");
  const areas = [
    ...rows("4", "2", "发生于"), ...rows("3", "4", "居民参与"), ...rows("5", "3", "起源于"),
    ...rows("3", "5", "主要信仰 居民信奉 居民曾信奉 多数居民信奉 多数居民曾信奉"),
  ];
  const rejected = [
    ...rows("0", "1", "效忠 会面 文中对译"), ...rows("6", "1", "收养"),
    ...rows("3", "4", "发生于"), ...rows("4", "3", "居民参与"), ...rows("3", "5", "起源于"),
    ...rows("5", "2", "居民信奉"), ...rows("1", "5", "信奉 主要信仰"),
    { ...areas[0], inferred: true }, { ...family[0], inferred: true },
  ];
  const result = relationChoices({ nodes, edges: [...family, ...areas, ...rejected] });
  expect(result.groups.get("亲属与抚养")?.edges).toEqual(family);
  expect(result.groups.get("地方史与人文")?.edges).toEqual(areas);
  const single = relationChoices({ nodes, edges: [...rejected, family[0], areas[0], ...rows("4", "3", "发生于")] });
  expect(single.groups.size).toBe(0);
});

it("promotes the exact result in both the word cloud and inspector", () => {
  const { nodes } = sample(90);
  nodes[89].exact = true;
  const shown = bodyCloud(nodes, "", 282, 398);
  expect(shown[0].node.id).toBe("89");
  expect([...nodes].sort(rankNames).slice(0, 2).map(n => n.id)).toEqual(["89", "0"]);
  expect(shown[0].font).toBeGreaterThanOrEqual(shown[1].font);
});

it("never hides an uncited, differently typed or unrelated cloud candidate, even if marked for context", () => {
  const q = "音笛家族";
  const excerpt = "远行者曾拜访音笛家族。";
  const evidence = [{ item_id: "log", title: "笛纹报", version: 1, start: 0, end: excerpt.length, excerpt, tags: [] }];
  const exact = { ...sample(1).nodes[0], kind: "house" as const, label: q, exact: true, evidence };
  const candidate = { ...exact, id: "c", exact: false, label: "拜访音笛家族", context_only: true };
  for (const target of [
    { ...exact, exact: false }, { ...exact, label: "白岸的音笛家族" }, { ...exact, evidence: [] },
    { ...exact, kind: "event" as const }, { ...exact, evidence: [{ ...evidence[0], excerpt: "另见前页" }] },
  ]) {
    expect(cloudMatches([target, candidate], q)).toEqual({ nodes: [target, candidate] });
  }
  const keep = [exact, { ...candidate, kind: "event" as const }, { ...candidate, evidence: [] },
    { ...candidate, context_only: false }, { ...candidate, label: "指向别处" },
    { ...candidate, evidence: [{ ...evidence[0], excerpt: "没有查找词" }] }];
  expect(cloudMatches([...keep, candidate], q)).toEqual({
    nodes: keep, fragments: { query: q, sources: [{ evidence: evidence[0], labels: [q] }] },
  });
});

it("requires a shorter cited house suffix with the supplied id in the same category results", () => {
  const label = "云棱家族";
  const excerpt = "来使将拜访云棱家族。";
  const evidence = [{ item_id: "s", title: "驿录", version: 2, start: 0, end: excerpt.length, excerpt, tags: [] }];
  const anchor = { ...sample(1).nodes[0], kind: "house" as const, id: "house:" + label, label, evidence };
  const piece = { ...anchor, id: "house:拜访云棱家族", label: "拜访云棱家族", context_only: true, context_for: anchor.id };
  for (const nodes of [
    [piece], [anchor, { ...piece, context_for: undefined }], [anchor, { ...piece, context_for: "house:云棱" }],
    [anchor, { ...piece, id: anchor.id }], [anchor, { ...piece, label }], [anchor, { ...piece, label: label + "访客" }],
    [anchor, { ...piece, context_only: false }], [anchor, { ...piece, evidence: [] }], [{ ...anchor, evidence: [] }, piece],
    [{ ...anchor, context_only: true }, piece], [{ ...anchor, kind: "person" as const }, piece],
    [{ ...anchor, label: "晴棱家族" }, piece], [anchor, { ...piece, kind: "topic" as const }],
  ]) {
    expect(cloudMatches(nodes, "", "house")).toEqual({ nodes });
  }
  const nodes = [piece, anchor];
  expect(cloudMatches(nodes, "")).toEqual({ nodes });
  expect(cloudMatches(nodes, "", "region")).toEqual({ nodes });
  expect(cloudMatches(nodes, label, "house")).toEqual({ nodes });
  expect(cloudMatches(nodes, "", "house").nodes).toEqual([anchor]);
});

it.each([[250, 360, 7], [330, 402, 7], [548, 480, 14], [722, 455, 16], [910, 500, 16]])(
  "keeps the first %i × %i display's leading %i names visible with mixed name lengths",
  (width, height, expected) => {
    const { nodes } = sample(90);
    nodes.forEach((n, i) => {
      n.label = i % 3 ? "House of the " + (i % 2 ? "Mariners" : "Fireflies") + i : "远航海鸥家族" + i;
      n.score = 450 / (20 + i);
    });
    const visible = bodyCloud(nodes, "", width, height);
    expect(visible.slice(0, expected).map(r => r.node.id)).toEqual(nodes.slice(0, expected).map(n => n.id));
    expect(visible.every(r => r.font >= 14)).toBe(true);
    disjoint(visible, width, height);
  },
);

it.each([[250, 360, 7, 1], [330, 402, 7, 2], [548, 480, 14, 4], [722, 455, 16, 4]])(
  "fits short house descriptions inside cloud targets at %i × %i without losing priority names",
  (width, height, keep, maxHints) => {
    const { nodes } = sample(90);
    nodes.forEach((n, i) => {
      n.kind = "house";
      n.label = i % 2 ? "House of the Brass Fennels " + i : "折光灯蕊家族" + i;
      const value = i % 2 ? "a bronze star above two moonlit cranes" : "一片蓝紫色花海上方的双尾银鹤";
      const excerpt = n.label + "的家徽是" + value + "。";
      n.house_facts = [{ predicate: "家徽", value, alternatives: false, evidence: {
        item_id: "11111111-1111-1111-1111-111111111111", title: "纹样录", version: 2,
        start: 0, end: excerpt.length, excerpt, tags: [],
      } }];
    });
    const visible = bodyCloud(nodes, "", width, height);
    expect(visible.slice(0, keep).map(w => w.node.id)).toEqual(nodes.slice(0, keep).map(n => n.id));
    expect(visible.every(w => w.font >= 14)).toBe(true);
    expect(visible[0].caption?.text).toMatch(/^….*双尾银鹤$/);
    expect(visible.filter(w => w.caption).length).toBeLessThanOrEqual(maxHints);
    disjoint(visible, width, height);
    const sparse = bodyCloud(nodes.slice(0, maxHints), "", width, height);
    expect(sparse[0].caption?.text).toMatch(/^….*双尾银鹤$/);
    if (maxHints > 1) expect(sparse[1].caption?.text).toMatch(/^….*cranes$/);
    disjoint(sparse, width, height);
  },
);

it("keeps standalone entities accessible and ignores missing endpoints", () => {
  const { nodes, edges } = sample(4);
  const view = filterProjection({ nodes: nodes.slice(0, 2), edges: [edges[2]] }, "", "", "", false);
  expect(view.edges).toEqual([]);
  expect(bodyGraph(view, "", undefined, 258, 380, 0).dots).toHaveLength(2);
  expect(bodyCloud(view.nodes, "", 258, 380)).toHaveLength(2);
  expect(bodyGraph({ nodes: [], edges: [] }, "", undefined, 320, 380, 0).dots).toEqual([]);
});

it.each([[709, 472, 3], [320, 380, 2], [240, 380, 2], [735, 460, 8]])(
  "exposes incoming arrows outside the selected halo and lower label at %i × %i", (width, height, count) => {
    const { nodes, edges } = sample(count + 1);
    const incoming = edges.map(e => ({ ...e, left: e.right, right: e.left, inferred: false, predicate: "宣战" }));
    const layout = bodyGraph({ nodes, edges: incoming }, "0", incoming[0], width, height, 0);
    expect(layout.links.length).toBeGreaterThanOrEqual(2);
    for (const { x1, y1, x2, y2, to, from, badge } of layout.links) {
      const x = x2 - to.x, y = y2 - (to.y - 10);
      // Allow for the 10px shadow, SVG marker overhang and sub-pixel centring.
      expect(Math.hypot(x, y)).toBeGreaterThanOrEqual(to.radius + 16);
      if (y > to.radius && Math.abs(x) < to.w / 2) expect(y).toBeGreaterThan(to.radius + 23);
      expect(Math.hypot(x2 - x1, y2 - y1)).toBeGreaterThan(from.radius + 8);
      if (badge) expect(Math.abs(badge.x - x2) > badge.w / 2 + 8 ||
        Math.abs(badge.y - y2) > badge.h / 2 + 8).toBe(true);
    }
  },
);

it("keeps arrowheads pointing forward on short links in a dense overview", () => {
  const { nodes, edges } = sample(18);
  const short = nodes.map((node, i) => ({ ...node, label: String(i), score: 1 }));
  const all = short.flatMap((from, i) => short.slice(i + 1).map(to => ({
    ...edges[0], left: from.id, right: to.id, inferred: false,
  })));
  const { links } = bodyGraph({ nodes: short, edges: all }, "", undefined, 520, 380, 0);
  expect(links.some(({ from, to }) =>
    Math.hypot(from.x - to.x, from.y - to.y) < from.radius + to.radius + 38)).toBe(true);
  for (const { from, to, x1, y1, x2, y2 } of links) {
    const dx = to.x - from.x, dy = to.y - from.y;
    const along = ((x2 - x1) * dx + (y2 - y1) * dy) / Math.hypot(dx, dy);
    expect(along).toBeGreaterThan(from.radius + 11);
    expect(along).toBeLessThan(Math.hypot(dx, dy) - to.radius);
  }
});

it("centres the overview and keeps visible entities still when inspecting a link", () => {
  const data = sample(12);
  const { dots } = bodyGraph(data, "", undefined, 782, 460, 0);
  const next = bodyGraph(data, "", data.edges[4], 782, 460, 0);
  const coordinates = (items: typeof dots) => items.map(n => [n.node.id, n.x, n.y]);
  expect(coordinates(next.dots)).toEqual(coordinates(dots));
  const left = Math.min(...dots.map(n => n.x - n.w / 2));
  const right = Math.max(...dots.map(n => n.x + n.w / 2));
  expect(left).toBeCloseTo(782 - right);
});

it("limits dense overview lines while keeping every connected visible endpoint and the selected edge", () => {
  const data = sample(15);
  const edges = data.nodes.flatMap((from, i) => data.nodes.slice(i + 1).map(to => ({
    ...data.edges[0], left: from.id, right: to.id,
  })));
  const selected = edges.at(-1)!;
  const { links, dots } = bodyGraph({ nodes: data.nodes, edges }, "", selected, 890, 500, 0);
  expect(links.some(l => l.edge === selected)).toBe(true);
  expect(links.length).toBeLessThanOrEqual(dots.length * 1.5);
  expect(new Set(links.flatMap(l => [l.edge.left, l.edge.right])).size).toBe(dots.length);
});

function disjoint(boxes: { x: number; y: number; w: number; h: number }[], w: number, h: number) {
  for (const [index, dot] of boxes.entries()) {
    expect(Math.min(dot.x - dot.w / 2, dot.y - dot.h / 2, w - dot.x - dot.w / 2, h - dot.y - dot.h / 2))
      .toBeGreaterThanOrEqual(0);
    expect(boxes.slice(index + 1).some(other =>
      Math.abs(dot.x - other.x) < (dot.w + other.w) / 2 &&
      Math.abs(dot.y - other.y) < (dot.h + other.h) / 2
    )).toBe(false);
  }
}

it.each([[235, 360], [278, 380], [343, 400], [491, 420], [640, 460], [864, 590]])(
  "fits the overview, cloud, and all neighbour pages at %i × %i", (width, height) => {
    const data = sample(90);
    const last = data.edges.at(-1)!;
    const overview = bodyGraph(data, "", last, width, height, 0);
    expect(overview.links.some(({ edge }) => edge === last)).toBe(true);
    disjoint(overview.dots, width, height);
    const words = bodyCloud(data.nodes, "89", width, height);
    expect(words.length).toBeGreaterThan(2);
    expect(words[0].node.id).toBe("89");
    expect(words[0].x).toBeCloseTo(width / 2, -1);
    disjoint(words, width, height);
    const first = bodyGraph(data, "0", undefined, width, height, 0);
    expect(first.pages).toBeGreaterThan(1);
    const ids = [];
    for (let page = 0; page < first.pages; page++) {
      const { dots, links } = bodyGraph(data, "0", undefined, width, height, page);
      expect(dots[0]).toMatchObject({ x: width / 2, y: height / 2, node: { id: "0" } });
      expect(links.length).toBe(dots.length - 1);
      const labels = links.flatMap(link => link.badge ? [link.badge] : []);
      disjoint([...dots, ...labels], width, height);
      ids.push(...dots.slice(1).map(dot => dot.node.id));
    }
    expect(ids).toEqual(data.nodes.slice(1).map(n => n.id));
    const chosen = bodyGraph(data, "0", last, width, height, 0);
    expect(chosen.links.some(({ edge }) => edge === last)).toBe(true);
  },
);
