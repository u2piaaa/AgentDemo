import { expect, it } from "vitest";
import { bodyEntry, bodyLink, type BodyEntry } from "./bodyLink";

const space = "83b43c13-bb42-474e-bc56-8a6fd7b54056";
const graph: BodyEntry = { view: "graph", kind: "place", tag: "第1册 & 航线", focus: "house:白鹭/海鸥 + river" };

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
