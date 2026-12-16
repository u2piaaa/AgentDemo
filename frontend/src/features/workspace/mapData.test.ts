import { expect, it } from "vitest";
import { connections } from "./mapConnections";
import {
  indexMap,
  neighbourhood,
  related,
  sourcePoint,
  type Link,
  type MapPoint,
  type MapSource,
  type Similar,
  type Topic,
} from "./mapData";
import { cloudLayout, graphLayout, type Box } from "./mapLayout";

const space = (id: string, inferred = false): Link => ({
  label: id,
  kind: "space",
  relation: "项目",
  space_id: id,
  inferred,
});
const link = (label: string, kind: Link["kind"]): Link => ({ label, kind, relation: "提及" });
const source = (id: string, title: string, ...links: Link[]): MapSource => ({
  id,
  title,
  links,
  preview: "",
  updated_at: "2026-01-01",
  kind: "memory",
  revision: 1,
});
function map(sources: MapSource[], similar: Similar[] = []) {
  return indexMap({
    sources,
    counts: { memory: sources.length, episode: 0, document: 0 },
    similar,
    limited: false,
    window: 120,
    memory_enabled: true,
  });
}

it("counts one connection per visible source and strips identifiers and URLs", () => {
  const data = map([
    {
      ...source("a", "PAPER", link("Recovery", "tag")),
      kind: "document",
      preview: "paper PAPER Recovery https://host.org/Hidden hello@example.org Token456",
    },
    { ...source("b", "Paper"), kind: "episode", preview: "Insight" },
  ]);
  expect(data.nodes.get("t-paper")?.connections.size).toBe(2);
  expect(data.nodes.get("t-recovery")?.connections.size).toBe(1);
  expect(data.all.map((t) => t.label).join(" ")).not.toMatch(/token|hidden|host|example|hello/iu);
  expect(map([]).all).toHaveLength(0);
});

it("traces both supporting records without jumping via a number, category or guessed membership", () => {
  const budget = link("预算", "topic"),
    amount = link("18万元", "amount");
  const data = map(
    [
      source("a", "负责人", space("青岚"), link("周遥", "person")),
      source("b", "预算", space("青岚"), amount, budget),
      source("c", "预算", space("小满"), amount, budget, link("林溪", "person")),
      source("d", "联系人", space("青岚", true), link("西风", "person")),
      source("e", "预算", space("小满"), link("26万元", "amount")),
    ],
    [{ left: "a", right: "c", score: 0.96 }],
  );
  const choices = connections(data, "t-周遥");
  expect(choices.get("t-18万元")?.points.map((p) => p.label)).toEqual([
    "周遥",
    "负责人",
    "青岚",
    "预算",
    "18万元",
  ]);
  expect(choices.get("t-18万元")?.evidence.map((s) => s.id)).toEqual(["a", "b"]);
  expect(choices.get("p-青岚")?.shown).toBe(1);
  expect(choices.has("t-西风")).toBe(false);
  expect(choices.has("t-26万元")).toBe(false);
  expect(choices.has("t-林溪")).toBe(false);
  expect(connections(data, "t-西风").size).toBe(0);
  expect(related(data, sourcePoint("a"), false).map((s) => s.id)).toEqual(["a"]);
  expect(related(data, sourcePoint("a"), true).map((s) => s.id)).toEqual(["a", "c"]);
  expect(neighbourhood(data, "", false, false).lines.some((l) => l.label.includes("语义相似"))).toBe(false);
  expect(neighbourhood(data, "", true, false).lines.some((l) => l.inferred && l.label.includes("96%"))).toBe(
    true,
  );
});

it("keeps one project from monopolizing the overview and still exposes the entire evidence list", () => {
  const recent = Array.from({ length: 20 }, (_, i) =>
    source(String(i), "记忆", space("青岚"), link("主题" + i, "tag")),
  );
  const index = map([...recent, source("old", "备忘", space("小满"))]);
  const view = neighbourhood(index, "", true, true);
  expect(view.shown).toBe(5);
  expect(view.points.some((p) => p.id === sourcePoint("old"))).toBe(true);
  expect(related(index, "p-青岚")).toHaveLength(20);
  expect(index.all[0].label).toBe("青岚");
  expect(view.paging).toEqual({ current: 0, pages: 5, total: 21 });
  const ids = Array.from({ length: view.paging.pages }, (_, page) =>
    neighbourhood(index, "", true, true, page)
      .points.filter((p) => p.kind === "memory")
      .map((p) => p.id),
  ).flat();
  expect(ids).toHaveLength(21);
  expect(new Set(ids)).toEqual(new Set([...index.bySource.keys()].map(sourcePoint)));
});

it("retains the selected source while paging through all related sources", () => {
  const index = map(Array.from({ length: 10 }, (_, i) => source(String(i), "上线", link("改期", "tag"))));
  const primary = sourcePoint("3");
  const ids = [0, 1, 2].flatMap((page) => {
    const model = neighbourhood(index, primary, true, true, page);
    expect(model.paging).toEqual({ current: page, pages: 3, total: 10 });
    expect(model.points[0].id).toBe(primary);
    return model.points.filter((p) => p.kind === "memory" && p.id !== primary).map((p) => p.id);
  });
  expect(ids).toHaveLength(9);
  expect(new Set(ids).size).toBe(9);
  expect(neighbourhood(index, "t-改期", true, true, 90).paging.current).toBe(1);
});

function disjoint(boxes: Box[], width: number, height: number) {
  for (const [i, box] of boxes.entries()) {
    expect(
      [box.x - box.w / 2, box.y - box.h / 2, width - box.x - box.w / 2, height - box.y - box.h / 2].every(
        (x) => x >= 0,
      ),
    ).toBe(true);
    expect(
      boxes
        .slice(i + 1)
        .some((b) => Math.abs(b.x - box.x) < (b.w + box.w) / 2 && Math.abs(b.y - box.y) < (b.h + box.h) / 2),
    ).toBe(false);
  }
}
it.each([
  [250, 380],
  [304, 380],
  [515, 380],
  [601, 410],
  [620, 396],
  [748, 475],
  [940, 604],
])("packs a stable non-overlapping cloud, graph and path at %i by %i", (width, height) => {
  const topics: Topic[] = Array.from({ length: 70 }, (_, i) => ({
    id: "t" + i,
    label: i % 2 ? "这个是非常长的中文标题" : "Important management topic",
    kind: "tag",
    score: 90 - i,
    connections: new Map(),
  }));
  const words = cloudLayout(topics, width, height);
  expect(words.length).toBeGreaterThan(3);
  disjoint(words, width, height);
  const nodes: MapPoint[] = topics.slice(0, width < 620 ? 13 : 23).map((t, i) => ({
    id: t.id,
    label: t.label,
    kind: i % 4 ? "document" : "space",
    count: 1,
    weight: i % 3 === 0 ? 1 : 0.65,
  }));
  const edges = nodes
    .slice(1)
    .map((p, i) => ({ from: nodes[Math.floor(i / 4) * 4].id, to: p.id, label: "关系" }));
  const layout = graphLayout(nodes, edges, width, height);
  expect(layout).toHaveLength(nodes.length);
  disjoint(layout, width, height);
  expect(layout.map((p) => [p.x, p.y])).toEqual(
    graphLayout(nodes, edges, width, height).map((p) => [p.x, p.y]),
  );
  disjoint(graphLayout(nodes.slice(0, 5), [], width, height, true), width, height);
});
