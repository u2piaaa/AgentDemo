// The same local-only fixture runs in the installed desktop and in CI.
import assert from "node:assert/strict";

const note = [
  "🌊 海路记录。",
  "银松家族的居城是雾桥堡。",
  "银松家族的家徽是蓝底白色松树。",
  "银松家族的族语是“潮落仍立”。",
  "据传，银松家族的家徽是金色长剑。",
  "白藤家族的族语是“借风而行”。",
  "House Mist’s sigil is a silver pine on blue.",
  "House Mist’s words are \"Never Yield.\"",
  "老船工好奇银松家族。"
].join("\n");

export async function checkHeraldry({ page, scan, snapshot, narrow = false }) {
  const button = (name, root = page) => root.getByRole("button", { name, exact: true });
  const field = name => page.getByLabel(name, { exact: true });
  const panel = page.locator(".body-panel");
  const dialog = page.locator("dialog");
  const title = "潮汐手札";
  let tag = "海岸志";
  const id = "house:银松家族";
  const home = panel.locator('[data-entity="' + id + '"]');
  const notes = panel.getByRole("region", { name: "家族线索" });
  const read = (params, action) => Promise.all([
    page.waitForResponse(r => {
      const u = new URL(r.url());
      return u.pathname === "/api/workspace/body-map" && u.searchParams.get("tag") === tag &&
        Object.entries(params).every(([k,v]) => (u.searchParams.get(k) || "") === v);
    }).then(async r => {
      assert.equal(r.status(), 200);
      return r.json();
    }),
    action()
  ]).then(([data]) => data);
  async function checkReader(trigger, ref, source = note) {
    await trigger.focus();
    await page.keyboard.press("Enter");
    const marks = page.locator(".document-reader mark");
    await marks.first().waitFor();
    assert.equal((await marks.allTextContents()).join(""), ref.excerpt);
    assert.equal(Array.from(source).slice(ref.start, ref.end).join(""), ref.excerpt);
    await page.keyboard.press("Escape");
    await dialog.waitFor({ state: "hidden" });
    await trigger.and(page.locator(":focus")).waitFor();
  }
  await button("清除筛选", panel).click();
  await button("写笔记").click();
  await dialog.getByLabel("标题", { exact: true }).fill(title);
  await dialog.getByLabel("正文", { exact: true }).fill(note);
  await dialog.getByLabel("标签", { exact: true }).fill(tag);
  await button("保存", dialog).click();
  await page.locator(".document-reader").waitFor();
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "hidden" });
  await button("主题词云").click();
  await field("按来源标签筛选").selectOption({ label: tag });
  await panel.locator(".body-count").filter({ hasText: "1 / 1" }).waitFor();
  await home.waitFor();
  const data = await read({ kind:"house", focus:"" }, () => field("实体类别").selectOption("house"));
  const facts = data.nodes.find(n => n.id === id).house_facts;
  const byName = Object.fromEntries(facts.map(f => [f.predicate, f]));
  assert.deepEqual(facts.map(f => f.value).sort(), ["蓝底白色松树", "潮落仍立", "雾桥堡"].sort());
  assert.ok(facts.every(f => !f.alternatives && f.evidence.title === title));
  assert.deepEqual(data.nodes.find(n => n.id === "house:house mist").house_facts.map(f => f.value).sort(),
    ["a silver pine on blue", "Never Yield."].sort());
  const review = panel.locator("details.atlas-context");
  assert.equal(data.nodes.find(n => n.context_only)?.context_for, id);
  await review.locator("summary").filter({hasText:"待核对的名称片段"}).waitFor();
  assert.equal(await panel.locator('[data-entity="house:老船工好奇银松家族"]').count(), 0);
  await review.locator("summary").click();
  await review.locator("blockquote mark").filter({hasText:"银松家族"}).first().waitFor();
  await review.locator("summary").click();
  const hint = home.locator('.atlas-house-hint[data-predicate="家徽"]');
  await hint.waitFor();
  assert.match(await hint.innerText(), /蓝底白色松树/);
  assert.equal(await home.getAttribute("aria-describedby"), await hint.getAttribute("id"));
  await page.locator(".work-toast").waitFor({ state: "hidden" });
  await scan("House sigils among names");
  await panel.locator(".body-atlas").evaluate(e => e.scrollIntoView({ block: "center" }));
  await snapshot("knowledge-traits-cloud");

  const result = await read({kind:"house", q:"银松家族", focus:""}, () => field("查找正文实体").fill("银松家族"));
  const extra = result.nodes.filter(n => n.context_only);
  assert.equal(extra.length, 1);
  assert.equal(extra[0].label, "老船工好奇银松家族");
  const drawer = panel.locator("details.atlas-context");
  await drawer.locator("summary").click();
  assert.equal(await panel.locator('[data-entity="house:老船工好奇银松家族"]').count(), 0);
  await checkReader(button("打开原文 " + title + " 第1版", drawer), extra[0].evidence[0]);
  await scan("Context remains readable outside the main cloud");
  await home.focus();
  const focused = await read({ focus:id, kind:"" }, () => page.keyboard.press("Enter"));
  assert.deepEqual(focused.nodes.find(n => n.id === id).house_facts, facts);
  await notes.waitFor();
  assert.equal(await drawer.count(), 0);
  for (const predicate of ["家徽","族语","驻地"]) {
    const entry = button("查看" + predicate + "原文 " + title + " 第1版", notes);
    assert.match(await entry.innerText(), new RegExp(byName[predicate].value));
    await checkReader(entry, byName[predicate].evidence);
  }
  await scan("Three house clues with original sources");
  await notes.evaluate(e => e.scrollIntoView({ block: "center" }));
  await snapshot("knowledge-traits-source");
  if (narrow) {
    const initial = page.viewportSize();
    await page.setViewportSize({ width: 320, height: 760 });
    await checkReader(button("查看族语原文 " + title + " 第1版", notes), byName["族语"].evidence);
    await notes.evaluate(e => e.scrollIntoView({ block: "center" }));
    await scan("Narrow house clues");
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await snapshot("knowledge-traits-narrow");
    await page.setViewportSize(initial);
  }
  await button("关系图").click();
  await field("关系类型").selectOption({ label: "家徽与族语" });
  const choose = button("查看关系依据 银松家族 家徽 蓝底白色松树", panel);
  await choose.waitFor();
  assert.equal(await panel.locator('button[aria-label^="查看关系依据 "]').count(), 2);
  await choose.click();
  await button("返回关系列表", panel).waitFor();
  assert.equal(await notes.count(), 0);
  await scan("A grouped house relationship has its own evidence");
  await panel.locator(".body-atlas").evaluate(e => e.scrollIntoView({ block: "center" }));
  await snapshot("knowledge-traits-graph");
  await button("返回关系列表", panel).click();
  await notes.waitFor();
  console.log("PASS cloud clues, folded passages, three exact values, original text by keyboard and house trait group");
  assert.equal(await button("查同名条目", panel).count(), 0);
  await button("清除筛选", panel).click();
  const article = "银松家族";
  const history = [
    "🌊 银松家族的海岸纪事。",
    "据传，他们的旧家徽曾是金色松针。",
    "早期的族语并无定论。",
    "当年的封地包括盐浦和西桥。",
    "继承人后来成为骑士。",
    "有关白帆之战的记载各有出入。",
    "当地有在初雪后举行祭典的习俗。",
    "港口出土了一柄刻有松针的匕首。"
  ].join("\n");
  tag = "港史";
  await button("写笔记").click();
  await dialog.getByLabel("标题", { exact: true }).fill(article);
  await dialog.getByLabel("正文", { exact: true }).fill(history);
  await dialog.getByLabel("标签", { exact: true }).fill(tag);
  await button("保存", dialog).click();
  await page.locator(".document-reader").waitFor();
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "hidden" });
  await button("主题词云").click();
  await field("按来源标签筛选").selectOption({ label: tag });
  await panel.locator(".body-count").filter({ hasText: "1 / 1" }).waitFor();
  await home.waitFor();
  const focusedHistory = await read({ focus: id, kind: "" }, () => home.click());
  const record = focusedHistory.nodes.find(n => n.id === id);
  assert.ok(!record.house_facts);
  assert.ok(!focusedHistory.edges.some(e=>["家徽", "族语"].includes(e.predicate)));
  const readings = record.article_passages;
  assert.deepEqual(readings?.map(r => r.topic), ["家徽", "族语", "领地", "人物", "史事", "文化", "器物"]);
  const box = panel.locator(".atlas-articles");
  const toggle = button("查同名条目", box);
  await toggle.waitFor();
  assert.equal(await toggle.getAttribute("aria-expanded"), "false");
  await toggle.focus();
  await page.keyboard.press("Enter");
  const topics = field("同名条目主题");
  assert.equal(await topics.inputValue(), "家徽");
  assert.equal(await toggle.getAttribute("aria-expanded"), "true");
  for (const [i, { topic, evidence }] of readings.entries()) {
    await topics.selectOption(topic);
    const reference = button("查看同名条目原文 " + article + " 第1版", box);
    const line = history.split("\n")[i + 1];
    assert.equal(evidence.excerpt, line);
    assert.equal(evidence.title, article);
    assert.ok((await box.innerText()).includes(line));
    await checkReader(reference, evidence, history);
    assert.equal(await topics.inputValue(), topic);
  }
  await topics.selectOption("文化");
  await page.locator(".work-toast").waitFor({ state: "hidden" });
  await scan("Read cultural notes in a namesake article");
  await box.evaluate(e => e.scrollIntoView({ block: "center" }));
  await snapshot("knowledge-traits-library");
  if (narrow) {
    const initial = page.viewportSize();
    await page.setViewportSize({ width: 320, height: 760 });
    await topics.selectOption("家徽");
    await checkReader(button("查看同名条目原文 " + article + " 第1版", box), readings[0].evidence, history);
    await box.evaluate(e => e.scrollIntoView({ block: "center" }));
    await scan("Namesake articles on narrow screens");
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await snapshot("knowledge-traits-articles-narrow");
    await page.setViewportSize(initial);
  }
  await toggle.click();
  assert.equal(await toggle.getAttribute("aria-expanded"), "false");
  console.log("PASS namesake article, seven verbatim readings, provenance and return focus, no added ownership");
}
