// Integration check for backend/scripts/check_remote.py. All URLs resolve to this test only.
import { chromium } from "playwright-core";
import { AxeBuilder } from "@axe-core/playwright";
import assert from "node:assert/strict";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";

const [local, relay, visitor, pin] = process.argv.slice(2);
for (const port of [local, relay, visitor]) assert.match(port || "", /^\d{4,5}$/);
assert.match(pin || "", /^[a-zA-Z0-9/+]{43}=$/);
const publicOrigin = "https://visit.example.test:" + relay;
const localOrigin = "http://127.0.0.1:" + local;
const snapshots = process.env.AGENTDEMO_QA_REPORT_DIR;
if (snapshots) mkdirSync(snapshots, {recursive:true});
const browser = await chromium.launch({
  ...(process.env.CHROME_PATH ? {executablePath:process.env.CHROME_PATH} : {channel:"chrome"}),
  args: [
    "--no-proxy-server", "--host-resolver-rules=MAP visit.example.test 127.0.0.1",
    "--ignore-certificate-errors-spki-list="+pin,
  ],
});
const incidents = [];
const button = (p, name) => p.getByRole("button", {name, exact:true});
async function page(owner = false, scheme = "light") {
  const context = await browser.newContext({
    viewport: {width: 1366, height: 930}, locale:"zh-CN", colorScheme:scheme,
  });
  const current = await context.newPage();
  current.setDefaultTimeout(11000);
  current.on("pageerror", e => incidents.push(e.name + ": script error"));
  await current.route("**/*", async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== (owner ? localOrigin : publicOrigin)) {
      incidents.push("unexpected origin"); await route.abort(); return;
    }
    if (!owner && url.pathname.startsWith("/api/")) incidents.push("guest requested private path");
    await route.continue();
  });
  await current.goto(owner ? localOrigin : publicOrigin);
  return current;
}
async function shot(p, name, region) {
  if (snapshots) await (region || p).screenshot({
    path:resolve(snapshots, name + ".png"), animations:"disabled",
  });
}
async function layout(p, width, selector) {
  await p.setViewportSize({width,height:width === 320 ? 680 : 900});
  const section = p.locator(selector);
  await section.waitFor();
  assert(await section.evaluate(el => {
    const box=el.getBoundingClientRect();
    return box.left >= -1 && box.right <= innerWidth+1 &&
      el.scrollWidth <= el.clientWidth+1 && document.documentElement.scrollWidth<=innerWidth+1;
  }), selector + " overflow at " + width);
  const {violations} = await new AxeBuilder({page:p}).include(selector)
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  assert.deepEqual(violations.map(v=>[v.id, v.nodes.map(n=>n.target)]), []);
}
async function code(panel) {
  await button(panel,"显示安全码").click();
  const value = (await panel.locator(".remote-item code").last().textContent()).trim();
  assert(/^[A-Z2-7-]{29}$/.test(value), "Missing one-use code");
  await button(panel,"隐藏安全码").click();
  return value;
}
async function enter(p,value) {
  await p.getByLabel("安全码", {exact:true}).fill(value);
  await button(p,"进入访客空间").click();
}
async function interruptExit(guest) {
  // Delay a relay failure until Chrome proves that the page hid the material.
  const gate = Promise.withResolvers();
  await guest.route(publicOrigin + "/visit/leave", async route => {
    await gate.promise;
    await route.fulfill({status:502, contentType:"text/html", body:"<h1>Relay error</h1>"});
  }, {times:1});
  guest.once("dialog", d => d.accept());
  try {
    await button(guest,"退出").click();
    await guest.getByRole("status").filter({hasText:"正在退出"}).waitFor();
    assert.equal(await guest.locator(".guest-shell").count(),0);
    assert.equal(await guest.getByLabel("资料正文").count(),0);
    assert.equal(await guest.getByLabel("输入问题").count(),0);
  } finally {
    gate.resolve();
  }
  await guest.getByRole("alert").filter({hasText:"未能确认服务端退出"}).waitFor();
  assert(!/Relay error|海棠项目/.test(await guest.locator("body").innerText()));
  await button(guest,"重试退出").waitFor();
}
async function assertRevoked(p) {
  const deadline = Date.now() + 4500;
  for (;;) {
    const status = await p.evaluate(async () => (await fetch("/", {cache:"no-store"})).status);
    if (status === 502 || status === 503) return;
    // Revocation takes effect before uvicorn finishes draining in-flight responses.
    console.log("Gateway after revoke (before shutdown)", status);
    assert.equal(status,410,"Visitor content available after revocation (HTTP " + status + ")");
    assert(Date.now() < deadline, "Visitor port was not released after revocation");
    await p.waitForTimeout(75);
  }
}
// Simulate only the connector responses. No quick-tunnel command may reach a service here.
async function checkTransport(host, panel) {
  const path = localOrigin + "/api/auth/local/remote/*";
  const setup = button(panel,"设置远程访问");
  const start = button(panel,"开启远程访问");
  const received = [];
  const status = {state:"off", connector:"ready", guests:0};
  const control = async route => {
    const request = route.request();
    const action = new URL(request.url()).pathname.split("/").at(-1);
    if (action === "start") {
      received.push(request.postDataJSON());
      status.state = "error";
      status.message = "Cloudflare 暂时限制申请临时地址（429）。";
    } else if (action !== "status") {
      incidents.push("unexpected connector action");
      return route.abort();
    }
    await route.fulfill({json:status});
  };
  await host.route(path,control);
  try {
    await setup.click();
    const details = panel.locator(".remote-transport");
    const toggle = details.locator("summary");
    await toggle.waitFor();
    assert(!await details.evaluate(el => el.open));
    await toggle.click();
    const transport = panel.getByRole("combobox",{name:"连接方式"});
    const consent = panel.getByRole("checkbox");
    assert.equal(await transport.inputValue(),"auto");
    await consent.check();
    await transport.selectOption("http2");
    assert(!await consent.isChecked() && await start.isDisabled());
    await layout(host,1366,".remote-access");
    await shot(host,"remote-transport",panel);
    await layout(host,320,".remote-access");
    assert.deepEqual(received,[]);
    await consent.check();
    await start.click();
    await panel.getByRole("alert").filter({hasText:"429"}).waitFor();
    await setup.click();
    await toggle.click();
    assert.equal(await transport.inputValue(),"auto");
    assert(!await consent.isChecked() && await start.isDisabled());
    assert.deepEqual(received,[{confirmed:true, mode:"quick", transport:"http2", minutes:15, model_id:"local"}]);
    await button(panel,"收起设置").click();
  } finally {
    await host.unroute(path,control);
    await host.setViewportSize({width:1366,height:930});
  }
  await button(panel,"刷新状态").click();
  await panel.getByText("已关闭", {exact:true}).waitFor();
  console.log("PASS mock connector, TCP consent reset, one explicit request, no retry or saved choice after 429");
}
async function choose(panel, model) {
  const start = button(panel,"设置远程访问");
  if (await start.isVisible()) await start.click();
  await panel.getByRole("radio", {name:"自管隧道"}).check();
  await panel.getByLabel("公开网址").fill(publicOrigin);
  await panel.getByLabel("本机转发端口").fill(visitor);
  await panel.getByLabel("访客模型").selectOption(model);
  const consent = panel.getByRole("checkbox");
  assert(!await consent.isChecked());
  assert(await button(panel,"开启远程访问").isDisabled());
  await consent.check();
}

