// Run only against the disposable, model-free account server. Never log a
// Playwright error or request body: even its call trace can contain a password.
import { randomBytes } from "node:crypto";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { createInterface } from "node:readline";
import { chromium } from "playwright-core";

let stage = "arguments";
let status = 0;
let browser;
function check(value) {
  if (!value) throw new Error(stage);
}

async function run() {
  const target = process.argv[2];
  const pin = process.env.SERVER_TEST_TLS_PIN;
  const isolated = pin ? /^https:\/\/workspace\.example\.test:[1-9]\d{3,4}$/
    : /^http:\/\/127\.0\.0\.1:[1-9]\d{3,4}\/?$/;
  check(process.argv.length === 3 && isolated.test(target));
  if (pin) check(/^[A-Za-z0-9+/]{43}=$/.test(pin));
  const { origin, port, host } = new URL(target);
  check(Number(port) >= 1024 && !["8000", "5173"].includes(port));
  const lines = createInterface({ input: process.stdin, terminal: false, crlfDelay: Infinity });
  const { value } = await lines[Symbol.asyncIterator]().next();
  lines.close();
  const { username, password } = JSON.parse(value);
  check(typeof username === "string" && username && typeof password === "string" && password);

  stage = "browser";
  browser = await chromium.launch({
    ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : { channel: "chrome" }),
    args: pin ? [
      "--no-proxy-server", "--host-resolver-rules=MAP workspace.example.test 127.0.0.1, MAP * ~NOTFOUND",
      "--ignore-certificate-errors-spki-list=" + pin,
    ] : ["--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
  });
  const narrow = { width: 320, height: 740 };
  const context = await browser.newContext({ locale: "zh-CN", viewport: narrow, serviceWorkers: "block" });
  let unexpected = false;
  await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (url.origin === origin && !/^\/(?:api\/auth\/(?:local|register)|visit)(?:\/|$)/.test(url.pathname)) {
      return route.continue();
    }
    unexpected = true;
    return route.abort();
  });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  page.on("pageerror", () => { unexpected = true; });
  page.on("response", (res) => {
    if (res.status() >= 500 || res.status() === 429) status = res.status();
  });
  const button = (name, root = page) => root.getByRole("button", { name, exact: true });
  const response = (path, method = "GET") => page.waitForResponse(res =>
    res.url() === origin + "/api/" + path && res.request().method() === method);
  const post = async (path, action) => {
    const [res] = await Promise.all([response(path, "POST"), action.click()]);
    if (!res.ok()) status = res.status();
    check(res.ok());
    return res;
  };
  const picture = async (name) => {
    check(!unexpected && !status);
    check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth &&
      [...document.querySelectorAll(".auth-panel, .work-scroll")].every(el => el.scrollWidth <= el.clientWidth + 1) &&
      !document.querySelector("#auth-password")?.value));
    const dir = process.env.AGENTDEMO_QA_REPORT_DIR;
    if (!dir) return;
    mkdirSync(dir, { recursive: true });
    await page.screenshot({ path: join(dir, "server-" + name + ".png"), animations: "disabled" });
  };
  const signIn = async () => {
    await page.getByRole("heading", { name: "登录服务器工作区" }).waitFor();
    check(new URL(page.url()).origin === origin);
    await page.getByText(host, { exact: true }).waitFor();
    await page.getByText(/账号由部署者创建。对话和资料保存在当前服务器，共享模型由部署者配置/).waitFor();
    check(!await page.locator(".auth-tabs, .auth-device").count() && !await button("注册").count());
    check(!await page.locator("#auth-password").inputValue());
  };
  const settings = async () => {
    await page.locator(".user-chip").click();
    const server = page.getByRole("region", { name: "当前服务器" });
    await server.getByText(host, { exact: true }).waitFor();
    check((await server.innerText()).includes("对话和资料保存在当前服务器"));
    await page.getByText(/当前未配置对话模型/).waitFor();
    await button("使用原文摘录").waitFor();
    check(!await page.locator(".remote-access, .local-access, .service-template, .native-settings").count());
    check(!/远程访问|本机访问|启动密码|关联账号|系统托盘/.test(await page.locator(".settings-stack").textContent()));
    for (const id of ["primary", "secondary", "search"]) {
      const state = page.locator(`[data-service="${id}"] .service-state`);
      check(["未接入", "已停用"].includes(await state.innerText()));
    }
  };

  stage = "server status";
  const [auth] = await Promise.all([response("auth/status"), page.goto(origin)]);
  const mode = await auth.json();
  check(auth.ok() && mode.server === true && mode.registration === false && mode.required === false && !mode.local);
  stage = "narrow sign-in";
  await signIn();
  await picture("login-narrow");
  stage = "login";
  await page.locator("#auth-username").fill(username);
  await page.locator("#auth-password").fill(password);
  const [models] = await Promise.all([response("workspace/models"), post("auth/login", button("进入工作区"))]);
  const catalog = await models.json();
  check(models.ok() && catalog.models.length === 1 && catalog.models[0].id === "local" && !catalog.search?.configured);
  await button("选择模型，原文摘录").waitFor();
  await page.setViewportSize({ width: 1366, height: 840 });

  stage = "server settings";
  await settings();
  await picture("settings");
  stage = "import disclosure";
  const dialog = page.locator("dialog");
  await button("导入项目文档").click();
  await dialog.getByText(/文件会上传到当前服务器/).waitFor();
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "hidden" });

  stage = "save note";
  const term = "WISP-" + randomBytes(4).toString("hex");
  const evidence = "LAMP-" + randomBytes(4).toString("hex");
  await button("资料库").click();
  await button("写笔记").click();
  await dialog.getByLabel("标题", { exact: true }).fill("虚构信标登记");
  await dialog.getByLabel("正文", { exact: true }).fill(`巡检记录 ${term} 的信标编号为 ${evidence}。`);
  await post("workspace/items", button("保存", dialog));
  await dialog.locator(".document-reader").filter({ hasText: evidence }).waitFor();
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "hidden" });

  stage = "excerpt request";
  await button("返回对话").click();
  await button("选择模型，原文摘录").waitFor();
  await page.locator("#chat-input").fill(`巡检记录 ${term} 的信标编号是什么？`);
  const stream = await post("conversations/chat/stream", button("发送消息"));
  check(stream.headers()["content-type"]?.startsWith("text/event-stream"));
  const ids = stream.request().postDataJSON().workspace?.model_ids;
  check(ids?.length === 1 && ids[0] === "local");
  stage = "answer from note";
  const answer = page.locator(".message.assistant .markdown-body blockquote").filter({ hasText: evidence }).first();
  await answer.waitFor();
  await button("发送消息").waitFor();
  await page.locator(".message.assistant .trace-scope").getByText("原文摘录", { exact: true }).waitFor();
  await picture("excerpt");

  stage = "restore session";
  const [restored] = await Promise.all([response("auth/me"), page.reload()]);
  check(restored.ok());
  await answer.waitFor();
  await page.setViewportSize(narrow);
  stage = "narrow settings";
  await button("打开导航").click();
  await settings();
  await picture("settings-narrow");
  stage = "sign out";
  await button("打开导航").click();
  await post("auth/logout", button("退出登录"));
  await signIn();
  check(await page.evaluate(() => !localStorage.getItem("agent_auth_token") && !localStorage.getItem("agent_access_token")));
  await page.reload();
  await signIn();
  check(!unexpected && !status);
}

try {
  await run();
  console.log("PASS server login, isolated settings, note, local excerpt, restore, narrow layout and logout");
} catch {
  console.error("FAIL server browser at " + stage + (status ? " HTTP " + status : ""));
  process.exitCode = 1;
} finally {
  await browser?.close();
}
