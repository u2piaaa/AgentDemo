// The destination is always the disposable installation's dedicated loopback listener.
// This HTTPS hostname is only a header value. No DNS lookup, public relay or connector.
import assert from "node:assert/strict";
import { request } from "node:http";
import { createServer } from "node:net";

const loopback = "127.0.0.1";
const host = "installed.example.test";
const origin = "https://" + host;
const button = (root, name) => root.getByRole("button", {name, exact: true});

function availablePort() {
  return new Promise((resolve, reject) => {
    const server = createServer().once("error", reject);
    server.listen(0, loopback, () => {
      const {port} = server.address();
      server.close(error => error ? reject(error) : resolve(port));
    });
  });
}

function relay(port, path, data, session = {}) {
  const body = data && JSON.stringify(data);
  return new Promise((resolve, reject) => {
    const req = request({
      hostname: loopback, port, path, agent: false, signal: AbortSignal.timeout(4000),
      method: body ? "POST" : "GET",
      headers: {
        Host: host, "X-Forwarded-Proto": "https", ...session,
        ...(body ? {Origin: origin, "X-AgentDemo-Visitor": "1", "Content-Type": "application/json",
          "Content-Length": Buffer.byteLength(body)} : {}),
      },
    }, response => {
      let text = "";
      response.setEncoding("utf8");
      response.on("data", chunk => {text += chunk;});
      response.once("error", reject);
      response.once("end", () => resolve({status: response.statusCode, headers: response.headers, text}));
    });
    req.once("error", reject);
    req.end(body);
  });
}

async function checkVisitor(port, code) {
  async function check(path, status, data, session) {
    const result = await relay(port, path, data, session);
    assert.equal(result.status, status, "Installed visitor " + path);
    return result;
  }
  const page = await check("/", 200);
  const script = /<script\b[^>]*src="(\/assets\/[\w.-]+\.js)"/.exec(page.text)?.[1];
  assert(script && page.text.includes("访客空间"), "Installed guest entry or asset is missing");
  await check(script, 200);
  await check("/visit/state", 401, {});
  const joined = await check("/visit/join", 200, {code});
  const cookie = joined.headers["set-cookie"]?.find(value => value.startsWith("__Host-AgentDemoVisitor="));
  assert(cookie && /;\s*HttpOnly/i.test(cookie) && /;\s*Secure/i.test(cookie) && /;\s*SameSite=Strict/i.test(cookie),
    "Missing isolated visitor cookie");
  let snapshot;
  try { snapshot = JSON.parse(joined.text); }
  catch { throw new Error("Invalid installed visitor join response"); }
  assert(snapshot?.viewer && snapshot.local && !snapshot.external && snapshot.text === "" &&
    snapshot.turns?.length === 0 && !joined.text.includes("Pine-372"), "Expected an empty local visitor workspace");
  const session = {Cookie: cookie.split(";")[0], "X-AgentDemo-Viewer": snapshot.viewer};
  await check("/visit/join", 401, {code});
  await check("/visit/state", 200, {}, session);
  await check("/api/conversations", 404, undefined, session);
  await check("/api/auth/local/remote/status", 404, {}, session);
  await check("/visit/leave", 204, {}, session);
  await check("/visit/state", 401, {}, session);
}

export async function installedRemote(page) {
  // Called only after the upgrade fixture has unlocked and verified its synthetic history.
  assert.match(page.url(), /^http:\/\/127\.0\.0\.1:\d+\/(?:#chat)?$/);
  const control = new URL("/api/auth/local/remote/", page.url()).href;
  const panel = page.getByRole("region", {name: "远程访问", exact: true});
  const off = panel.getByText("已关闭", {exact: true});
  const shortcut = button(page, "远程访问中");
  const stop = button(panel, "关闭远程访问");
  const port = await availablePort();
  assert(port >= 1024 && ![5173, 8000].includes(port));
  // Keep the release test offline even if the UI submits the wrong mode.
  let blocked = 0;
  const guard = async route => {
    const req = route.request();
    const action = req.url().slice(control.length);
    if (action === "start") {
      const config = req.postDataJSON();
      if (config?.mode === "custom" && config.origin === origin && config.port === port &&
          config.model_id === "local" && config.confirmed === true) return route.fallback();
    } else if (action === "status" || action === "stop") return route.fallback();
    blocked++;
    return route.fulfill({status: 400, json: {detail: "Offline QA permits only the local test listener"}});
  };
  await page.route(control + "*", guard);
  let opened = false;
  try {
    await page.locator(".user-chip").click();
    await off.waitFor();
    assert.equal(await page.locator(".remote-shortcut").count(), 0, "Sharing must be off by default");
    await button(panel, "设置远程访问").click();
    const radio = name => panel.getByRole("radio", {name, exact: true});
    const consent = panel.getByRole("checkbox");
    const start = button(panel, "开启远程访问");
    assert.equal(await panel.getByRole("radio").count(), 4);
    assert(await radio("Cloudflare 临时地址").isChecked());
    assert.equal(await panel.getByLabel("访问时长").inputValue(), "15");
    assert.equal(await panel.getByLabel("访客模型").inputValue(), "local");
    // Only inspect the two alternatives. Never grant either one consent on an installation.
    for (const [name, privacy] of [
      ["tunnl.gg 临时地址", /tunnl\.gg.*Cloudflare.*会话 Cookie/],
      ["localhost.run 临时地址", /会话 Cookie.*日志/],
    ]) {
      await radio(name).check();
      const text = await panel.innerText();
      assert.match(text, /Windows.*OpenSSH/);
      assert.match(text, privacy);
      assert(!await consent.isChecked() && await start.isDisabled());
    }
    await radio("自管隧道").check();
    await panel.getByLabel("公开网址").fill(origin);
    await panel.getByLabel("本机转发端口").fill(String(port));
    assert.equal(await panel.getByLabel("访客模型").inputValue(), "local");
    assert(await start.isDisabled(), "Expected explicit sharing consent");
    await consent.check();
    const [response] = await Promise.all([page.waitForResponse(control + "start"), start.click()]);
    assert.equal(response.status(), 200, "Installed custom listener start failed");
    opened = true;
    const result = await response.json().catch(() => null);
    assert(typeof result?.code === "string" && result.code.length > 0, "Missing one-use invitation");
    const active = panel.getByText("已开启", {exact: true});
    await active.or(panel.getByRole("alert")).or(panel.getByText("连接异常", {exact: true})).first().waitFor();
    assert(await active.isVisible(), "Installed visitor listener did not start");
    await button(panel, "显示安全码").waitFor();
    await checkVisitor(port, result.code);
    await button(page, "返回对话").click();
    await shortcut.click();
    await stop.click();
    await off.waitFor();
    opened = false;
    await page.locator(".remote-shortcut").waitFor({state: "detached"});
    await assert.rejects(relay(port, "/"), {code: "ECONNREFUSED"}, "Visitor listener survived stop");
    assert.equal(blocked, 0, "Unexpected connector request during offline sharing");
    await button(page, "返回对话").click();
  } finally {
    if (opened) {
      if (!await stop.isVisible() && await shortcut.isVisible()) await shortcut.click({timeout: 2000});
      if (await stop.isVisible()) await stop.click({timeout: 2000});
    }
    await page.unroute(control + "*", guard);
  }
  console.log("PASS installed guest entry, one-use join, private paths denied, sign-out and listener shutdown");
}
