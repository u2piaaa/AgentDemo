// One synthetic source, exercised via both the built workspace and the installed client.
import assert from "node:assert/strict";
import { checkHeraldry } from "./heraldry.mjs";
import { checkFieldNotes } from "./field-notes.mjs";

const letters = [
  "赤海槐家族和连溪·海槐家族。",
  "海槐家族的封地是雾桥堡。",
  "海槐家族统治着南境。",
  "海槐家族与白藤家族联姻。",
  "岩雁家族向海槐家族宣战。",
  "海槐家族联合青舷家族。",
  "臣民相信海槐家族统治着北境。",
  "据传，海槐家族与眠雀家族联姻。",
  "守军不相信海槐家族。"
];

export async function checkHouses({ page, scan, snapshot, narrow = false }) {
  const button = (name, root = page) => root.getByRole("button", { name, exact: true });
  const label = name => page.getByLabel(name, { exact: true });
  const body = page.locator(".body-panel");
  const dialog = page.locator("dialog");
  const source = body.locator(".atlas-source");
  const node = name => body.locator('[data-entity="house:' + name + '"]');
  const filter = label("关系类型");
  const query = label("查找正文实体");
  const ready = body.locator(".body-count").filter({ hasText: "1 / 1" });
  const home = "海槐家族";
  const route = params => page.waitForResponse(r => {
    const u = new URL(r.url());
    return u.pathname === "/api/workspace/body-map" &&
      Object.entries(params).every(([k,v]) => (u.searchParams.get(k) || "") === v);
  });
  // Reset the previous note's focus and edition before saving another source.
  await button("清除筛选", body).click();
  await button("写笔记").click();
  await dialog.getByLabel("标题", { exact: true }).fill("沙港来信");
  await dialog.getByLabel("正文", { exact: true }).fill(letters.join("\n"));
  await dialog.getByLabel("标签", { exact: true }).fill("港志");
  await button("保存", dialog).click();
  await page.locator(".document-reader").waitFor();
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "hidden" });
  await button("主题词云").click();
  await label("按来源标签筛选").selectOption({ label: "港志" });
  await ready.waitFor();
  await node(home).waitFor();
  const [response] = await Promise.all([route({ tag: "港志", q: home, focus: "" }), query.fill(home)]);
  assert.equal(response.status(), 200);
  const hits = await response.json();
  assert.equal(hits.total, 1);
  assert.equal(hits.ready, 1);
  const names = [home, "赤海槐家族", "连溪·海槐家族"];
  assert.deepEqual(hits.nodes.filter(n => n.matched).map(n => n.label).sort(), names.slice().sort());
  const short = hits.nodes.find(n => n.exact);
  assert.equal(short?.label, home);
  assert.equal(short.mentions, 8);
  assert.equal(short.evidence[0].start, letters[0].length + 1);
  await node(names[2]).waitFor();
  await body.locator(".busy-line").waitFor({ state: "hidden" });
  for (const [i,name] of names.entries()) {
    assert.equal(await node(name).getAttribute("aria-label"), "家族 " + name + "，" + (i ? 1 : 8) + " 次提及，1 份资料");
  }
  await page.locator(".work-toast").waitFor({ state: "hidden" });
  await scan("Independent mention counts and source offsets");
  await body.locator(".body-atlas").evaluate(el => el.scrollIntoView({ block: "center" }));
  await snapshot("knowledge-house-names");

  const [focused] = await Promise.all([route({tag: "港志", focus: "house:" + home}), node(home).click()]);
  assert.equal(focused.status(), 200);
  const graph = await focused.json();
  const lookup = new Map(graph.nodes.map(n => [n.id, n.label]));
  const triples = graph.edges.filter(e => !e.inferred)
    .map(e => [lookup.get(e.left), e.predicate, lookup.get(e.right)].join(" "));
  const places = ["海槐家族 封地 雾桥堡", "海槐家族 统治 南境"];
  const houses = ["海槐家族 联姻 白藤家族", "岩雁家族 宣战 海槐家族", "海槐家族 联合 青舷家族"];
  assert.deepEqual(triples.sort(), [...places, ...houses].sort(), "no reported or invented fact");
  await button("关系图").click();
  await filter.waitFor();

  const published = triple => button("查看关系依据 " + triple, body);
  const checkGroup = async (title,expected,note) => {
    await filter.selectOption({ label: title });
    await published(expected[0]).waitFor();
    await body.getByText(note, { exact: true }).waitFor();
    const actual = await body.locator('button[aria-label^="查看关系依据 "]')
      .evaluateAll(nodes => nodes.map(b => b.getAttribute("aria-label").slice("查看关系依据 ".length)));
    assert.deepEqual(actual.sort(), expected.slice().sort());
  };
  const read = async (triple, index, slot) => {
    await published(triple).click();
    await source.waitFor();
    const quote = await source.locator("blockquote").innerText();
    assert.equal(quote.replace(/。$/, ""), letters[index].slice(0, -1));
    if (triple === houses[1]) {
      // On the selected centre a 10px focus halo is drawn over incoming arrows.
      const gap = await node(home).evaluate(el => {
        const graph = el.closest(".map-world");
        const group = [...graph.querySelectorAll(".atlas-lines g")]
          .find(g => g.querySelector("title")?.textContent.includes("宣战"));
        const line = group?.querySelector("line[marker-end]");
        if (!line) throw new Error("Expected a directed declaration of war");
        const tip = line.getPointAtLength(line.getTotalLength()).matrixTransform(line.getScreenCTM());
        const dot = el.querySelector("span").getBoundingClientRect();
        return Math.hypot(tip.x - dot.left - dot.width / 2, tip.y - dot.top - dot.height / 2) - dot.width / 2;
      });
      assert.ok(gap > 11, "The incoming arrow needs to clear the selected icon and halo, gap " + gap);
    }
    await scan(slot);
    await body.locator(".body-atlas").evaluate(el => el.scrollIntoView({ block: "center" }));
    await snapshot(slot);
    await button("打开原文 沙港来信 第1版", source).click();
    const marks = page.locator(".document-reader mark");
    await marks.first().waitFor();
    assert.equal((await marks.allTextContents()).join(""), quote);
    await page.keyboard.press("Escape");
    await dialog.waitFor({state:"hidden"});
  };
  await checkGroup("家族往来", houses, "仅列家族之间的明确关系。");
  await read(houses[1], 4, "knowledge-house-links");
  await checkGroup("家族与地点", places, "地点关联不代表领有，请核对原词。");
  await read(places[1], 2, "knowledge-house-places");
  if (narrow) {
    await page.setViewportSize({ width: 320, height: 760 });
    await checkGroup("家族往来", houses, "仅列家族之间的明确关系。");
    await published(houses[2]).click();
    await source.waitFor();
    await source.evaluate(el => el.scrollIntoView({ block: "center" }));
    await scan("Narrow family relations");
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await snapshot("knowledge-house-narrow");
    await filter.selectOption({ label: "联合" });
    await published(houses[2]).waitFor();
    assert.equal(await published(houses[0]).count(), 0);
    await node("青舷家族").click();
    await button("回到 海槐家族").waitFor();
    assert.equal(await filter.inputValue(), "");
    assert.equal(await filter.getByRole("option", { name:"家族往来", exact:true }).count(), 0);
    await page.setViewportSize({ width: 1366, height: 858 });
  }
  console.log("PASS exact house names and counts, distinct branches, family contacts and places with original evidence");
  await checkHeraldry({ page, scan, snapshot, narrow });
  await checkFieldNotes({ page, scan, snapshot, narrow });
}
