// Run only against verify_release.py's disposable Windows profile.
import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { join } from "node:path";
import { chromium } from "playwright-core";
import app from "../package.json" with { type: "json" };
import { AxeBuilder } from "@axe-core/playwright";
import { draftGraph, knowledge } from "./knowledge.mjs";
import { installedRemote } from "./installed-remote.mjs";
import { checkGraphRecall } from "./graph-recall.mjs";

const [origin, phase = "first"] = process.argv.slice(2);
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+\/$/);
assert(!["5173", "8000"].includes(new URL(origin).port));
assert(["first", "upgrade", "restored"].includes(phase));
const browser = await chromium.launch(
  process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : { channel: "chrome" },
);
const errors = [];
const launch = "Offline fixture " + new URL(origin).port;
const button = (name, root) => root.getByRole("button", { name, exact: true });

async function view(desktop) {
  const context = await browser.newContext({
    locale: "zh-CN",
    viewport: { width: 1270, height: 810 },
    ...(desktop ? { userAgent: "Mozilla/5.0 Chrome/138.0 AgentDemoDesktop/" + app.version } : {}),
  });
  const page = await context.newPage();
  page.setDefaultTimeout(14000);
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route(/^https?:/, (route) => {
    if (route.request().url().startsWith(origin)) return route.continue();
    errors.push("Unexpected external request");
    return route.abort();
  });
  page.on("response", (r) => {
    if (r.status() >= 500) errors.push(r.status());
  });
  await page.addInitScript(() => {
    const watch = new MutationObserver(() => {
      if (document.querySelector("#auth-username, #auth-password")) window.loginAppeared = true;
    });
    watch.observe(document, { subtree: true, childList: true });
  });
  await page.goto(origin);
  return page;
}

async function checkSession(page) {
  assert.equal(await page.evaluate(() => Boolean(window.loginAppeared)), false);
  assert.equal(await page.evaluate(() => localStorage.getItem("agent_auth_token")), null);
  assert.equal(await page.locator('[aria-label="退出登录"]').count(), 0);
}

async function scan(page, name) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
    .analyze();
  assert.deepEqual(violations.map((v) => [v.id, v.nodes.map((n) => n.target)]), [], name);
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name);
}

async function picture(page, name) {
  const directory = process.env.AGENTDEMO_QA_PICTURES;
  if (directory) await page.screenshot({ path: join(directory, name + ".png"), animations: "disabled" });
}

async function localAnswer(page) {
  await page.locator(".message.assistant").filter({ hasText: "Pine-372" }).waitFor();
  await page.locator(".user-chip strong").filter({ hasText: "本地工作区" }).waitFor();
  await checkSession(page);
}

async function unlock(page, password) {
  await page.locator("#launch").fill(password);
  await button("解锁工作区", page).click();
}

async function setPassword(page, password, current) {
  await button(current ? "修改启动密码" : "设置启动密码", page).click();
  if (current) await page.getByLabel("当前启动密码").fill(current);
  await page.getByLabel("新启动密码").fill(password);
  await page.getByLabel("再次输入启动密码").fill(password);
  await button("保存启动密码", page).click();
  await page.locator(".identity-form").waitFor({ state: "hidden" });
  await button("修改启动密码", page).waitFor();
}

async function first(page) {
  const q = (selector) => page.locator(selector);
  const b = (name, root = page) => button(name, root);
  await q("#chat-input").waitFor();
  await b("选择模型，本地摘录").waitFor();
  await checkSession(page);
  await scan(page, "New local workspace");
  await picture(page, "empty-home");
  await draftGraph(page, { scan, picture });
  await b("已有账号？关联原有资料").click();
  await b("设置启动密码").waitFor();
  await picture(page, "account-settings");
  const services = q(".model-services");
  await services.locator(".service-state").first().waitFor();
  assert.equal(await services.locator(".service-role").count(), 8);
  assert.equal(await services.locator(".service-state.invalid").count(), 0);
  assert.equal(await services.locator(".service-role:not([data-service=mcp]) .service-state.active").count(), 0);
  assert.match(await services.locator("[data-service=mcp] summary").innerText(), /fetch/);
  await services.evaluate((node) => node.scrollIntoView({ block: "center" }));
  await scan(page, "Service settings");
  await picture(page, "model-services");
  await b("返回对话").click();
  await b("选择模型，本地摘录").click();
  const link = page.getByRole("link", { name: "打开模型设置" });
  assert.equal(await link.getAttribute("href"), origin + "#setup-models");
  await scan(page, "First model choice");
  await page.keyboard.press("Escape");
  await b("导入资料").click();
  await q("dialog input[type=file]").first().setInputFiles({
    name: "候机记录.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("松林航空航班确认编号为 Pine-372，上午十点半在三号登机口集合。"),
  });
  await b("导入 1 份").click();
  await b("完成", q("dialog")).click();
  await q("dialog").waitFor({ state: "hidden" });
  await q("#chat-input").fill("松林航空航班确认编号");
  await b("发送消息").click();
  await q(".message.assistant > .message-actions").waitFor();
  await localAnswer(page);
  await scan(page, "Offline excerpt");
  await picture(page, "empty-answer");
  await q(".citation-list details").first().locator("summary").click();
  await b("在原文中定位").first().click();
  await q("dialog mark").waitFor();
  assert.match(await q("dialog").innerText(), /Pine-372/);
  await page.keyboard.press("Escape");
  await q("dialog").waitFor({ state: "hidden" });
  const web = await view(false);
  await localAnswer(web);
  await button("选择模型，本地摘录", web).click();
  const signal = web.waitForResponse((response) => response.url() === origin + "api/auth/local/model-settings");
  await button("打开模型设置", web).click();
  const request = await signal;
  assert.equal(request.status(), 204);
  assert.equal(request.request().postData(), "{}");
  assert.equal((await request.body()).length, 0);
  await web.keyboard.press("Escape");
  // Reload more than the normal per-account session cap without evicting the desktop.
  for (let n = 0; n < 6; n++) {
    await web.reload();
    await localAnswer(web);
  }
  await web.locator("#chat-input").fill("private draft on web");
  assert.equal(await q("#chat-input").inputValue(), "");
  await q(".user-chip").click();
  await setPassword(page, launch);
  await web.locator("#launch").waitFor();
  assert.equal(await web.locator("#chat-input").count(), 0);
  await scan(web, "Launch password");
  await unlock(web, "synthetic mismatch");
  await web.getByRole("alert").filter({ hasText: "启动密码不正确" }).waitFor();
  await unlock(web, launch);
  await localAnswer(web);
  await b("立即锁定", q(".local-identity")).click();
  await Promise.all([page, web].map(async (p) => {
    await p.locator("#launch").waitFor();
    assert.equal(await p.locator(".message, #chat-input, .user-chip").count(), 0);
    await checkSession(p);
  }));
  await page.reload();
  await q("#launch").waitFor();
  await checkSession(page);
  console.log("PASS local start, shared history, imports, quotes, private drafts and coordinated lock");
}

