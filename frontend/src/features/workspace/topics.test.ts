import { it, expect } from "vitest";
import { sampleTopics, groupUpdates } from "./topics";
import type { Item } from "./types";

it("counts once per visible source and ignores configured keywords, URLs and embedded IDs", () => {
  const out = sampleTopics(
    [
      {
        id: "1",
        title: "Migration PAPER",
        tags: ["Recovery"],
        preview: "paper PAPER Recovery https://internal.example.org/Hidden hello@example.org Token456",
      },
      { id: "2", title: "Paper", tags: ["Journal"], preview: "Migration Insight" },
    ],
    ["migration"],
  );
  expect(out[0]).toEqual({ label: "PAPER", count: 2, emphasis: 3 });
  expect(out.find((x) => x.label === "Recovery")?.count).toBe(1);
  expect(JSON.stringify(out)).not.toMatch(/token|hidden|internal|example|hello|migration/iu);
  expect(sampleTopics([], [])).toEqual([]);
});
it("keeps distinct calendar days and incoming recency order", () => {
  const result = groupUpdates(
    ["2030-03-02T23:23:01", "2030-03-02T13:10:01", "2029-03-02T10:10:00"].map(
      (updated_at, i) => ({ id: String(i), updated_at }) as Item,
    ),
  );
  expect(result.map(([, values]) => values.map((v) => v.id))).toEqual([["0", "1"], ["2"]]);
});
