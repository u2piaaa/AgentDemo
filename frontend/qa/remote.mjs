// Integration check for backend/scripts/check_remote.py. All URLs resolve to this test only.
import { chromium } from "playwright-core";
import { AxeBuilder } from "@axe-core/playwright";
import assert from "node:assert/strict";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { coldFlow } from "./visitor-start.mjs";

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
async function page(owner = false, scheme = "light", holdScripts = false) {
  const context = await browser.newContext({
    viewport: {width: 1366, height: 930}, locale:"zh-CN", colorScheme:scheme,
  });
  const current = await context.newPage();
  current.setDefaultTimeout(11000);
  const barrier = Promise.withResolvers();
  const media = new Set();
  let packed = false;
  let held = false;
  if (holdScripts) current.on("response", res => {
    const path = new URL(res.url()).pathname;
    // The relay itself also produces a synthetic 502 and a 503 after shutdown.
    if (res.status() === 502 || res.status() === 503) return;
    const headers = res.headers();
    if (headers["cache-control"] !== "no-store, no-transform") incidents.push("Unexpected visitor cache policy");
    const api = path.startsWith("/visit/");
    if ((path === "/" || api) && headers["content-encoding"]) incidents.push("Unexpected compression");
    if (res.status() === 204) return;
    const expected = api || !res.ok() ? "application/json" : path === "/" ? "text/html" :
      {js:"text/javascript", css:"text/css", svg:"image/svg+xml"}[path.split(".").at(-1)];
    if (!expected || headers["content-type"]?.split(";")[0] !== expected) incidents.push("Unexpected visitor media type");
    else media.add(expected);
    if (path.endsWith(".js") && headers["content-encoding"] === "gzip") packed = true;
  });
  current.on("pageerror", e => incidents.push(e.name + ": script error"));
  await current.route("**/*", async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== (owner ? localOrigin : publicOrigin)) {
      incidents.push("unexpected origin"); await route.abort(); return;
    }
    if (!owner && url.pathname.startsWith("/api/")) incidents.push("guest requested private path");
    if (holdScripts && url.pathname.endsWith(".js")) {
      held = true;
      await barrier.promise;
    }
    await route.continue();
  });
  if (!holdScripts) await current.goto(owner ? localOrigin : publicOrigin);
  else {
    assert(!owner);
    try {
      await current.setViewportSize({width:320,height:680});
      await current.goto(publicOrigin, {waitUntil:"commit"});
      const loading = current.locator(".guest-loading");
      await loading.getByRole("heading", {name:"正在载入访客空间"}).waitFor();
      await current.waitForFunction(() => [...document.styleSheets].some(sheet => sheet.href?.endsWith(".css")));
      await current.waitForFunction(() => [...document.images].every(image => image.complete));
      assert(held);
      assert.equal(await current.locator("input,textarea,form").count(), 0);
      assert.match(await loading.getByRole("status").innerText(), /同一地址/);
      assert(await loading.evaluate(el => el.getBoundingClientRect().width <= innerWidth &&
        document.documentElement.scrollWidth <= innerWidth));
      await shot(current, "remote-loading-" + scheme);
    } finally {
      barrier.resolve();
    }
    await current.getByLabel("安全码", {exact:true}).waitFor();
    assert.equal(await current.locator(".guest-loading").count(), 0);
    assert(packed, "Expected a gzip-compressed visitor script");
    assert.deepEqual(media, new Set(["text/html","text/javascript","text/css","image/svg+xml","application/json"]));
    console.log("PASS 320px", scheme, "static welcome, no early form, compressed scripts, no-store, no-transform and guest app takeover");
    await current.setViewportSize({width:1366,height:930});
  }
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
async function checkSlowJoin(tab, value) {
  // One real POST through the existing origin guard. Only the test relay sees the marker.
  const path = publicOrigin + "/visit/join";
  const attempts = [];
  let started;
  const count = req => {
    if (req.url() !== path) return;
    started ??= performance.now();
    attempts.push(req.method());
  };
  const hold = route => route.fallback({headers:{...route.request().headers(),"x-qa-join":"hold"}});
  await tab.route(path,hold,{times:1});
  tab.on("request",count);
  try {
    const pending = tab.getByRole("status").filter({hasText:/正在核对安全码.*无需重复提交/});
    async function inspect() {
      await Promise.all([tab.waitForRequest(path),enter(tab,value)]);
      await pending.waitFor({timeout:4000});
      assert.deepEqual(attempts,["POST"]);
      // The old nine-second deadline has passed, but the relay still holds the 200 response.
      await tab.waitForTimeout(Math.max(0, 9500 - (performance.now() - started)));
      assert(await pending.isVisible());
      assert(await button(tab,"正在进入…").isDisabled());
      assert(await button(tab,"显示安全码").isDisabled());
      assert(await tab.getByLabel("安全码",{exact:true}).evaluate(el =>
        el.type === "password" && el.readOnly && !el.value));
      assert.equal(await tab.locator("textarea,.guest-shell,[role=alert]").count(),0);
      assert.equal(await button(tab,"重新检查连接").count(),0);
    }
    const [reply] = await Promise.all([
      tab.waitForResponse(path,{timeout:20000}).then(r => ({status:r.status(), elapsed:performance.now()-started})),
      inspect(),
    ]);
    assert.equal(reply.status,200);
    assert(reply.elapsed >= 10500, "Expected a delayed join receipt");
    await tab.getByText("先添加一份资料").waitFor();
    assert.deepEqual(attempts,["POST"]);
    console.log("PASS one real join, invitation cleared while waiting, successful entry after", Math.round(reply.elapsed), "ms");
  } finally {
    tab.off("request",count);
    await tab.unroute(path,hold);
  }
}
async function checkQuestionKeys(tab, input) {
  const ask = publicOrigin + "/visit/ask";
  const attempts = [];
  const count = req => { if (req.url() === ask) attempts.push(req.method()); };
  tab.on("request", count);
  try {
    const question = await input.inputValue();
    for (const keys of [{isComposing:true, keyCode:13}, {isComposing:false, keyCode:229}]) {
      assert(await input.evaluate((el, keys) => {
        const event = new KeyboardEvent("keydown", {key:"Enter", code:"Enter", bubbles:true, cancelable:true, ...keys});
        return event.isComposing === keys.isComposing && event.keyCode === keys.keyCode && el.dispatchEvent(event);
      }, keys), "IME Enter must not submit");
      assert.equal(await input.inputValue(), question);
    }
    await input.evaluate(el => el.setSelectionRange(el.value.length, el.value.length));
    await input.press("Shift+Enter");
    assert.equal(await input.inputValue(), question + "\n");
    await input.press("Backspace");
    assert.equal(await input.inputValue(), question);
    assert.deepEqual(attempts, []);
    const [reply] = await Promise.all([tab.waitForResponse(r => r.url() === ask), input.press("Enter")]);
    assert.deepEqual(attempts, ["POST"]);
    return reply;
  } finally { tab.off("request",count); }
}
async function checkReload(tab) {
  // Delay dispatch of one real state request. Session checks and all replies
  // still pass through this page's origin guard and the real HTTPS relay.
  const endpoint = publicOrigin + "/visit/state";
  const gate = Promise.withResolvers();
  let held = false;
  const isCheck = req => req.headers()["x-agentdemo-check"] === "1";
  const hold = async route => {
    if (!held && !isCheck(route.request())) {
      held = true;
      await gate.promise;
    }
    await route.fallback();
  };
  const proof = () => tab.waitForResponse(res => res.url() === endpoint && isCheck(res.request()));
  await tab.route(endpoint,hold);
  let first, completion;
  try {
    const [reply] = await Promise.all([proof(),tab.reload()]);
    assert(held);
    assert.equal(reply.status(),200);
    first = await reply.json();
    assert.deepEqual(Object.keys(first).sort(),["check","expires_at","revision","text_revision","viewer"]);
    assert.equal(first.check,true);
    assert.equal(await reply.request().headerValue("x-agentdemo-viewer"),null);
    assert.equal(await tab.locator("form,input,textarea,.guest-answer").count(),0);
    assert(!/北区机房|林夏|海棠项目/.test(await tab.locator("body").innerText()));
    assert(await button(tab,"取消恢复").isVisible());
    await layout(tab,320,".guest-gate");
    await shot(tab,"remote-recovery-mobile");
    completion = proof();
  } finally {
    gate.resolve();
    await tab.unroute(endpoint,hold);
  }
  const final = await completion;
  assert.equal(final.status(),200);
  assert.equal(await final.request().headerValue("x-agentdemo-viewer"),first.viewer);
  assert.deepEqual(await final.json(),first);
  console.log("PASS slow reload keeps content hidden, checks permission during and after transfer on 320px");
}
async function checkDocumentChange(tab, sample) {
  // Hold a real submission in transit while another tab of the same browser edits.
  // No fake 409. The server must compare the version at the time the command runs.
  const writer = await tab.context().newPage();
  writer.setDefaultTimeout(11000);
  writer.on("pageerror", () => incidents.push("second tab script error"));
  await writer.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin === publicOrigin && !url.pathname.startsWith("/api/")) return route.continue();
    incidents.push("unexpected editor request");
    return route.abort();
  });
  const sent = Promise.withResolvers(), resume = Promise.withResolvers();
  const question = "海棠项目的负责人是谁？";
  const edit = sample.replace("林夏", "周宁");
  const ask = publicOrigin + "/visit/ask";
  const held = async route => {
    sent.resolve(route.request().headers()["x-agentdemo-revision"]);
    await resume.promise;
    await route.continue();
  };
  const attempts = [];
  const count = req => { if (req.url() === ask) attempts.push(req.method()); };
  try {
    await writer.goto(publicOrigin);
    await writer.getByText("已应用",{exact:true}).waitFor();
    const doc = writer.getByLabel("资料正文");
    assert.equal(await doc.inputValue(), sample);
    await tab.route(ask, held, {times:1});
    tab.on("request", count);
    const input = tab.getByLabel("输入问题");
    await input.fill(question);
    const conflict = tab.waitForResponse(r => r.url() === ask);
    await input.press("Enter");
    let timer;
    try {
      const started = new Promise((_,reject) => {
        timer = setTimeout(() => reject(Error("Pending guest question was never issued")),6500);
      });
      assert.match(await Promise.race([sent.promise,started]), /^\d+$/);
      await doc.fill(edit);
      writer.once("dialog",d=>d.accept());
      await button(writer,"使用资料").click();
      await writer.getByText("已应用",{exact:true}).waitFor();
    } finally { clearTimeout(timer); resume.resolve(); }
    const reply = await conflict;
    assert.equal(reply.status(),409);
    assert.equal((await reply.json()).code,"text_changed");
    await tab.getByRole("alert").filter({hasText:"另一个页面已修改资料"}).waitFor();
    const source = tab.getByLabel("资料正文");
    await tab.waitForFunction(value => [...document.querySelectorAll("textarea")].some(el=>el.value===value),edit);
    assert.equal(await input.inputValue(),question);
    assert.equal(await source.inputValue(),edit);
    assert.equal(await tab.locator(".guest-answer").count(),0);
    assert.deepEqual(attempts,["POST"]);
    await layout(tab,1366,".guest-shell");
    await shot(tab,"remote-review");
    // A deliberate correction and a new question remain possible after review.
    await input.fill("");
    await source.fill(sample);
    tab.once("dialog",d=>d.accept());
    await button(tab,"使用资料").click();
    await tab.getByText("已应用",{exact:true}).waitFor();
    assert.deepEqual(attempts,["POST"]);
    console.log("PASS two browser tabs, real stale document conflict, preserved question, no automatic resubmit");
  } finally {
    resume.resolve();
    tab.off("request",count);
    await tab.unroute(ask,held);
    await writer.close();
  }
}
// The relay and the API still receive the real write. Pause only the browser's
// receipt so that fresh authenticated checks can arrive before that receipt.
async function checkSlowUpload(tab, original) {
  const notes = tab.getByLabel("资料正文");
  const path = publicOrigin + "/visit/text";
  const requests = [];
  const checks = [];
  const count = r => { if (r.url() === path) requests.push(r); };
  const observe = r => {
    if (r.url() === publicOrigin + "/visit/state" && r.request().headers()["x-agentdemo-check"] === "1")
      checks.push(r);
  };
  tab.on("request",count);
  tab.on("response",observe);
  try {
    await layout(tab,320,".guest-shell");
    for (const [step,loss] of [false,true].entries()) {
      const next = (loss ? "乙" : "甲") + original.slice(1);
      const offset = requests.length;
      checks.length = 0;
      await tab.evaluate(({path,loss}) => {
        const fetch = window.fetch;
        const latch = Promise.withResolvers();
        let intercepted = false;
        window.receiptTest = {resume:latch.resolve,restore:() => {window.fetch = fetch;}};
        window.fetch = async function (...args) {
          const response = await fetch(...args);
          if (response.url !== path || intercepted) return response;
          intercepted = true;
          await latch.promise;
          if (!loss) return response;
          await response.body?.cancel();
          return new Response(null,{status:504});
        };
      },{path,loss});
      try {
        await button(tab,"资料与图谱").click();
        await notes.fill(next);
        tab.once("dialog", dialog => dialog.accept());
        const ack = tab.waitForResponse(path);
        await button(tab,"使用资料").click();
        const written = await ack;
        assert.equal(written.status(),200);
        const checked = tab.waitForResponse(r => r.url() === publicOrigin + "/visit/state" &&
          r.request().headers()["x-agentdemo-check"] === "1" && r.status() === 200, {timeout:15000});
        await Promise.all([checked,tab.getByRole("status").filter({hasText:"正在提交资料"}).waitFor()]);
        assert(await button(tab,"退出").isEnabled());
        if (step === 0) {
          await layout(tab,320,".guest-shell");
          await shot(tab,"remote-upload-mobile");
        }
        const received = checks.length;
        await tab.evaluate(()=>window.receiptTest.resume());
        await tab.locator('.guest-shell[data-pane="chat"] .guest-chat').waitFor();
        await button(tab,"资料与图谱").click();
        await tab.getByText("已应用",{exact:true}).waitFor();
        assert.equal(await notes.inputValue(),next);
        assert.equal(await tab.getByRole("alert").count(),0);
        assert.equal(requests.length,offset+1);
        assert.equal(written.request().headers()["content-encoding"],"gzip");
        if (!loss) assert(checks.length > received,"Expected a final session check");
        await button(tab,"对话").click();
        console.log("PASS slow upload",loss ? "lost acknowledgement" : "delayed acknowledgement",
          "one real write, verified status, exact text, no automatic retry");
      } finally {
        await tab.evaluate(()=>{
          window.receiptTest.resume();
          window.receiptTest.restore();
          delete window.receiptTest;
        });
      }
    }
  } finally {
    tab.off("request",count);
    tab.off("response",observe);
    await tab.setViewportSize({width:1366,height:930});
  }
}

