// Used only by the offline browser check. Its HTTPS relay limits marked GETs across all assets.
import assert from "node:assert/strict";

async function guard(context, origin, failed) {
  await context.routeWebSocket("**/*", socket => { failed(); return socket.close(); });
  await context.route("**/*", route => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.origin === origin && !url.username && !url.password && !url.search && !req.redirectedFrom()) {
      if (req.method() === "GET" && /^\/(?:mark\.svg|assets\/[\w.-]+\.(?:css|js))?$/.test(url.pathname))
        return route.continue({headers: {...req.headers(), "x-qa-cold": "1"}});
      if (req.method() === "POST" && /^\/visit\/(?:state|join|text|ask|map|leave)$/.test(url.pathname))
        return route.continue();
    }
    failed();
    return route.abort();
  });
}

// Inspect the completed requests outside the timed interaction.
async function summarize(responses) {
  const counts = {requests: responses.length, staticRequests: 0, staticBytes: 0, scriptBytes: 0, apiBytes: 0};
  const actions = [];
  for (const response of responses) {
    const req = response.request();
    const path = new URL(req.url()).pathname;
    const bytes = (await req.sizes()).responseBodySize;
    assert(Number.isSafeInteger(bytes) && bytes >= 0);
    if (req.method() === "GET") {
      assert.equal(response.status(), 200);
      counts.staticRequests++;
      counts.staticBytes += bytes;
      if (path.endsWith(".js")) counts.scriptBytes += bytes;
    } else {
      counts.apiBytes += bytes;
      if (path === "/visit/state") {
        if (!actions.length) assert.equal(response.status(), 401);
        else assert(response.ok());
      } else {
        assert.equal(response.status(), path === "/visit/leave" ? 204 : 200);
        actions.push(path.slice("/visit/".length));
      }
    }
  }
  assert.deepEqual(actions, ["join", "text", "ask", "map", "ask", "leave"]);
  assert(counts.scriptBytes > 0);
  return counts;
}

export async function coldFlow({browser, publicOrigin, code}) {
  assert(/^https:\/\/visit\.example\.test:[1-9]\d{3,4}$/.test(publicOrigin));
  assert(new URL(publicOrigin).port >= 1024);
  const context = await browser.newContext({
    viewport: {width: 320, height: 680}, locale: "zh-CN", colorScheme: "light", serviceWorkers: "block",
  });
  const times = {};
  let failures = 0;
  const failed = () => { failures++; };
  try {
    await guard(context, publicOrigin, failed);
    const page = await context.newPage();
    const responses = [];
    page.on("pageerror", failed);
    page.on("requestfailed", failed);
    page.on("response", response => responses.push(response));
    page.setDefaultTimeout(11_000);
    const button = (name, parent = page) => parent.getByRole("button", {name, exact: true});
    const mark = async key => { times[key] = await page.evaluate(() => Math.round(performance.now())); };

    // Fresh context. Wait for the unauthenticated state and an actionable form, even on a slow link.
    await Promise.all([
      page.waitForResponse(r => r.url() === publicOrigin + "/visit/state" && r.status() === 401, {timeout: 90_000}),
      page.goto(publicOrigin, {waitUntil: "commit", timeout: 90_000}),
    ]);
    await page.getByLabel("安全码", {exact: true}).fill(code);
    await button("进入访客空间").click({trial: true});
    await mark("codeReadyMs");
    await button("进入访客空间").click();
    await button("添加资料").waitFor();
    await mark("workspaceMs");

    await button("添加资料").click();
    const text = "海棠项目的负责人是林夏。海棠项目的预算是二十万元。\n工单 TK-7810 的恢复地点是北区机房。\n工单 TK-78101 的恢复地点是南区机房。";
    await page.locator('input[type="file"]').setInputFiles({
      name: "guest-note.txt", mimeType: "text/plain", buffer: Buffer.from(text),
    });
    await button("使用资料").click({trial: true});
    await mark("fileReadyMs");
    assert.equal(await page.getByLabel("资料正文").inputValue(), text);
    await button("使用资料").click();
    const input = page.getByLabel("输入问题");
    await input.waitFor();
    await mark("appliedMs");

    await input.fill("工单 TK-7810 恢复到哪里？");
    await input.press("Enter");
    const first = page.locator(".guest-answer").first();
    await first.getByText(/北区机房/).first().waitFor();
    await mark("firstAnswerMs");
    await first.locator("summary").click();
    await first.locator("blockquote").filter({hasText: /TK-7810(?!\d).*北区机房/}).first().waitFor();
    await mark("citationMs");

    await button("资料与图谱").click();
    await button("查看知识图谱").click();
    const graph = page.locator(".guest-map");
    await graph.getByText("林夏", {exact: true}).first().waitFor();
    await mark("graphMs");
    await button("引用提问", graph).first().click();
    await input.waitFor();
    await input.press("Enter");
    await page.locator(".guest-answer").nth(1).getByText(/林夏/).first().waitFor();
    await mark("followUpMs");
    page.once("dialog", dialog => dialog.accept());
    await button("退出").click();
    await page.getByText(/你已退出/).waitFor();
    await mark("exitMs");

    const counts = await summarize(responses);
    const firstPaintMs = await page.evaluate(() =>
      Math.round(performance.getEntriesByName("first-contentful-paint")[0]?.startTime ?? 0));
    assert.equal(failures, 0);
    return {firstPaintMs, ...times, ...counts, failures};
  } catch {
    // A Playwright error may include the value passed to fill(). Report only safe metrics.
    throw new Error("Visitor cold start failed " + JSON.stringify({times, failures}));
  } finally {
    await context.close();
  }
}
