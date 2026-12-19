// Only invoked by offline.mjs inside verify_release.py's disposable local workspace.
import assert from "node:assert/strict";
import { writeAnnals } from "./tenure.mjs";
import { checkHouses } from "./houses.mjs";

export async function knowledge(page, { view, scan, picture }) {
  const q = (selector) => page.locator(selector);
  const b = (name, root = page) => root.getByRole("button", { name, exact: true });
  const label = (name) => page.getByLabel(name, { exact: true });
  const person = q('.map-dot[aria-label*="周遥"]');
  const row = (text) => q(".memory-row").filter({ hasText: text });
  const reply = async (text, expected, options = {}) => {
    if (!options.draft && !options.continue) await b("新对话").click();
    if (!options.draft) await q("#chat-input").fill(text);
    const count = await q(".message.assistant > .message-actions").count();
    await b("发送消息").click();
    await q(".message.assistant > .message-actions").nth(count).waitFor();
    const last = q(".message.assistant").last();
    await last.filter({ hasText: expected }).waitFor();
    return last;
  };
  const waitMap = async () => {
    await q(".map-dot").first().waitFor();
    await page.mouse.move(8, 12);
    await page.evaluate(() => document.fonts.ready);
  };
  const snapshot = async (name) => {
    await q(".work-toast").waitFor({ state: "hidden" });
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
    await picture(page, name);
  };
  await page.setViewportSize({ width: 1360, height: 864 });
  await b("知识图谱").click();
  await b("关系图").waitFor();
  await b("导入资料").click();
  await q("dialog input[type=file]")
    .first()
    .setInputFiles([
      {
        name: "随身行李须知.txt",
        mimeType: "text/plain",
        buffer: Buffer.from("搭乘国内航班时允许随身携带的箱子不能超过七公斤。"),
      },
    ]);
  await b("导入 1 份").click();
  await b("完成", q("dialog")).click();
  await q("dialog").waitFor({ state: "hidden" });
  const semantic = await reply("坐飞机手提行李能有多重？", "七公斤");
  assert.match(await semantic.innerText(), /随身行李须知/);
  assert.doesNotMatch(await semantic.innerText(), /语义模型不可用/);
  for (const name of ["青岚", "小满"]) {
    await b("新建空间").click();
    await b("项目", q("dialog")).click();
    await page.getByLabel("空间名称").fill(name);
    await page.getByLabel("自动匹配关键词").fill(name);
    await b("创建空间", q("dialog")).click();
    await b("在这里提问").waitFor();
    await q("dialog").waitFor({ state: "hidden" });
  }
  await b("资料库").click();
  await b("导入资料").click();
  await q("dialog input[type=file]")
    .first()
    .setInputFiles(
      [
        ["夜间模式调研", "青岚的读者希望夜间模式柔和一些，首页优先呈现上次阅读进度。"],
        ["首发检查清单", "青岚项目正式发布前，产品和设计需要确认夜间模式以及字体大小。"],
        ["春季菜单", "小满门店的季节新品包括山茶拿铁和海盐可颂。"],
        ["开店准备", "小满团队计划先在南区做好陈列和试吃，记录客流量。"],
      ].map(([name, text]) => ({ name: name + ".txt", mimeType: "text/plain", buffer: Buffer.from(text) })),
    );
  await b("导入 4 份").click();
  await b("完成", q("dialog")).click();
  await q("dialog").waitFor({ state: "hidden" });
  await reply("青岚项目的负责人是周遥，预算定为18万元，正式上线时间定在2027年5月20日。", "已记住 3 条记忆");
  await reply("小满项目由林溪负责，预算定为26万元。", "已记住 2 条记忆");
  await reply("我喜欢喝燕麦拿铁，不加糖。", "已记住个人偏好");
  await reply("青岚项目的发布日期改到2027年6月12日。", "已更新上线时间");
  await page.getByRole("button", { name: /^青岚\s*5$/ }).waitFor();
  const first = await reply("青岚最初什么时候发布？", "5月20日");
  assert.doesNotMatch(await first.innerText(), /6月12日/);
  const current = await reply("现在的上线时间呢？", "6月12日", { continue: true });
  assert.doesNotMatch(await current.innerText(), /5月20日/);
  const byPerson = await reply("周遥负责的项目预算是多少？", "18万元");
  assert.doesNotMatch(await byPerson.innerText(), /小满|26万元/);
  assert.equal(await byPerson.locator(".citation-list details").count(), 2);
  await snapshot("knowledge-answer");
  await b("知识图谱").click();
  await waitMap();
  await person.waitFor();
  assert.equal(await q('.map-dot[aria-label*="5月20日"]').count(), 0);
  assert.doesNotMatch(await q(".map-explorer").innerText(), /语义模型不可用/);
  await scan(page, "Knowledge network");
  await snapshot("knowledge-graph");
  const pager = label("图中来源翻页");
  assert.match(await pager.innerText(), /1 \/ 2/);
  const visibleSources = () =>
    q(".map-dot[data-dot^='s-']").evaluateAll((items) => items.map((i) => i.dataset.dot));
  const originals = await visibleSources();
  assert.equal(originals.length, 9);
  await b("下一组来源").click();
  assert.match(await pager.innerText(), /2 \/ 2/);
  const rest = await visibleSources();
  assert.equal(rest.length, 3);
  assert.equal(new Set([...originals, ...rest]).size, 12);
  assert.ok(await b("下一组来源").isDisabled());
  await b("上一组来源").click();
  await person.waitFor();
  const dot = await person.boundingBox();
  const px = dot.x + dot.width / 2,
    py = dot.y + 12;
  await page.mouse.move(px, py);
  await page.mouse.down();
  await page.mouse.move(px + 25, py + 21, { steps: 5 });
  await page.mouse.up();
  assert.ok(Math.abs((await person.boundingBox()).x - dot.x) > 10);
  assert.equal(await q(".map-inspector h3").innerText(), "近期来源");
  await b("放大").click();
  assert.equal(await label("缩放比例").innerText(), "130%");
  await b("复位视图").click();
  assert.ok(Math.abs((await person.boundingBox()).x - dot.x) < 1);
  await person.focus();
  await page.keyboard.press("Enter");
  const destination = label("选择关联终点");
  assert.doesNotMatch(await destination.innerText(), /26万元|林溪/);
  await destination.selectOption({ label: "金额 · 18万元" });
  await q(".map-route").waitFor();
  assert.equal(await q(".map-source-list article").count(), 2);
  assert.equal(await q(".map-lines line").count(), 4);
  assert.equal(await q('.map-lines line[data-inferred="true"]').count(), 0);
  await page.mouse.move(7, 7);
  await scan(page, "Trace through a common project");
  await snapshot("knowledge-path");
  await b("根据路径提问").click();
  assert.match(await q("#chat-input").inputValue(), /周遥负责的项目预算/);
  const answer = await reply("", "18万元", { draft: true });
  assert.equal(await answer.locator(".citation-list details").count(), 2);
  await b("知识图谱").click();
  await waitMap();
  await b("主题词云").click();
  const blue = q('.map-word[aria-label^="青岚，"]');
  await blue.waitFor();
  await blue.click();
  assert.equal(await q(".map-source-list article").count(), 5);
  assert.doesNotMatch(await q(".map-source-list").innerText(), /小满|林溪/);
  await page.mouse.move(8, 11);
  await scan(page, "Clickable topics");
  await snapshot("knowledge-cloud");
  await label("在关联来源中搜索").fill("周遥");
  assert.equal(await q(".map-source-list article").count(), 1);
  await b("对话原文", q(".map-source-list")).click();
  await q(".history-preview article.match").filter({ hasText: "周遥" }).waitFor();
  await b("长期记忆").click();
  await row("6月12日").waitFor();
  await scan(page, "Long term memory");
  await snapshot("knowledge-list");
  await b("查看变更", row("6月12日")).click();
  await q('.memory-row[data-history="true"]').filter({ hasText: "5月20日" }).waitFor();
  await b("全部记忆").click();
  const web = await view(false);
  await b("知识图谱", web).click();
  const another = web.locator(".map-explorer");
  await another.locator('.map-dot[aria-label*="18万元"]').waitFor();
  await b("更正", row("18万元")).click();
  await q("dialog textarea").fill("青岚项目预算为19万元");
  await b("保存更正", q("dialog")).click();
  await row("19万元").waitFor();
  await web.bringToFront();
  await another.locator('.map-dot[aria-label*="19万元"]').waitFor();
  assert.equal(await another.locator('.map-dot[aria-label*="18万元"]').count(), 0);
  await web.setViewportSize({ width: 320, height: 844 });
  await web.emulateMedia({ colorScheme: "dark" });
  await web.getByLabel("图谱空间").selectOption({ label: "青岚" });
  await another.locator('.map-dot[aria-label*="周遥"]').waitFor();
  await scan(web, "Narrow graph");
  await b("主题词云", web).click();
  await another.locator(".map-word").first().waitFor();
  await scan(web, "Narrow word cloud");
  await web.context().close();
  await page.bringToFront();
  const corrected = await reply("青岚的预算是多少？", "19万元");
  assert.doesNotMatch(await corrected.innerText(), /18万元|26万元/);
  await b("长期记忆").click();
  await b("忘记", row("19万元")).click();
  await b("确认忘记", q("dialog")).click();
  await row("19万元").waitFor({ state: "hidden" });
  await b("知识图谱").click();
  await waitMap();
  await label("搜索图谱与原文").fill("19万元");
  await page.getByText("没有符合条件的来源", { exact: true }).waitFor();
  await b("长期记忆").click();
  await label("自动记忆").click();
  await page.getByText("自动记忆已暂停", { exact: true }).waitFor();
  await b("知识图谱").click();
  await waitMap();
  assert.equal(await q(".map-dot[data-dot='t-周遥']").count(), 0);
  assert.match(await q(".map-meta").innerText(), /0 条记忆/);
  await b("长期记忆").click();
  await label("自动记忆").click();
  await page.getByText("自动记忆已开启", { exact: true }).waitFor();
  await b("知识图谱").click();
  await person.waitFor();
  console.log(
    "PASS offline semantic retrieval, revisions, clickable cloud, grounded paths, original chat navigation, correction sync, forget and pause",
  );
  // Exercise the bundled app itself. An unrelated existing record must not join this tagged view.
  const dialog = q("dialog");
  for (const [title, paragraph] of [
    ["航海志 · 家族", "白鹭家族与砂鲸家族联姻。银隼家族的封地是雨鸣堡。雨鸣堡位于雾枝郡。银隼家族与白鹭家族世代为敌。"],
    ["航海志 · 人物", "伊苓·白鹭出身于白鹭家族。云禾·风帆效忠于银隼家族。云禾·风帆的父亲是岚石·风帆。"],
    ["航海志 · 风物", "水灯节起源于紫杉镇。蓝杉卫队参与了落叶之战。洛茵持有琉光权杖。寒枝剑是洛茵的佩剑。"],
  ]) {
    await b("写笔记").click();
    await dialog.getByLabel("标题", { exact: true }).fill(title);
    await dialog.getByLabel("正文", { exact: true }).fill(paragraph);
    await dialog.getByLabel("标签", { exact: true }).fill("航海志");
    await b("保存", dialog).click();
    await q(".document-reader").waitFor();
    await page.keyboard.press("Escape");
    await dialog.waitFor({ state: "hidden" });
  }
  await b("文章正文").click();
  await b("主题词云").click();
  await label("按来源标签筛选").selectOption({ label: "航海志" });
  await q(".body-count").filter({ hasText: "3 / 3" }).waitFor();
  const node = q('[data-entity="house:银隼家族"]');
  await node.waitFor();
  await node.scrollIntoViewIfNeeded();
  await scan(page, "Installed document cloud");
  await snapshot("knowledge-body-cloud");
  await node.click();
  await b("关系图").click();
  const relation = b("查看关系依据 银隼家族 封地 雨鸣堡");
  await relation.waitFor();
  await q(".body-panel .busy-line").waitFor({ state: "hidden" });
  await label("只看明确关系").check();
  await relation.click();
  await q(".atlas-pair").waitFor();
  await scan(page, "Installed document relationships");
  await snapshot("knowledge-body-evidence");
  await b("打开原文 航海志 · 家族 第1版").click();
  assert.match(await q(".document-reader mark").innerText(), /银隼家族的封地是雨鸣堡/);
  await page.keyboard.press("Escape");
  console.log("PASS installed offline word cloud, family and place evidence, and opening the source");
  await dialog.waitFor({ state: "hidden" });
  const limit = page.getByRole("region", { name: "单篇范围", exact: true });
  const card = q(".atlas-source").filter({ hasText: "航海志 · 家族" });
  await b("只看此文", card).click();
  await limit.filter({ hasText: "航海志 · 家族" }).waitFor();
  await q(".body-count").filter({ hasText: "1 / 1" }).waitFor();
  assert.match(await limit.innerText(), /来源标签「航海志」/);
  await relation.waitFor();
  assert.equal(await q('[data-entity="person:云禾·风帆"]').count(), 0);
  assert.doesNotMatch(await q(".body-panel").innerText(), /云禾·风帆|航海志 · 人物/);
  await limit.evaluate(el => el.scrollIntoView({ block: "start" }));
  await scan(page, "Installed single-document relationships");
  await snapshot("knowledge-single-source");
  await b("解除单篇限制", limit).click();
  await q(".body-count").filter({ hasText: "3 / 3" }).waitFor();
  await q('[data-entity="person:云禾·风帆"]').waitFor();
  console.log("PASS installed single-source limit and release in the original tag");
  await b("资料库").click();
  const shelf = page.getByRole("region", { name: "对照清单", exact: true });
  for (const [i, title] of ["航海志 · 家族", "航海志 · 人物"].entries()) {
    await label("搜索标题、正文和标签").fill(title);
    await label("选择 " + title).check();
    await b("加入对照").click();
    await b("移出对照 第 " + (i + 1) + " 份 " + title, shelf).waitFor();
  }
  await b("对照阅读", shelf).click();
  const reading = page.getByRole("dialog", { name: "对照阅读" });
  await reading.getByLabel("对照问题").fill("银隼家族的封地在哪里？谁效忠于银隼家族？");
  await b("提取原文", reading).click();
  const articles = reading.getByRole("article");
  await articles.nth(1).locator("blockquote").first().waitFor();
  for (const [i, phrase] of ["银隼家族的封地是雨鸣堡", "云禾·风帆效忠于银隼家族"].entries()) {
    const card = articles.nth(i);
    assert((await card.locator("blockquote").first().textContent()).includes(phrase));
    assert((await card.locator(".comparison-spot p").first().textContent()).includes(phrase));
  }
  await scan(page, "Installed document comparison");
  await snapshot("knowledge-comparison");
  await b("打开第 2 份第 1 段原文", reading).click();
  await q(".document-reader mark").first().waitFor();
  assert.match((await q(".document-reader mark").allTextContents()).join(""), /云禾·风帆效忠于银隼家族/);
  await page.keyboard.press("Escape");
  await reading.waitFor();
  await page.keyboard.press("Escape");
  await reading.waitFor({ state: "hidden" });
  await b("清空对照", shelf).click();
  await shelf.waitFor({ state: "hidden" });
  console.log("PASS installed cross-search comparison and original-document highlight");

  await b("知识图谱").click();
  await writeAnnals({ page, b, q });
  await b("文章正文").click();
  await b("关系图").click();
  await label("按来源标签筛选").selectOption({ label: "年鉴" });
  await q(".body-count").filter({ hasText: "1 / 1" }).waitFor();
  await q('[data-entity="house:house halefield"]').click();
  const dated = b("查看关系依据 Ira Halefield 时任族长 House Halefield");
  const now = b("查看关系依据 House Halefield 现任族长 Rena Halefield");
  await now.waitFor();
  await label("关系类型").selectOption({ label: "历史与期间任职" });
  await b("查看关系依据 Lysa Halefield 曾任族长 House Halefield").waitFor();
  assert.equal(await now.count(), 0);
  await dated.click();
  const source = q(".atlas-source").filter({ hasText: "古港年鉴" });
  await source.waitFor();
  assert.match(await source.locator("blockquote").innerText(), /during the Ember War/);
  await scan(page, "Installed historical office selection");
  await q(".body-atlas").evaluate(el => el.scrollIntoView({ block: "center" }));
  await snapshot("knowledge-tenure");
  await b("打开原文 古港年鉴 第1版", source).click();
  await q(".document-reader mark").first().waitFor();
  assert.match((await q(".document-reader mark").allTextContents()).join(""), /during the Ember War/);
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "hidden" });
  console.log("PASS installed historical roles, separation from current office and source highlight");
  await checkHouses({ page, scan: name => scan(page, name), snapshot });
  await b("资料库").click();
}