try {
  const host = await page(true);
  await host.getByTitle("工作区设置").click();
  const panel = host.getByRole("region",{name:"远程访问"});
  await panel.getByText("已关闭", {exact:true}).waitFor();
  const identity = host.getByRole("region",{name:"账号与启动"});
  await button(identity,"设置启动密码").click();
  await host.getByLabel("新启动密码").fill("Guest session test 245");
  await host.getByLabel("再次输入启动密码").fill("Guest session test 245");
  await button(host,"保存启动密码").click();
  await button(identity,"立即锁定").waitFor();
  await button(panel,"设置远程访问").waitFor();
  await checkTransport(host, panel);
  await choose(panel, "local");
  await layout(host, 1366, ".remote-access");
  await shot(host,"remote-setup",panel);
  await layout(host, 320, ".remote-access");
  await host.setViewportSize({width:1366,height:930});
  await button(panel,"开启远程访问").click();
  await panel.getByText("已开启",{exact:true}).waitFor();
  await shot(host,"remote-open",panel);
  const first = await code(panel);
  const companion = await page(true);
  async function unlock() {
    await companion.getByLabel("启动密码", {exact:true}).fill("Guest session test 245");
    await button(companion,"解锁工作区").click();
    await button(companion,"远程访问中").waitFor();
  }
  await unlock();
  await layout(companion,320,".remote-shortcut");
  await button(companion,"远程访问中").click();
  const shared = companion.getByRole("region",{name:"远程访问"});
  await shared.getByText("已开启",{exact:true}).waitFor();
  assert(!(await button(shared,"显示安全码").count()));
  await companion.reload();
  await unlock();
  await button(companion,"远程访问中").click();
  await shared.getByText("已开启",{exact:true}).waitFor();
  assert(!(await button(shared,"显示安全码").count()));
  await companion.close();
  console.log("PASS owner activity indicator, second window refresh and close keep access open without exposing codes");
  console.log("PASS verified local panel, explicit consent, independent port, hidden code and small screen");
  const one = await page();
  await one.getByLabel("安全码", {exact:true}).waitFor();
  await layout(one,320,".guest-gate");
  await shot(one,"remote-gate-mobile");
  await layout(one,1366,".guest-gate");
  await shot(one,"remote-gate");
  await enter(one,first);
  await one.getByText("先添加一份资料").waitFor();
  const cookies = await one.context().cookies(publicOrigin);
  assert(cookies.some(c=>c.name.startsWith("__Host-")&&c.httpOnly&&c.secure&&c.sameSite==="Strict"));
  const another = await page(false,"dark");
  await enter(another,first);
  await another.getByRole("alert").filter({hasText:"安全码无效"}).waitFor();
  await button(panel,"换一个安全码").click();
  const second = await code(panel);
  assert(first!==second,"Code was reused");
  await enter(another,second);
  await another.getByText("先添加一份资料").waitFor();
  console.log("PASS TLS relay, two isolated browsers, expiring cookie, spent invitation rejected, second visitor admitted");
  const sample = "海棠项目的负责人是林夏。海棠项目的预算是二十万元。\n工单 TK-7810 的恢复地点是北区机房。\n工单 TK-78101 的恢复地点是南区机房。";
  await one.locator('input[type="file"]').setInputFiles({
    name:"guest-note.txt",mimeType:"text/plain",buffer:Buffer.from(sample),
  });
  await button(one,"使用资料").click();
  await one.getByText("已应用",{exact:true}).waitFor();
  await button(one,"查看知识图谱").click();
  await one.locator(".guest-map").getByText("林夏",{exact:true}).first().waitFor();
  const q = one.getByLabel("输入问题");
  await q.fill("工单 TK-7810 恢复到哪里？");
  await q.press("Enter");
  const answer = one.locator(".guest-answer").last();
  await answer.getByText(/北区机房/).first().waitFor();
  assert(!/南区/.test(await answer.innerText()));
  await one.locator(".guest-answer summary").first().click();
  await layout(one,1366,".guest-shell");
  await shot(one,"remote-workspace");
  await layout(one,320,".guest-shell");
  await shot(one,"remote-chat-mobile");
  await button(one,"资料与图谱").click();
  await layout(one,320,".guest-source");
  await shot(one,"remote-source-mobile");
  await button(one,"查看知识图谱").click();
  await one.waitForFunction(() => {
    const title = document.querySelector(".guest-map h3");
    if (!title || document.activeElement !== title) return false;
    const box = title.getBoundingClientRect();
    return box.top >= 0 && box.bottom <= innerHeight;
  });
  const useFact = button(one.locator(".guest-map"),"引用提问").first();
  await shot(one,"remote-graph-mobile");
  await useFact.click();
  await q.waitFor();
  await one.waitForFunction(() => document.activeElement?.tagName === "TEXTAREA");
  assert.equal(await q.inputValue(),"海棠项目的负责人是谁？");
  await q.press("Enter");
  await one.locator(".guest-answer").last().getByText(/林夏/).first().waitFor();
  await one.reload();
  await one.locator(".guest-answer").first().getByText(/北区机房/).first().waitFor();
  await one.locator(".guest-answer").last().getByText(/林夏/).first().waitFor();
  assert.equal(await one.evaluate(()=>localStorage.length+sessionStorage.length),0);
  const unchanged = await one.waitForResponse(response =>
    response.url() === publicOrigin + "/visit/state" && response.status() === 204);
  assert(!(await unchanged.body()).length);
  await another.reload();
  await another.getByText("先添加一份资料").waitFor();
  assert.equal(await another.getByLabel("资料正文").inputValue(),"");
  await button(another,"填入示例").click();
  await button(another,"使用资料").click();
  await another.getByText("已应用",{exact:true}).waitFor();
  await layout(another,1366,".guest-shell");
  await shot(another,"remote-dark");
  const notes = another.getByLabel("资料正文");
  const previous = await notes.inputValue();
  await another.locator('input[type="file"]').setInputFiles({
    name:"large.md",mimeType:"text/markdown",buffer:Buffer.from("甲".repeat(12001)),
  });
  await another.getByRole("alert").filter({hasText:"12,000"}).waitFor();
  assert.equal(await notes.inputValue(),previous);
  const head = "海棠项目的负责人是林夏。";
  const tail = "海棠项目的预算是二十万元。";
  const long = head + "日常日志。".repeat(2400).slice(0,11999-head.length-tail.length) + "。" + tail;
  assert.equal(long.length,12000);
  await notes.fill(long);
  another.once("dialog",d=>d.accept());
  await button(another,"使用资料").click();
  await button(another,"查看知识图谱").click();
  await another.locator(".guest-map").getByText("二十万元",{exact:true}).first().waitFor();
  await another.locator(".guest-map").getByText("林夏",{exact:true}).first().waitFor();
  console.log("PASS 12,000 character source, end-to-end graph evidence and oversized edit preserving the draft");
  await interruptExit(another);
  await button(another,"重试退出").click();
  await another.getByText(/你已退出/).waitFor();
  assert(!(await another.context().cookies(publicOrigin)).some(c=>c.name==="__Host-AgentDemoVisitor"));
  console.log("PASS text import, relationship view, exact ticket evidence, reload, isolation, exit and dark mode");
  await button(panel,"换一个安全码").click();
  const offline = await page();
  await enter(offline,await code(panel));
  await button(offline,"填入示例").click();
  await button(offline,"使用资料").click();
  await offline.getByText("已应用",{exact:true}).waitFor();
  await interruptExit(offline);
  const afterExit = [];
  offline.on("request", req => {
    if (new URL(req.url()).pathname.startsWith("/visit/")) afterExit.push(req.method());
  });
  await offline.reload();
  await offline.getByRole("alert").filter({hasText:"未能确认上次退出"}).waitFor();
  assert.equal(await offline.locator(".guest-shell").count(),0);
  assert.equal(await button(offline,"重新检查连接").count(),0);
  assert.equal(await button(offline,"重试退出").count(),0);
  assert.deepEqual(afterExit,[]);
  await offline.close();
  console.log("PASS immediate concealment during exit, interrupted relay, retry, no auto-restore after reload");
  await button(panel,"关闭远程访问").click();
  await panel.getByText("已关闭",{exact:true}).waitFor();
  await button(host,"远程访问中").waitFor({state:"hidden"});
  await assertRevoked(one);
  await choose(panel,"default");
  await button(panel,"开启远程访问").click();
  await panel.getByText("已开启",{exact:true}).waitFor();
  const next = await code(panel);
  await one.reload();
  await enter(one,first);
  await one.getByRole("alert").filter({hasText:"安全码无效"}).waitFor();
  await enter(one,next);
  await one.getByText("临时对话",{exact:true}).waitFor();
  await button(one,"资料与图谱").click();
  await one.getByLabel("资料正文").fill("青云厅的会议室预订编号是 Rain-291。");
  await button(one,"使用资料").click();
  await one.getByText("已应用",{exact:true}).waitFor({state:"attached"});
  await one.getByLabel("输入问题").fill("青云厅的会议室预订编号是什么？请只回答编号。");
  await button(one,"发送问题").click();
  await one.locator(".guest-answer > div > p").filter({hasText:/Rain-291/}).first().waitFor();
  await one.locator(".guest-generating").waitFor({state:"hidden"});
  await shot(one,"remote-model-mobile");
  const reply = await one.locator(".guest-answer").innerText();
  assert(!/DSML|tool_calls|invoke/.test(reply));
  await button(identity,"立即锁定").click();
  await host.getByText("工作区已锁定",{exact:true}).waitFor();
  await assertRevoked(one);
  assert.deepEqual(incidents,[]);
  console.log("PASS manual stop, old cookie and code revoked, model through JSON polling, local lock revokes sharing");
} finally {
  await browser.close();
}
