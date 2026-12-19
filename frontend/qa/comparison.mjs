// End-to-end check with isolated users, an actual database and invented publications.
import assert from "node:assert/strict";

const uri = "/api/workspace/comparison/";
const names = ["港湾志原刊", "港湾志修订稿", "值班备忘"];
const locations = ["北岬灯塔", "西堤瞭望台"];
const prompt = "值守队在冬季换防的地点是哪里？";

function logbook(site) {
  const before = "港湾沿岸有南北两座码头。检修员记录水位、风向和航标的可见度。";
  const after = "次年开春，航线恢复通行。通行时刻以当地的潮汐表为准。";
  // Keep an astral character before the hit to exercise code-point offsets.
  return [
    "🌊 海岸观测年鉴",
    ...Array.from({ length: 30 }, (_, i) => "第" + (i + 1) + "天　" + before),
    "值守队在冬季换防的地点是" + site + "。交接时会核对旗号和记录簿。",
    ...Array.from({ length: 45 }, (_, i) => "编号" + (i + 1) + "　" + after),
  ].join("\n\n");
}

export async function checkReading({ open, calls, capture, file }) {
  const { page, ctx, b, q, scan } = await open();
  const start = calls().length;
  const chats = [];
  page.on("request", (r) => {
    if (new URL(r.url()).pathname.startsWith("/api/conversations/chat/")) chats.push(r.method());
  });
  try {
    const dialog = q("dialog[open]");
    await b("资料库").click();
    await b("导入资料").click();
    await q("dialog input[type=file]").first().setInputFiles(
      names.map((name, i) => file(name + ".txt", i < 2 ? logbook(locations[i]) : "值班备忘只用于检查管理范围。")),
    );
    await b("导入 3 份", dialog).click();
    await b("完成", dialog).click();
    const rack = page.getByRole("region", { name: "对照清单" });
    const select = async (name) => {
      await page.getByLabel("搜索标题、正文和标签").fill(name);
      await page.getByRole("checkbox", { name: new RegExp("选择 " + name) }).check();
    };
    for (let i = 0; i < 2; i++) {
      await select(names[i]);
      await b("加入对照").click();
      await b(new RegExp("移出对照 第 " + (i + 1) + " 份 " + names[i]), rack).waitFor();
      await b("取消选择").waitFor({ state: "hidden" });
    }
    await select(names[2]);
    await b("标签").click();
    await dialog.getByText("修改 1 项资料的标签", { exact: true }).waitFor();
    await dialog.getByLabel("标签名称").fill("待复核");
    const [modified] = await Promise.all([
      page.waitForResponse("**/api/workspace/batch"),
      b("保存修改", dialog).click(),
    ]);
    assert.equal(modified.status(), 204);
    const changed = modified.request().postDataJSON().item_ids;
    assert.equal(changed.length, 1);
    await dialog.waitFor({ state: "hidden" });
    await b("对照阅读", rack).click();
    const reading = page.getByRole("dialog", { name: "对照阅读", exact: true });
    await reading.waitFor();
    await reading.getByLabel("对照问题").fill(prompt);
    const extract = async (edition) => {
      await reading.getByLabel("对照版本").selectOption(edition);
      const [reply] = await Promise.all([
        page.waitForResponse((r) => new URL(r.url()).pathname === uri + "passages"),
        b("提取原文", reading).click(),
      ]);
      assert.equal(reply.status(), 200);
      assert.equal(reply.headers()["cache-control"], "no-store");
      const request = reply.request().postDataJSON();
      assert.equal(request.edition, edition);
      assert.equal(request.query, prompt);
      assert.equal(request.items.length, 2);
      assert(!request.items.some((i) => changed.includes(i.id)));
      const rows = await reply.json();
      assert.deepEqual(rows.map((r) => r.slot), [1, 2]);
      assert(!request.items.some((i) => JSON.stringify(rows).includes(i.id)));
      for (const [i, item] of rows.entries()) {
        assert(item.title.includes(names[i]));
        assert.equal(item.version, 1);
        assert.equal(item.passages[0].role, "primary");
        assert(!item.passages[0].opening);
        assert(item.passages[0].content.includes(locations[i]));
        assert(item.passages.length >= 2 && item.passages.length <= 3);
        for (const p of item.passages) {
          assert.equal([...logbook(locations[i])].slice(p.start, p.end).join(""), p.content);
          assert(!p.content.includes(locations[1 - i]));
        }
      }
      return rows;
    };
    const current = await extract("current");
    const [a, b2] = current;
    const articles = reading.getByRole("article");
    await articles.nth(1).waitFor();
    assert.equal(await articles.count(), 2);
    const checkbox = (item, hit) => reading.getByLabel("勾选第 " + item.slot + " 份第 " + hit.passage + " 段", { exact: true });
    for (const row of current) {
      const article = articles.nth(row.slot - 1);
      assert.equal(await article.locator("blockquote").first().textContent(), row.passages[0].content);
      const spot = article.locator(".comparison-spot").first();
      assert((await spot.locator("p").textContent()).includes(locations[row.slot - 1]));
      const phrase = await spot.locator("mark").textContent();
      assert(prompt.includes(phrase) && row.passages[0].content.includes(phrase));
      assert(await checkbox(row, row.passages[0]).isChecked());
    }
    await scan("Comparison by source, before expanding");
    await q(".work-toast").waitFor({ state: "hidden" });
    await capture(page, "comparison-desk");
    const label = "第 1 份第 " + a.passages[0].passage + " 段全文";
    await b("展开" + label, reading).click();
    const text = articles.first().locator("blockquote").first();
    assert(await text.evaluate((el) => el.scrollHeight <= el.clientHeight + 1));
    await b("收起" + label, reading).click();
    await articles.first().locator("summary").first().click();
    const companion = a.passages[1];
    assert(!(await checkbox(a, companion).isChecked()));
    await checkbox(a, companion).check();
    await checkbox(a, a.passages[0]).uncheck();
    await checkbox(b2, b2.passages[0]).uncheck();
    // Keep the user's real clipboard unchanged, including during local browser validation.
    await page.evaluate(() => {
      Object.defineProperty(navigator, "clipboard", {
        configurable: true,
        value: { writeText: async (text) => { window.lastTestCopy = text; } },
      });
    });
    await b("复制勾选原文", reading).click();
    await page.waitForFunction(() => typeof window.lastTestCopy === "string");
    assert.equal(await page.evaluate(() => window.lastTestCopy), companion.content);
    const go = b("打开第 1 份第 " + companion.passage + " 段原文", reading);
    await go.focus();
    await page.keyboard.press("Enter");
    const marks = q(".document-reader mark");
    await marks.first().waitFor();
    assert.equal((await marks.allTextContents()).join(""), companion.content);
    await page.keyboard.press("Escape");
    await marks.first().waitFor({ state: "hidden" });
    await reading.waitFor();
    await page.waitForFunction(() => document.activeElement?.getAttribute("aria-label")?.startsWith("打开第 "));
    assert(await go.evaluate((el) => el === document.activeElement));
    assert(await checkbox(a, companion).isChecked());
    await page.setViewportSize({width: 320, height: 700});
    await page.emulateMedia({colorScheme: "dark"});
    await scan("Comparison in expanded state at 320px");
    await b("跳到第 2 份 " + b2.title, reading).click();
    assert(await articles.nth(1).evaluate((el) => document.activeElement === el));
    assert(await articles.nth(1).locator(".comparison-spot").first().evaluate((el) => {
      const box = el.getBoundingClientRect();
      return box.top > 0 && box.bottom <= innerHeight;
    }));
    await capture(page, "comparison-narrow");
    const first = await extract("first");
    assert.deepEqual(first, current);
    await b("本地提问草稿", reading).click();
    await q("#chat-input").waitFor();
    await page.waitForFunction((value) => document.querySelector("#chat-input")?.value === value, prompt);
    assert.equal(await q(".message.assistant").count(), 0);
    assert.deepEqual(chats, []);
    await page.setViewportSize({width: 1380, height: 840});
    await b(/选择模型，本地摘录/).waitFor();
    assert.equal(calls().length, start);
    await b("发送消息").click();
    const response = q(".message.assistant").first();
    await response.locator(".message-actions").waitFor();
    const answer = await response.innerText();
    assert(locations.every((site) => answer.includes(site)));
    assert(!answer.includes("只用于检查管理范围"));
    assert.equal(await response.locator(".citation-list details").count(), 2);
    assert.deepEqual(chats, ["POST"]);
    assert.equal(calls().length, start);
    await capture(page, "comparison-local-answer");
    await b("资料库").click();
    await q(".source-card").first().waitFor();
    assert.equal(await rack.count(), 0);
    console.log("PASS cross-search selection isolated from management, code-point navigation, narrow view, optional local draft");
  } catch (error) {
    await capture(page, "comparison-failure");
    throw error;
  } finally {
    await ctx.close();
  }
}
