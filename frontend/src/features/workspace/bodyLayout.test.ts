import { expect, it } from "vitest";
import { bodyCloud, bodyGraph, filterProjection, rankNames, type BodyProjection } from "./bodyLayout";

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

it("promotes the exact result in both the word cloud and inspector", () => {
  const { nodes } = sample(90);
  nodes[89].exact = true;
  const shown = bodyCloud(nodes, "", 282, 398);
  expect(shown[0].node.id).toBe("89");
  expect([...nodes].sort(rankNames).slice(0, 2).map(n => n.id)).toEqual(["89", "0"]);
  expect(shown[0].font).toBeGreaterThanOrEqual(shown[1].font);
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