async function checkSlowReload(tab) {
  // Only --slow-reload uses this fixture. The Python HTTPS test relay paces the
  // large state body, leaving the independent session checks unthrottled.
  tab.once("dialog", dialog => dialog.accept());
  await button(tab,"清空").click();
  await tab.getByText("先添加一份资料").waitFor();
  const text = ["甲","乙","丙"].map((letter,i) =>
    "工单 TK-7810 第" + i + "段，北区机房，" + letter.repeat(360) + "。").join("");
  const source = text + "每日记录。".repeat(2500).slice(0,12000-text.length);
  await tab.getByLabel("资料正文").fill(source);
  await button(tab,"使用资料").click();
  await tab.getByText("已应用",{exact:true}).waitFor();
  const ask = tab.getByLabel("输入问题");
  const answers = tab.locator(".guest-answer");
  for (let i=0; i<8; i++) {
    await ask.fill("第" + (i+1) + "轮 TK-7810 在哪里？");
    await ask.press("Enter");
    await answers.nth(i).getByText(/北区机房/).first().waitFor();
    assert((await answers.nth(i).innerText()).length > 900);
  }
  const before = await answers.allTextContents();
  const checks = [];
  const collect = reply => {
    if (reply.url() === publicOrigin+"/visit/state" && reply.request().headers()["x-agentdemo-check"] === "1")
      checks.push(reply);
  };
  tab.on("response",collect);
  const start = Date.now();
  try {
    await tab.setViewportSize({width:320,height:680});
    await tab.reload();
    const meter = tab.getByRole("progressbar",{name:"接收进度"});
    await meter.waitFor();
    await tab.waitForFunction(() => document.querySelector(".guest-sync progress")?.value >= 17000,
      undefined,{timeout:25000});
    const total = await meter.evaluate(el => el.max);
    assert(total >= 75000);
    assert.equal(await tab.locator(".guest-shell,form,textarea").count(),0);
    assert(!/北区机房|TK-7810/.test(await tab.locator("body").innerText()));
    await layout(tab,320,".guest-gate");
    await shot(tab,"remote-transfer-mobile");
    await answers.nth(7).waitFor({timeout:90000});
    assert.deepEqual(await answers.allTextContents(),before);
    assert.equal(await tab.getByLabel("资料正文").inputValue(),source);
    assert.equal(await tab.evaluate(()=>localStorage.length+sessionStorage.length),0);
    const elapsed = Date.now() - start;
    assert(elapsed > 36000 && checks.length >= 6);
    for (const reply of checks) {
      assert.equal(reply.status(),200);
      assert((await reply.body()).length < 256);
      assert.equal((await reply.json()).check,true);
    }
    console.log("PASS paced HTTPS reload",total,"bytes",elapsed,"ms",checks.length,"checks");
  } finally {
    tab.off("response",collect);
    await tab.setViewportSize({width:1366,height:900});
  }
}
async function checkDelayedExit(tab,panel) {
  // Use one real browser cookie jar. The local relay holds only the headers
  // of a successful leave, after the host has already revoked the old session.
  const next = await tab.context().newPage();
  next.setDefaultTimeout(11000);
  let joins = 0, first = true;
  next.on("pageerror", () => incidents.push("replacement tab script error"));
  await next.route("**/*", route => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.origin !== publicOrigin || url.pathname.startsWith("/api/")) {
      incidents.push("unexpected guest request");
      return route.abort();
    }
    if (url.pathname === "/visit/join") joins++;
    if (url.pathname === "/visit/state" && first) {
      first = false;
      return route.continue({headers:{...req.headers(),"x-qa-exit":"wait"}});
    }
    return route.continue();
  });
  await tab.route(publicOrigin+"/visit/leave", route => route.continue({
    headers:{...route.request().headers(),"x-qa-exit":"hold"},
  }), {times:1});
  await button(panel,"换一个安全码").click();
  const fresh = await code(panel);
  const result = tab.waitForResponse(r=>r.url() === publicOrigin+"/visit/leave");
  tab.once("dialog", dialog => dialog.accept());
  let raced = false;
  try {
    await button(tab,"重试退出").click();
    const denied = next.waitForResponse(r=>r.url() === publicOrigin+"/visit/state");
    await next.goto(publicOrigin);
    assert.equal((await denied).status(),401);
    await enter(next,fresh);
    const alert = next.getByRole("alert").filter({hasText:"另一页正在进入或退出"});
    await alert.or(next.locator(".guest-shell")).first().waitFor({timeout:3500});
    raced = joins !== 0;
    if (!raced) await alert.waitFor();
  } finally {
    await next.evaluate(async () => {
      await fetch("/visit/state",{method:"POST",headers:{
        "X-QA-Exit":"release","X-AgentDemo-Visitor":"1","Content-Type":"application/json",
      },body:"{}"});
    });
  }
  assert.equal((await result).status(),204);
  await tab.getByText(/你已退出/).waitFor();
  const hasCookie = async () => (await next.context().cookies(publicOrigin))
    .some(c=>c.name==="__Host-AgentDemoVisitor" && c.httpOnly && c.secure && c.sameSite==="Strict");
  assert(!await hasCookie());
  if (raced) {
    const rejected = next.waitForResponse(r=>r.url()===publicOrigin+"/visit/state");
    await next.reload();
    assert.equal((await rejected).status(),401);
    assert.fail("Late leave discarded the replacement cookie after spending an invitation");
  }
  await enter(next,fresh);
  await next.getByText("先添加一份资料").waitFor();
  assert.equal(joins,1);
  assert(await hasCookie());
  await next.reload();
  await next.getByText("先添加一份资料").waitFor();
  assert.equal(joins,1);
  next.once("dialog", dialog=>dialog.accept());
  await button(next,"退出").click();
  await next.getByText(/你已退出/).waitFor();
  assert(!await hasCookie());
  await next.close();
  console.log("PASS delayed leave blocked a competing join, kept invitation usable and preserved replacement across reload");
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
  assert(!/Relay error|海棠项目|北区机房|TK-7810/.test(await guest.locator("body").innerText()));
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
// Simulate both managed providers. The Python harness also refuses any public start.
async function checkDownload(host, panel) {
  // Two independent owner sessions use the real local API. Only the byte source
  // is simulated. Hold the first request until the other window has replaced A.
  const endpoint = localOrigin + "/api/auth/local/remote/";
  const progress = region => region.getByRole("progressbar",{name:"连接器下载进度"});
  const cancelled = region => region.getByRole("status").filter({hasText:"已取消下载。"});
  async function startDownload(window, region) {
    await button(region,"设置远程访问").click();
    const [response] = await Promise.all([
      window.waitForResponse(endpoint + "install"),
      button(region,"下载并校验 cloudflared").click(),
    ]);
    assert.equal(response.status(),200);
    const {install_id} = await response.json();
    assert.match(install_id,/^[0-9a-f]{32}$/);
    return install_id;
  }
  const cancel = endpoint + "cancel-install";
  const other = await page(true);
  const release = Promise.withResolvers();
  const delay = async route => {
    await release.promise;
    await route.continue();
  };
  try {
    const first = await startDownload(host,panel);
    // The install acknowledgement can arrive before the first progress poll.
    await panel.getByText(/ · 25%$/).waitFor();
    assert.equal(await progress(panel).evaluate(el => el.position),0.25);
    await panel.getByText(/最长 60 分钟/).waitFor();
    await layout(host,1366,".remote-access");
    await shot(host,"remote-download",panel);
    await layout(host,320,".remote-access");
    await other.getByTitle("工作区设置").click();
    const second = other.getByRole("region",{name:"远程访问"});
    await progress(second).waitFor();
    assert.equal(await progress(second).evaluate(el => el.position),0.25);
    await host.route(cancel,delay);
    const [request] = await Promise.all([
      host.waitForRequest(cancel),
      button(panel,"取消下载").click(),
    ]);
    assert.deepEqual(request.postDataJSON(),{install_id:first});
    await button(second,"取消下载").click();
    await cancelled(second).waitFor();
    const next = await startDownload(other,second);
    assert.notEqual(first,next);
    release.resolve();
    const response = await request.response();
    assert.equal(response?.status(),200);
    assert.equal((await response.json()).install_id,next);
    await host.unroute(cancel,delay);
    await panel.getByRole("status").filter({hasText:"上一轮下载已结束，当前下载仍在继续。"}).waitFor();
    await panel.getByText(/ · 50%$/).waitFor();
    assert.equal(await progress(panel).evaluate(el => el.position),0.5);
    assert.match(await progress(panel).getAttribute("aria-valuetext"),/50%/);
    await layout(host,320,".remote-access");
    const buttonB = button(panel,"取消下载");
    await buttonB.focus();
    const [last] = await Promise.all([host.waitForResponse(cancel),buttonB.press("Enter")]);
    assert.deepEqual(last.request().postDataJSON(),{install_id:next});
    assert.equal(last.status(),200);
    await progress(panel).waitFor({state:"detached"});
    await cancelled(panel).waitFor();
    assert.equal(await panel.getByText(/上一轮下载已结束/).count(),0);
    await button(second,"刷新状态").click();
    await cancelled(second).waitFor();
    await progress(second).waitFor({state:"detached"});
    await button(panel,"收起设置").click();
    console.log("PASS two owner windows, delayed cancel retains replacement, keyboard cancel stops it in both");
  } finally {
    release.resolve();
    await host.unroute(cancel,delay);
    await other.context().close();
    await host.setViewportSize({width:1366,height:930});
  }
}

