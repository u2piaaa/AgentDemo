// Exercise dated and former offices in one isolated note, using the real indexer.
import assert from "node:assert/strict";

const lines = [
  "Ira Halefield is the head of House Halefield during the Ember War.",
  "Lysa Halefield was the head of House Halefield.",
  "Rena Halefield is the current head of House Halefield.",
  "Ira Halefield is the head of the Lantern Guild during the Ember War.",
  "黎雾·灯杉（Li Wushan）是历史上的一位雾杉城公爵和灯杉家族族长。",
  "使者与总督会晤，随后动身前往白岸。"
];
const period = "仅说明原文所述时期的职务，任期起止及此后情况需另查。";
const former = "原文说明曾任此职，不能据此判断目前是否在任。";
const grouped = "历史与期间任职";

export async function writeAnnals({ page, b, q }) {
  await b("写笔记").click();
  const dialog = q("dialog");
  await dialog.getByLabel("标题", { exact: true }).fill("古港年鉴");
  await dialog.getByLabel("正文", { exact: true }).fill(lines.join("\n"));
  await dialog.getByLabel("标签", { exact: true }).fill("年鉴");
  await b("保存", dialog).click();
  await q(".document-reader").waitFor();
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "hidden" });
}

export async function checkTenure({ page, path, scan, capture, b, q }) {
  // The preceding bookmark test leaves an invalid route. Enter the space afresh.
  await page.goto(path + "view=graph");
  await q(".body-count").filter({ hasText: "2 / 2" }).waitFor();
  if (await q('html[data-theme="dark"]').count()) await b("切换主题").click();
  await writeAnnals({ page, b, q });
  await q(".body-count").filter({ hasText: "3 / 3" }).waitFor();

  const show = async (focus = "") => {
    const params = new URLSearchParams({ view: "graph", tag: "年鉴" });
    if (focus) params.set("focus", focus);
    const [reply] = await Promise.all([
      page.waitForResponse(res => {
        const u = new URL(res.url());
        return u.pathname === "/api/workspace/body-map" &&
          u.searchParams.get("tag") === "年鉴" && (u.searchParams.get("focus") || "") === focus;
      }),
      page.goto(path + params),
    ]);
    assert.equal(reply.status(), 200);
    const data = await reply.json();
    assert.equal(data.total, 1);
    assert.equal(data.ready, 1);
    return data;
  };
  const overview = await show();
  assert.ok(overview.nodes.some(n => n.id === "person:黎雾·灯杉"));
  assert.ok(!overview.nodes.some(n => n.label === "会晤"));
  const expected = [
    ["person:ira halefield", "时任族长", "house:house halefield"],
    ["person:lysa halefield", "曾任族长", "house:house halefield"],
    ["house:house halefield", "现任族长", "person:rena halefield"],
    ["person:ira halefield", "当时任职于", "group:lantern guild"],
    ["person:黎雾·灯杉", "曾任族长", "house:灯杉家族"],
  ];
  for (const [i, [left, label, right]] of expected.entries()) {
    const item = overview.edges.find(e => e.left === left && e.predicate === label && e.right === right);
    assert.ok(item && !item.inferred, label + " must keep the original direction");
    assert.equal(item.evidence[0].excerpt, lines[i]);
  }

  const type = page.getByLabel("关系类型", { exact: true });
  const region = name => page.getByRole("region", { name, exact: true });
  const panel = region("正文依据");
  const trail = region("沿途依据");
  const now = b("查看关系依据 House Halefield 现任族长 Rena Halefield");
  const then = b("查看关系依据 Ira Halefield 时任族长 House Halefield");
  const before = b("查看关系依据 Lysa Halefield 曾任族长 House Halefield");
  const hire = b("查看关系依据 Ira Halefield 当时任职于 Lantern Guild");
  const exact = (container, phrase) => container.getByText(phrase, { exact: true });
  await show("house:house halefield");
  await now.waitFor();
  await type.selectOption({ label: grouped });
  await then.waitFor();
  await before.waitFor();
  assert.equal(await now.count(), 0);
  assert.equal(await b("选择实体 Rena Halefield").count(), 0);
  await before.click();
  await exact(panel, former).waitFor();
  assert.equal(await panel.locator("blockquote").first().textContent(), lines[1]);
  await b("返回关系列表").click();
  await then.click();
  await exact(panel, period).waitFor();
  assert.equal(await panel.locator("blockquote").first().textContent(), lines[0]);
  await q(".work-toast").waitFor({ state: "hidden" });
  await scan("Time-qualified office evidence");
  await q(".body-atlas").evaluate(el => el.scrollIntoView({ block: "center" }));
  await capture(page, "tenure-family");
  await q('[data-entity="person:ira halefield"]').click();
  await b("回到 House Halefield").waitFor();
  await hire.waitFor();
  assert.equal(await type.inputValue(), "");
  await b("沿途依据").click();
  const first = trail.getByRole("article", { name: "第 1 步" });
  await exact(first, period).waitFor();
  await exact(first, "反向查看").waitFor();
  assert.equal(await first.locator(".trail-verb").textContent(), "时任族长");
  assert.equal(await first.locator("blockquote").textContent(), lines[0]);
  await type.selectOption("当时任职于");
  await hire.waitFor();
  assert.equal(await then.count(), 0);
  await hire.click();
  await exact(panel, period).waitFor();
  await b("打开原文 古港年鉴 第1版", panel).click();
  const marks = q(".document-reader mark");
  await marks.first().waitFor();
  assert.equal((await marks.allTextContents()).join(""), lines[3]);
  await page.keyboard.press("Escape");
  await marks.first().waitFor({ state: "hidden" });
  await page.setViewportSize({ width: 360, height: 800 });
  await q('[data-entity="group:lantern guild"]').click();
  await b("回到 Ira Halefield").waitFor();
  if (await b("沿途依据").getAttribute("aria-expanded") === "false") await b("沿途依据").click();
  const second = trail.getByRole("article", { name: "第 2 步" });
  await exact(second, period).waitFor();
  assert.equal(await second.locator("blockquote").textContent(), lines[3]);
  assert.equal(await second.locator(".trail-verb").textContent(), "当时任职于");
  assert.equal(await exact(second, "反向查看").count(), 0);
  assert.equal(await type.getByRole("option", { name: grouped }).count(), 0);
  await trail.evaluate(el => el.scrollIntoView({ block: "start" }));
  await scan("Narrow historical offices and reverse trail");
  await capture(page, "tenure-trail");
  await b("回到 House Halefield").click();
  await now.waitFor();
  assert.equal(await type.inputValue(), "");
  await page.setViewportSize({ width: 1366, height: 858 });
  console.log("PASS office period, past and current, verb exclusion, source highlight, reverse trail and narrow return");
}
