// Runs against two disposable notes with the same family name but different estates.
import assert from "node:assert/strict";

export async function singleSource({ page, path, first, other, scan, capture, b, q }) {
  const focus = "house:银隼家族";
  const base = path + new URLSearchParams({ view: "graph", focus });
  const region = page.getByRole("region", { name: "单篇范围", exact: true });
  const body = q(".body-panel");
  const history = [];
  const observed = (req) => {
    const url = new URL(req.url());
    if (/\/api\/workspace\/body-(map|index)$/.test(url.pathname)) history.push(url);
  };
  await page.setViewportSize({width: 1366, height: 858});
  await page.goto(base);
  await first.waitFor();
  await other.waitFor();
  await first.click();
  const card = q(".atlas-source").filter({ hasText: "初版·航海志" });
  await card.waitFor();
  const source = b("只看此文", card);
  await source.focus();
  const request = (ver) => page.waitForResponse((r) => {
    const u = new URL(r.url());
    return u.pathname === "/api/workspace/body-map" && u.searchParams.get("item_version") === String(ver);
  });
  page.on("request", observed);
  try {
    const [response] = await Promise.all([request(1), page.keyboard.press("Enter")]);
    assert.equal(response.status(), 200);
    const data = await response.json();
    const id = new URL(response.url()).searchParams.get("item_id");
    assert.match(id, /^[0-9a-f-]{36}$/);
    assert.deepEqual(data.source, {item_id: id, title: "初版·航海志", version: 1});
    assert.equal(data.total, 1);
    assert.equal(data.ready, 1);
    for (const row of [...data.nodes, ...data.edges]) {
      assert.ok(row.evidence.length > 0);
      assert.ok(row.evidence.every(e => e.item_id === id && e.version === 1));
    }
    const reset = b("解除单篇限制", region);
    await region.filter({hasText: "初版·航海志"}).waitFor();
    await first.waitFor();
    assert.equal(await other.count(), 0);
    assert.doesNotMatch(await body.innerText(), /松竹堡|改编·航海志/);
    await scan("Single-document graph");
    await capture(page, "single-source-graph");
    await page.evaluate(() => {
      Object.defineProperty(navigator, "clipboard", { configurable: true, value: {
        writeText: async (s) => { window.sourceLink = s; },
      } });
    });
    await b("复制本机定位链接").click();
    const link = await page.evaluate(() => window.sourceLink);
    assert.equal(link, base + "&item_id=" + id + "&item_version=1");
    await q('[data-entity="place:雨鸣堡"]').click();
    await b("查看关系依据 雨鸣堡 位于 雾枝郡").waitFor();
    await b("沿途依据").click();
    const trail = page.getByRole("region", {name: "沿途依据", exact: true});
    await trail.waitFor();
    assert.match(await trail.innerText(), /初版·航海志/);
    assert.doesNotMatch(await trail.innerText(), /松竹堡|改编·航海志/);
    await b("主题词云").click();
    await q('.atlas-word[data-entity="house:银隼家族"]').waitFor();
    await region.filter({hasText: "初版·航海志"}).waitFor();
    await b("切换主题").click();
    await page.locator('html[data-theme="dark"]').waitFor();
    await page.setViewportSize({width: 320, height: 740});
    const [opened] = await Promise.all([request(1), page.goto(link)]);
    assert.equal(opened.status(), 200);
    await first.waitFor();
    await reset.waitFor();
    assert.equal(await other.count(), 0);
    await q(".work-toast").waitFor({state:"hidden"});
    await region.evaluate(el => el.scrollIntoView({block: "start"}));
    await scan("Narrow local source link");
    await capture(page, "single-source-narrow");
    const [invalid] = await Promise.all([request(2), page.goto(link.slice(0, -1) + "2")]);
    assert.equal(invalid.status(), 404);
    await reset.waitFor();
    await q(".body-panel .busy-line").waitFor({ state: "hidden" });
    assert.doesNotMatch(await body.innerText(), /初版·航海志|松竹堡|雨鸣堡|改编·航海志/);
    assert.equal(await b(/用这 .* 份资料提问/).count(), 0);
    assert.ok(history.length >= 4);
    assert.ok(history.every(u => u.pathname.endsWith("/body-map") && u.searchParams.get("item_id") === id));
    await reset.click();
    await first.waitFor();
    await other.waitFor();
    await region.waitFor({state: "hidden"});
    const before = history.length;
    await page.goto(link.replace(/&item_version=1$/, ""));
    await page.getByRole("alert").filter({hasText: "图谱定位链接无效或不完整"}).waitFor();
    assert.equal(await body.count(), 0);
    assert.equal(history.length, before, "A damaged bookmark must not read the full collection");
    console.log("PASS single-source graph, path, cloud, narrow link, stale version and explicit release");
  } finally {
    page.off("request", observed);
    // This isolated browser context is closed immediately after the test.
    await page.setViewportSize({width: 1366, height: 858});
  }
}