async function checkTransport(host, panel) {
  const path = localOrigin + "/api/auth/local/remote/*";
  const setup = button(panel,"设置远程访问");
  const start = button(panel,"开启远程访问");
  const consent = panel.getByRole("checkbox");
  const radio = name => panel.getByRole("radio",{name,exact:true});
  const tunnl = radio("tunnl.gg 临时地址");
  const localhost = radio("localhost.run 临时地址");
  const useTunnl = button(panel,"改用 tunnl.gg");
  const useLocalhost = button(panel,"改用 localhost.run");
  async function defaults() {
    assert.equal(await panel.getByRole("radio").count(),4);
    assert(await radio("Cloudflare 临时地址").isChecked());
    assert(await radio("自管隧道").isVisible() && await tunnl.isVisible() && await localhost.isVisible());
    assert.equal(await panel.getByLabel("访问时长").inputValue(),"15");
    assert.equal(await panel.getByLabel("访客模型").inputValue(),"local");
    assert(!await consent.isChecked() && await start.isDisabled());
  }
  const received = [];
  const status = {state:"off", connector:"ready", openssh:"ready", guests:0};
  const checks = [];
  const control = async route => {
    const request = route.request();
    const action = new URL(request.url()).pathname.split("/").at(-1);
    if (action === "start") {
      const payload = request.postDataJSON();
      received.push(payload);
      status.state = "error";
      status.issue = payload.mode === "quick" ? "quick_rate_limit" : undefined;
      status.message = payload.mode === "quick" ? "Cloudflare 暂时限制申请临时地址（429）。"
        : payload.mode === "tunnl_gg" ? "连接 tunnl.gg 超时。" : "连接 localhost.run 超时。";
    } else if (action === "status") {
      if (request.postDataJSON().refresh) checks.push(status.openssh);
    } else {
      incidents.push("unexpected connector action");
      return route.abort();
    }
    await route.fulfill({json:status});
  };
  await host.route(path,control);
  try {
    await setup.click();
    await defaults();
    const details = panel.locator(".remote-transport");
    const toggle = details.locator("summary");
    await toggle.waitFor();
    assert(!await details.evaluate(el => el.open));
    await toggle.click();
    const transport = panel.getByRole("combobox",{name:"连接方式"});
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
    const first = {confirmed:true, mode:"quick", transport:"http2", minutes:15, model_id:"local"};
    assert.deepEqual(received,[first]);
    await button(panel,"收起设置").click();
    await useLocalhost.waitFor();
    await useTunnl.waitFor();
    await layout(host,320,".remote-access");
    await layout(host,1366,".remote-access");
    await shot(host,"remote-limit",panel);
    await useLocalhost.click();
    assert(await localhost.isChecked());
    assert(!await consent.isChecked() && await start.isDisabled());
    await consent.check();
    await button(panel,"收起设置").click();
    await useTunnl.click();
    assert(await tunnl.isChecked());
    const expected = [first];
    for (const {mode, selected, other, name, screenshot} of [
      {mode:"tunnl_gg",selected:tunnl,other:localhost,name:"tunnl.gg",screenshot:"remote-tunnl-gg"},
      {mode:"localhost_run",selected:localhost,other:tunnl,name:"localhost.run",screenshot:"remote-localhost-run"},
    ]) {
      if (mode === "localhost_run") await selected.check();
      assert(!await consent.isChecked() && await start.isDisabled());
      assert.equal(await details.count(),0);
      assert.equal(await panel.getByLabel("公开网址").count(),0);
      assert.equal(await panel.getByLabel("本机转发端口").count(),0);
      const text = await panel.innerText();
      assert.match(text,/Windows.*OpenSSH/);
      if (mode === "tunnl_gg") {
        assert.match(text,/tunnl\.gg.*Cloudflare/);
        assert.match(text,/安全码.*会话 Cookie.*提交内容/);
        assert.match(text,/警告页/);
      } else assert.match(text,/会话 Cookie.*日志/);
      await layout(host,1366,".remote-access");
      await shot(host,screenshot,panel);
      await layout(host,320,".remote-access");
      await consent.check();
      await other.check();
      assert(!await consent.isChecked() && await start.isDisabled());
      await consent.check();
      await selected.check();
      assert(!await consent.isChecked() && await start.isDisabled());
      await consent.check();
      status.openssh = "missing";
      await button(panel,"刷新状态").click();
      await panel.getByText(/可选功能/).waitFor();
      assert(await consent.isDisabled() && !await consent.isChecked() && await start.isDisabled());
      status.openssh = "ready";
      await button(panel,"刷新状态").click();
      await panel.getByText(/可选功能/).waitFor({state:"hidden"});
      assert(!await consent.isChecked() && await start.isDisabled());
      assert.deepEqual(received,expected);
      await consent.check();
      await start.click();
      await panel.getByRole("alert").filter({hasText:name+" 超时"}).waitFor();
      assert.equal(await useLocalhost.count(),0);
      assert.equal(await useTunnl.count(),0);
      expected.push({confirmed:true,mode,minutes:15,model_id:"local"});
      assert.deepEqual(received,expected);
      await setup.click();
      await defaults();
    }
    assert.deepEqual(checks,["missing","ready","missing","ready"]);
    await button(panel,"收起设置").click();
  } finally {
    await host.unroute(path,control);
    await host.setViewportSize({width:1366,height:930});
  }
  const [verified] = await Promise.all([
    host.waitForResponse(response => response.url() === localOrigin + "/api/auth/local/remote/status"
      && response.request().postDataJSON()?.refresh === true),
    button(panel,"刷新状态").click(),
  ]);
  assert.equal(verified.status(),200);
  assert.equal((await verified.json()).state,"off");
  await panel.getByText("已关闭", {exact:true}).waitFor();
  console.log("PASS mock connector, TCP consent reset, one explicit request, no retry or saved choice after 429");
  console.log("PASS mock tunnl.gg and localhost.run opt-in, missing feature, consent revoked and Cloudflare default restored");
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
  await checkDownload(host,panel);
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
  if (process.env.AGENTDEMO_QA_SLOW_START === "1") {
    const metrics = await coldFlow({browser, publicOrigin, code:await code(panel)});
    console.log("PASS limited visitor startup", JSON.stringify(metrics));
    await button(panel,"换一个安全码").click();
  }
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
  const one = await page(false, "light", true);
  await one.getByLabel("安全码", {exact:true}).waitFor();
  await layout(one,320,".guest-gate");
  await shot(one,"remote-gate-mobile");
  await layout(one,1366,".guest-gate");
  await shot(one,"remote-gate");
  if (process.env.AGENTDEMO_QA_DELAY_JOIN === "1") await checkSlowJoin(one,first);
  else await enter(one,first);
  await one.getByText("先添加一份资料").waitFor();
  const cookies = await one.context().cookies(publicOrigin);
  assert(cookies.some(c=>c.name==="__Host-AgentDemoVisitor"&&c.httpOnly&&c.secure&&c.sameSite==="Strict"));
  const another = await page(false,"dark",true);
  await enter(another,first);
  await another.getByRole("alert").filter({hasText:"安全码无效"}).waitFor();
  assert(!await another.getByLabel("安全码",{exact:true}).inputValue(), "Spent code was not cleared");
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
  await checkDocumentChange(one,sample);
  await button(one,"查看知识图谱").click();
  await one.locator(".guest-map").getByText("林夏",{exact:true}).first().waitFor();
  const q = one.getByRole("textbox",{name:"输入问题",exact:true});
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
  await useFact.press("Enter");
  await q.waitFor();
  await one.waitForFunction(() => {
    const editor = document.querySelector(".guest-chat textarea");
    if (!editor || document.activeElement !== editor) return false;
    const box = editor.getBoundingClientRect();
    return box.top >= 0 && box.bottom <= innerHeight;
  });
  assert.equal(await q.inputValue(),"海棠项目的负责人是谁？");
  const response = await checkQuestionKeys(one,q);
  await one.locator(".guest-answer").last().getByText(/林夏/).first().waitFor();
  console.log("PASS keyboard graph citation, visible composer focus, IME and Shift+Enter, one submission");
  const prior = await response.request().headerValue("x-agentdemo-known-turns");
  assert.match(prior || "",/^[1-9][0-9]{0,11}$/);
  const {turns} = await response.json();
  assert.equal(turns.length,2);
  assert.deepEqual(turns[0],{serial:Number(prior)});
  assert.match(turns[1].answer,/林夏/);
  await one.locator(".guest-answer").first().getByText(/北区机房/).first().waitFor();
  console.log("PASS second answer retains first via terminal record reference, reload restores both");
  await checkReload(one);
  await one.locator(".guest-answer").first().getByText(/北区机房/).first().waitFor();
  await one.locator(".guest-answer").last().getByText(/林夏/).first().waitFor();
  assert.equal(await one.evaluate(()=>localStorage.length+sessionStorage.length),0);
  const unchanged = await one.waitForResponse(response =>
    response.url() === publicOrigin + "/visit/state" && response.status() === 204);
  // Chrome may discard the DevTools resource for HTTP 204. Verify the
  // completed transfer itself, including its zero-byte response body.
  assert.equal(await unchanged.finished(),null);
  assert.equal((await unchanged.request().sizes()).responseBodySize,0);
  assert.equal(Number(unchanged.headers()["content-length"] ?? "0"),0);
  await another.reload();
  await another.getByText("先添加一份资料").waitFor();
  assert.equal(await another.getByLabel("资料正文").inputValue(),"");
  await button(another,"填入示例").click();
  await button(another,"使用资料").click();
  await another.getByText("已应用",{exact:true}).waitFor();
  await layout(another,1366,".guest-shell");
  await shot(another,"remote-dark");
  const notes = another.getByRole("textbox",{name:"资料正文",exact:true});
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
  await another.getByText("12,000 / 12,000",{exact:true}).waitFor();
  assert(await notes.evaluate(el => document.getElementById(el.getAttribute("aria-describedby"))
    ?.classList.contains("guest-source-stats")), "Source count must describe the editor");
  // Capture both real edits before the controlled textarea can undo them.
  const attempts = await notes.evaluateHandle(el => {
    el.setSelectionRange(el.value.length,el.value.length);
    const sizes = [];
    const count = () => sizes.push(Array.from(el.value).length);
    el.addEventListener("input", count, true);
    return () => { el.removeEventListener("input", count, true); return sizes; };
  });
  for (const key of ["a","b"]) {
    await notes.press(key);
    await another.getByRole("alert").filter({hasText:"12,000"}).waitFor();
    assert(await notes.inputValue() === long, "Oversized edit replaced the legal draft: " + key);
  }
  assert.deepEqual(await attempts.evaluate(stop => stop()), [12001,12001]);
  await attempts.dispose();
  another.once("dialog",d=>d.accept());
  const ack = another.waitForResponse(r=>r.url()===publicOrigin+"/visit/text");
  await button(another,"使用资料").click();
  const written = await ack;
  assert.equal(written.request().headers()["x-agentdemo-compact"],"1");
  assert.equal(written.request().headers()["content-encoding"],"gzip");
  assert.equal(written.status(),200);
  assert.equal(await written.finished(),null);
  const sent = (await written.request().sizes()).requestBodySize;
  assert(sent > 0 && sent < 1024);
  console.log("PASS repeated text upload",Buffer.byteLength(JSON.stringify({text:long})),"bytes as",sent,"bytes");
  assert.equal((await written.json()).text_accepted,true);
  assert(!("text" in await written.json()) && (await written.body()).length < 1024);
  assert.equal(written.headers()["content-encoding"],undefined);
  await button(another,"查看知识图谱").click();
  await another.locator(".guest-map").getByText("二十万元",{exact:true}).first().waitFor();
  await another.locator(".guest-map").getByText("林夏",{exact:true}).first().waitFor();
  console.log("PASS 12,000 character source, end-to-end graph evidence and oversized edit preserving the draft");
  const updated = another.waitForResponse(async r=>r.url()===publicOrigin+"/visit/state"
    && r.status()===200 && (await r.json()).text_unchanged===true);
  const askLong = another.getByLabel("输入问题");
  await askLong.fill("海棠项目的预算是多少？");
  await askLong.press("Enter");
  await another.locator(".guest-answer").last().getByText(/二十万元/).first().waitFor();
  const conversation = await updated;
  assert(!("text" in await conversation.json()) && (await conversation.body()).length < 4096);
  assert.equal(conversation.headers()["content-encoding"],undefined);
  assert.equal(await notes.inputValue(),long);
  await another.reload();
  await another.locator(".guest-answer").last().getByText(/二十万元/).first().waitFor();
  assert.equal(await notes.inputValue(),long);
  console.log("PASS compact document acknowledgement and changed turns only, full text restored on reload");
  if (process.env.AGENTDEMO_QA_SLOW_UPLOAD === "1") await checkSlowUpload(another,long);
  if (process.env.AGENTDEMO_QA_SLOW_RELOAD === "1") await checkSlowReload(another);
  await interruptExit(another);
  if (process.env.AGENTDEMO_QA_DELAY_EXIT === "1") await checkDelayedExit(another,panel);
  else await button(another,"重试退出").click();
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
