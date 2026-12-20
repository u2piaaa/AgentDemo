// Exercise public interfaces all the way from writing one note to its source marks.
import assert from "node:assert/strict";

const text = [
  "🌊 星帆郡的港口纪事。",
  "晴岚·云枝是云枝家族的族长。",
  "栖雪·云枝出身于云枝家族。",
  "云禾·风帆效忠于云枝家族。",
  "云枝家族的居城是雾桥堡。",
  "鸣泉是云枝家族祖传的霜钢长剑。",
  "栖雪·云枝伯爵用巨剑鸣泉将木门劈开。",
  "持长枪的旅人遇见手持银剑鸣泉的栖雪·云枝爵士。",
  "星帆郡爆发了柳枝之战。",
  "星帆郡居民参加了松溪之战。",
  "旧港郡的难民在柳枝之战期间抵达河口堡。",
  "Most residents of Silver County worship the Dawn Faith.",
  "House Juniper’s sigil is a silver crane on a royal blue background.",
  "House Hawthorn’s sigil is a three-tailed copper fox on a green field.",
  "The Battle of Bluecrest was fought in Silver County.",
  "栖雪·云枝是晴岚·云枝的女儿。",
  "晴岚·云枝的弟弟是松霁·云枝。",
];

export async function checkFieldNotes({ page, scan, snapshot, narrow }) {
  const title = "沿海纪事", tag = "河口笔记", content = text.join("\n");
  const panel = page.locator(".body-panel");
  const dialog = page.locator("dialog");
  const button = (name, root = page) => root.getByRole("button", { name, exact: true });
  const field = name => page.getByLabel(name, { exact: true });
  const relation = field("关系类型");
  const source = panel.locator(".atlas-source");
  const node = id => panel.locator('[data-entity="' + id + '"]');
  const row = triple => button("查看关系依据 " + triple, panel);
  const wait = async (params, action) => {
    const [response] = await Promise.all([
      page.waitForResponse(r => {
        const u = new URL(r.url());
        return u.pathname === "/api/workspace/body-map" && u.searchParams.get("tag") === tag &&
          Object.entries(params).every(([k, v]) => (u.searchParams.get(k) || "") === v);
      }), action(),
    ]);
    assert.equal(response.status(), 200);
    const data = await response.json();
    assert.equal(data.ready, 1);
    assert.equal(data.total, 1);
    return data;
  };
  const capture = async key => {
    await page.locator(".work-toast").waitFor({ state: "hidden" });
    await scan(key);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    await panel.locator(".body-atlas").evaluate(el => {
      el.scrollIntoView({ block: "center" });
      if (innerWidth < 1000) return;
      // Fit the source selector just below the fixed application header.
      const input = el.closest(".body-panel")?.querySelector("input[type=search], .work-search input, input[placeholder]");
      if (!input) return;
      const delta = Math.min(0, Math.max(-46, input.getBoundingClientRect().top - 80));
      for (let p = el.parentElement; p && delta; p = p.parentElement) {
        if (p.scrollHeight > p.clientHeight && /auto|scroll/.test(getComputedStyle(p).overflowY)) {
          p.scrollBy(0, delta);
          break;
        }
      }
    });
    await snapshot(key);
  };
  const focus = async id => {
    const label = id.slice(id.indexOf(":") + 1);
    await button("主题词云").click();
    await wait({ focus: "", q: label }, () => field("查找正文实体").fill(label));
    await node(id).waitFor();
    await panel.locator(".busy-line").waitFor({ state: "hidden" });
    const data = await wait({ focus: id }, () => node(id).click());
    assert.equal(data.nodes[0].id, id);
    await button("关系图").click();
    await node(id).and(panel.locator('[aria-pressed="true"]')).waitFor();
    return data;
  };
  const select = async (label, expected, hint) => {
    await relation.selectOption({ label });
    await panel.getByText(hint, { exact: true }).waitFor();
    const listed = await panel.locator('button[aria-label^="查看关系依据 "]')
      .evaluateAll(els => els.map(el => el.getAttribute("aria-label").slice("查看关系依据 ".length)));
    assert.deepEqual(listed.sort(), expected.slice().sort());
  };
  const read = async (triple, index, key, detail) => {
    await row(triple).click();
    const quote = await source.locator("blockquote").innerText();
    assert.equal(quote.replace(/[。.]+$/, ""), text[index].slice(0, -1));
    if (detail) await panel.getByText(detail, { exact: true }).waitFor();
    await capture(key);
    const open = button("打开原文 " + title + " 第1版", source);
    await open.focus();
    await page.keyboard.press("Enter");
    const marks = page.locator(".document-reader mark");
    await marks.first().waitFor();
    assert.equal((await marks.allTextContents()).join(""), quote);
    await page.keyboard.press("Escape");
    await dialog.waitFor({ state: "hidden" });
    await open.and(page.locator(":focus")).waitFor();
  };
  await button("清除筛选", panel).click();
  await button("写笔记").click();
  for (const [name, value] of [["标题", title], ["正文", content], ["标签", tag]]) {
    await dialog.getByLabel(name, { exact: true }).fill(value);
  }
  await button("保存", dialog).click();
  await page.locator(".document-reader").waitFor();
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "hidden" });
  await button("主题词云").click();
  await field("按来源标签筛选").selectOption({ label: tag });
  await panel.locator(".body-count").filter({ hasText: "1 / 1" }).waitFor();
  await panel.locator(".atlas-word").first().waitFor();
  const category = field("实体类别");
  const houses = await wait({ kind: "house", focus: "" }, () => category.selectOption("house"));
  for (const [name, motif] of [["juniper", "crane"], ["hawthorn", "fox"]]) {
    const id = "house:house " + name;
    const fact = houses.nodes.find(n => n.id === id).house_facts[0];
    const hint = node(id).locator('[data-predicate="家徽"]');
    await hint.waitFor();
    const display = (await hint.innerText()).split(" · ")[1];
    assert.ok(display.includes(motif) && !display.includes("field") && !display.includes("background"));
    assert.ok(fact.value.includes(display.replace(/^…|…$/g, "")));
    assert.ok(fact.evidence.excerpt.includes(fact.value));
    assert.equal(Array.from(content).slice(fact.evidence.start, fact.evidence.end).join(""), fact.evidence.excerpt);
    assert.ok(await hint.evaluate(el => el.clientWidth + 1 >= el.scrollWidth));
  }
  await capture("knowledge-field-motifs");
  await wait({ kind: "", focus: "" }, () => category.selectOption(""));
  const members = ["云枝家族 族长 晴岚·云枝", "栖雪·云枝 出身于 云枝家族", "云禾·风帆 效忠 云枝家族"];
  await focus("house:云枝家族");
  await select("人物与家族", members, "效忠或任职不代表血缘关系。");
  await read(members[2], 3, "knowledge-field-members");
  await focus("person:晴岚·云枝");
  const relatives = ["晴岚·云枝 女儿 栖雪·云枝", "晴岚·云枝 兄弟 松霁·云枝"];
  await select("亲属与抚养", relatives, "收养或抚养不能证明血缘关系。");
  await read(relatives[0], 15, "knowledge-field-kin");
  await focus("object:鸣泉");
  const tools = ["云枝家族 祖传器物 鸣泉", "栖雪·云枝 使用过 鸣泉", "栖雪·云枝 曾手持 鸣泉"];
  await select("器物持有与使用", tools, "使用或交接不能证明当前归属。");
  await read(tools[1], 6, "knowledge-field-item");
  const region = await focus("region:星帆郡");
  assert.deepEqual(region.edges.filter(e => !e.inferred).map(e => [e.left, e.predicate, e.right]).sort(), [
    ["event:柳枝之战", "发生于", "region:星帆郡"],
    ["region:星帆郡", "居民参与", "event:松溪之战"],
  ]);
  const areaNote = "居民参战不等于当地发生战事。信仰范围以原文为准。";
  await select("地方史与人文", ["柳枝之战 发生于 星帆郡", "星帆郡 居民参与 松溪之战"], areaNote);
  await read("星帆郡 居民参与 松溪之战", 9, "knowledge-field-region",
    "居民参与了这件事。具体参与者和发生地点需另查原文。");
  const other = await focus("region:silver county");
  assert.deepEqual(other.edges.filter(e => !e.inferred).map(e => e.predicate).sort(), ["发生于", "多数居民信奉"].sort());
  await select("地方史与人文", ["Battle of Bluecrest 发生于 Silver County", "Silver County 多数居民信奉 Dawn Faith"], areaNote);
  await read("Silver County 多数居民信奉 Dawn Faith", 11, "knowledge-field-belief");
  const old = await focus("region:旧港郡");
  assert.ok(old.edges.length > 0 && old.edges.every(e => e.inferred));
  const saved = page.viewportSize();
  if (narrow) await page.setViewportSize({ width: 320, height: 760 });
  const visible = panel.getByText("本图仅有 " + old.edges.length + " 条同段线索，请核对原文。", { exact: true });
  await visible.waitFor();
  const box = field("只看明确关系");
  await box.check();
  const recover = button("显示同段线索", panel);
  await recover.waitFor();
  await panel.getByText("本图没有明确关系，已隐藏 " + old.edges.length + " 条同段线索。", { exact: true }).waitFor();
  await capture("knowledge-field-context");
  await recover.focus();
  await page.keyboard.press("Enter");
  await visible.waitFor();
  await box.and(page.locator(":focus")).waitFor();
  assert.equal(await box.isChecked(), false);
  assert.equal(await field("按来源标签筛选").inputValue(), tag);
  assert.equal(await node("region:旧港郡").getAttribute("aria-pressed"), "true");
  if (narrow) await page.setViewportSize(saved);
  console.log("PASS family roles, weapon use, residents versus battlefield, scoped faith, literal motifs and restoring context");
}