// Exercise the same projection and relationship controls from an empty profile.
export async function draftGraph(page, { scan, picture }) {
  const q = (selector) => page.locator(selector);
  const click = (name) => page.getByRole("button", { name, exact: true }).click();
  const writes = [];
  const track = (r) => {
    if (!["GET", "HEAD"].includes(r.method())) writes.push(new URL(r.url()).pathname);
  };
  await click("知识图谱");
  await q(".map-explorer .work-empty").waitFor();
  await scan(page, "Empty knowledge map");
  const original = page.viewportSize();
  page.on("request", track);
  await page.setViewportSize({ width: 1360, height: 864 });
  await click("试画图谱");
  const person = q(".map-dot[data-dot='t-周遥']");
  await person.waitFor();
  await page.mouse.move(8, 12);
  await scan(page, "Temporary graph");
  await picture(page, "knowledge-trial");
  await person.click();
  const end = page.getByLabel("选择关联终点");
  assert.doesNotMatch(await end.innerText(), /林溪|26万元/);
  await end.selectOption({ label: "金额 · 18万元" });
  await q(".map-route").filter({ hasText: "周遥 → 青岚 → 18万元" }).waitFor();
  assert.equal(await q(".map-source-list article").count(), 2);
  assert.doesNotMatch(await q(".map-inspector").innerText(), /提问|对话原文|查看记忆/);
  await click("编辑试画内容");
  const field = page.getByLabel("试画内容", { exact: true });
  await field.fill("云杉项目由程越负责，预算定为5万元。");
  assert.equal(await q(".map-dot").count(), 0);
  assert.equal(writes.length, 1);
  await click("生成图谱");
  await q(".map-dot[data-dot='t-程越']").waitFor();
  assert.equal(await person.count(), 0);
  await click("编辑试画内容");
  await field.fill("如果预算是9万元呢？");
  await click("生成图谱");
  await q(".work-empty").filter({ hasText: "没有识别" }).waitFor();
  await page.setViewportSize({ width: 320, height: 764 });
  await scan(page, "Narrow preview editor");
  await click("恢复示例");
  await click("主题词云");
  await q('.map-word[aria-label^="青岚，"]').click();
  assert.equal(await q(".map-source-list article").count(), 3);
  await scan(page, "Narrow draft cloud");
  await click("返回我的图谱");
  await q(".map-explorer .work-empty").waitFor();
  assert.equal(await q(".map-dot").count(), 0);
  page.off("request", track);
  assert.deepEqual(writes, Array(4).fill("/api/workspace/knowledge-map/preview"));
  await page.setViewportSize(original);
  await click("返回对话");
  await q("#chat-input").waitFor();
  console.log(
    "PASS first-use preview, custom text, unsupported question, narrow cloud and no stored records",
  );
}
