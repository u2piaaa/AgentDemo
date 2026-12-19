import { expect, it } from "vitest";
import { bodyEntry, bodyLink, bodyRoute, type BodyEntry } from "./bodyLink";

const space = "83b43c13-bb42-474e-bc56-8a6fd7b54056";
const graph: BodyEntry = { view: "graph", kind: "place", tag: "第1册 & 航线", focus: "house:白鹭/海鸥 + river" };
const source = { item_id: "28888888-bb42-474e-bc56-8a6fd7b54056", version: 4 };

it("round-trips a local view without copying unrelated data or a query", () => {
  const entry = { ...graph, q: "ignored", text: "ignored", token: "ignored" };
  const hash = bodyLink(space, entry);
  expect(hash).toMatch(/^#map\/[a-f0-9-]+\/body\?view=graph&tag=/);
  expect(hash).not.toContain("ignored");
  expect(bodyEntry(hash, space)).toEqual(graph);
  expect(bodyEntry(hash, space.replace(/^8/, "9"))).toBeUndefined();
  expect(bodyLink("not-an-id", entry)).toBe("");
  const cloud: BodyEntry = { view: "cloud", kind: "house", tag: "", focus: "" };
  expect(bodyEntry(bodyLink(space, cloud), space)).toEqual(cloud);
});

it.each(["", "view=network", "view=cloud&tag=x&tag=y", "view=graph&token=x",
  "view=graph&kind=__proto__", "view=cloud&tag=%00", "view=cloud&tag=" + "山".repeat(41),
  "view=cloud&focus=house:", "view=graph&focus=house", "view=graph&focus=x%3Ay",
  "view=graph&focus=event%3A%0Atest", "view=graph&focus=person%3A" + "X".repeat(140),
])("discards invalid or ambiguous entry parameters %s", params => {
  expect(bodyEntry("#map/" + space + "/body?" + params, space)).toBeUndefined();
});

it("round-trips an exact document revision without copying its title or the active search", () => {
  const entry = { ...graph, source: { ...source, title: "不拷贝" }, neighbor: "输入的名称" };
  const hash = bodyLink(space, entry);
  expect(hash).toBe(bodyLink(space, graph) + "&item_id=" + source.item_id + "&item_version=4");
  expect(bodyRoute(hash, space)).toEqual({ ...graph, source });
  expect(bodyLink(space, { ...graph, source: { ...source, version: 0 } })).toBe("");
  expect(bodyLink(space, { ...graph, source: { ...source, item_id: "" } })).toBe("");
  expect(bodyRoute("#map/" + space, space)).toBeUndefined();
  expect(bodyRoute("#map", "")).toBeUndefined();
});

const id = "item_id=" + source.item_id;
it.each([
  id, "item_version=2", "item_id=abc&item_version=1", "item_id=&item_version=3",
  id + "&item_version=0", id + "&item_version=01", id + "&item_version=-1", id + "&item_version=+1",
  id + "&item_version=1.5", id + "&item_version=1e2", id + "&item_version=2147483648",
  id + "&item_version=1&item_version=1", id + "&" + id + "&item_version=1",
  id + "&item_version=1&focus=x", id + "&item_version=1&tag=x&tag=y",
])("blocks invalid document restrictions instead of opening the workspace map %s", params => {
  const hash = "#map/" + space + "/body?view=cloud&" + params;
  expect(bodyEntry(hash, space)).toBeUndefined();
  expect(bodyRoute(hash, space)).toBe("invalid");
  expect(bodyRoute(hash.replace(space, "x"), "")).toBe("invalid");
});
