// Called by verify_release.py against its newly installed, disposable Windows profile.
import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { chromium } from "playwright-core";
import { AxeBuilder } from "@axe-core/playwright";

const origin = process.argv[2];
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+\/$/);
assert(!["5173", "8000"].includes(new URL(origin).port));
const browser = await chromium.launch(
  process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : { channel: "chrome" },
);
const errors = [];
try {
  const context = await browser.newContext({
    locale: "zh-CN",
    viewport: { width: 1270, height: 810 },
    userAgent: "Mozilla/5.0 Chrome/138.0 AgentDemoDesktop/1.0",
  });
  const page = await context.newPage();
  page.setDefaultTimeout(12000);
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route(/^https?:/, (route) => {
    if (route.request().url().startsWith(origin)) return route.continue();
    errors.push("Unexpected external request");
    return route.abort();
  });
  page.on("response", (r) => {
    if (r.status() >= 500) errors.push(r.status());
  });
  const button = (name, root = page) => root.getByRole("button", { name, exact: true });
  const q = (selector) => page.locator(selector);
  const scan = async (name) => {
    const { violations } = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
      .analyze();
    assert.deepEqual(violations.map((v) => [v.id, v.nodes.map((n) => n.target)]), [], name);
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name);
  };

  await page.goto(origin);
  await button("注册").click();
  await q("#auth-username").fill("local_" + randomBytes(6).toString("hex"));
  await q("#auth-password").fill(randomBytes(24).toString("hex"));
  await button("创建账户").click();
  await button("选择模型，本地摘录").click();
  const link = page.getByRole("link", { name: "打开模型设置" });
  assert.equal(await link.getAttribute("href"), origin + "#setup-models");
  await scan("First model choice");
  await page.keyboard.press("Escape");
  await button("导入资料").click();
  await q("dialog input[type=file]").first().setInputFiles({
    name: "候机记录.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("松林航空航班确认编号为 Pine-372，上午十点半在三号登机口集合。"),
  });
  await button("导入 1 份").click();
  await button("完成", q("dialog")).click();
  await q("dialog").waitFor({ state: "hidden" });
  await q("#chat-input").fill("松林航空航班确认编号");
  await button("发送消息").click();
  await q(".message.assistant > .message-actions").waitFor();
  assert.match(await q(".message.assistant").innerText(), /Pine-372/);
  await scan("Offline excerpt");
  await q(".citation-list details").first().locator("summary").click();
  await button("在原文中定位").first().click();
  await q("dialog mark").waitFor();
  assert.match(await q("dialog").innerText(), /Pine-372/);
  assert.deepEqual(errors, []);
  console.log("PASS offline onboarding, model menu, import, local quote and original source");
} finally {
  await browser.close();
}