async function upgrade(page) {
  await page.locator("#launch").waitFor();
  await checkSession(page);
  await unlock(page, launch);
  await localAnswer(page);
  // verify_release.py uses the new installation here even when the first phase used a previous release.
  await installedRemote(page);
  await localAnswer(page);
  await page.locator(".user-chip").click();
  await page.getByRole("region", {name: "远程访问"}).getByText("已关闭", {exact: true}).waitFor();
  const locked = await view(false);
  await locked.locator("#launch").waitFor();
  const updated = launch + " changed";
  await setPassword(page, updated, launch);
  await button("关闭启动密码", page).click();
  await page.getByLabel("当前启动密码").fill(updated);
  await button("确认关闭启动密码", page).click();
  await button("设置启动密码", page).waitFor();
  await page.locator(".service-state.active").first().waitFor();
  assert.equal(await page.locator(".service-role:not([data-service=mcp]) .service-state.active").count(), 5);
  assert.doesNotMatch(await page.locator(".model-services").innerText(), /test-\d+|Bearer test|\/main/);
  await locked.bringToFront();
  await localAnswer(locked);
  await locked.context().close();
  await page.reload();
  await button("设置启动密码", page).waitFor();
  await checkSession(page);

  // Set up a legacy account only in this disposable database.
  const username = "former_" + randomBytes(6).toString("hex");
  const password = randomBytes(24).toString("hex");
  const registration = await page.request.post(origin + "api/auth/register", { data: { username, password } });
  assert(registration.ok());
  const { token } = await registration.json();
  const create = await page.request.post(origin + "api/conversations", {
    data: { title: "原账号中的合成记录" }, headers: { Authorization: "Bearer " + token },
  });
  assert(create.ok());
  const web = await view(false);
  await localAnswer(web);
  await web.locator("#chat-input").fill("draft from previous owner");
  await button("关联已有账号", page).click();
  await page.setViewportSize({ width: 375, height: 740 });
  await scan(page, "Narrow account form");
  await page.getByLabel("原账号用户名").fill(username);
  await page.getByLabel("原账号密码").fill("invalid fixture password");
  await button("确认关联", page).click();
  await page.getByRole("alert").filter({ hasText: "账号或密码不正确" }).waitFor();
  await page.getByLabel("原账号密码").fill(password);
  await button("确认关联", page).click();
  await page.locator(".identity-form").waitFor({ state: "hidden" });
  await page.setViewportSize({ width: 1270, height: 810 });
  for (const p of [page, web]) {
    await p.locator(".user-chip strong").filter({ hasText: username }).waitFor();
    await p.locator("nav").getByText("原账号中的合成记录").first().waitFor();
    assert.equal(await p.locator("#chat-input").inputValue(), "");
    assert.equal(await p.getByText("Pine-372", { exact: false }).count(), 0);
    await checkSession(p);
  }
  console.log("PASS upgrade, startup password rotation, removal and verified cross-window account linking");
}

async function restored(page) {
  await page.locator(".user-chip strong").filter({ hasText: /^former_/ }).waitFor();
  await page.locator("nav").getByText("原账号中的合成记录").first().waitFor();
  await page.locator(".user-chip").click();
  await button("返回本地工作区", page).click();
  await button("确认返回本地工作区", page).click();
  await localAnswer(page);
  await page.reload();
  await localAnswer(page);
  assert.equal(await page.getByText("原账号中的合成记录").count(), 0);
  console.log("PASS reinstallation, persisted association and original local history after unlink");
  await knowledge(page, { view, scan, picture });
  await checkGraphRecall({
    open: async () => {
      const other = await view(true);
      const b = (name, root = other) => root.getByRole("button", { name, exact: typeof name === "string" });
      const q = sel => other.locator(sel);
      const send = async text => {
        await q("#chat-input").fill(text);
        await b("发送消息").click();
      };
      return { page: other, ctx: other.context(), q, b, send, scan: name => scan(other, name) };
    },
    file: (name, content) => ({ name, buffer: Buffer.from(content), mimeType: "text/plain" }),
    capture: picture,
  });
}

try {
  const page = await view(true);
  await ({ first, upgrade, restored })[phase](page);
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
