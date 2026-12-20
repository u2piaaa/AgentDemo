// Invoked by backend/scripts/check_workspace.py with a fresh DB and local fixtures.
import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { AxeBuilder } from "@axe-core/playwright";
import { chromium } from "playwright-core";
import { checkReading } from "./comparison.mjs";
import { singleSource } from "./single-source.mjs";
import { checkTenure } from "./tenure.mjs";
import { checkHouses } from "./houses.mjs";
import { checkGraphRecall } from "./graph-recall.mjs";
import app from "../package.json" with { type: "json" };

const [, , origin, temp] = process.argv;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+\/$/);
const browser = await chromium.launch(
  process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : { channel: "chrome" },
);
const errors = [];
const realPlanner = process.env.AGENTDEMO_QA_REAL_PLANNER === "1";
const evidenceDir = process.env.AGENTDEMO_QA_REPORT_DIR;
async function capture(page, name) {
  if (!evidenceDir) return;
  mkdirSync(evidenceDir, {recursive: true});
  await page.screenshot({path: join(evidenceDir, name + ".png"), animations: "disabled"});
}
const readLines = (name) => {
  const path = join(temp, name);
  return existsSync(path) ? readFileSync(path, "utf8").trim().split(/\r?\n/).filter(Boolean) : [];
};
const calls = () => readLines("calls.jsonl").map((line) => JSON.parse(line));
const file = (name, content, mimeType = "text/plain") => ({
  name,
  mimeType,
  buffer: Buffer.from(content),
});

function watchResponse(res) {
  if (res.status() >= 500 || res.status() === 429) {
    // Report the failed request even if a later UI timeout prevents the final assertion.
    const problem = "HTTP " + res.status() + " " + new URL(res.url()).pathname;
    console.error(problem);
    errors.push(problem);
  }
}

async function open(mobile = false, desktopShell = false) {
  const ctx = await browser.newContext({
    locale: "zh-CN",
    ...(desktopShell ? { userAgent: "Mozilla/5.0 Chrome/138.0 AgentDemoDesktop/" + app.version } : {}),
    viewport: mobile ? { width: 375, height: 812 } : { width: 1366, height: 858 },
    colorScheme: mobile ? "dark" : "light",
  });
  const page = await ctx.newPage();
  page.setDefaultTimeout(12000);
  page.on("pageerror", (err) => errors.push(err.message));
  page.on("request", (req) => {
    if (/^https?:/.test(req.url()) && !req.url().startsWith(origin)) {
      errors.push("Unexpected request to " + new URL(req.url()).origin);
    }
  });
  page.on("response", watchResponse);
  const q = (sel) => page.locator(sel);
  const b = (name, root = page) => root.getByRole("button", { name, exact: typeof name === "string" });
  const scan = async (name) => {
    const { violations } = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
      .analyze();
    assert.deepEqual(
      violations.map((v) => [v.id, v.nodes.map((n) => n.target)]),
      [],
      name,
    );
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name);
  };
  const send = async (text) => {
    await q("#chat-input").fill(text);
    await b("发送消息").click();
  };
  const compare = async () => {
    await b(/选择模型，Orchid/).click();
    await page.getByLabel("并排对照", { exact: false }).check();
    await b(/Cedar/, q("[role=dialog]")).click();
    await page.keyboard.press("Escape");
  };
  const home = await page.goto(origin);
  assert(home.headers()["content-security-policy"].includes("connect-src 'self'"));
  if (!mobile) await scan("Login");
  const user = "demo_" + randomBytes(6).toString("hex");
  const password = randomBytes(24).toString("hex");
  const credentials = async () => {
    await q("#auth-username").fill(user);
    await q("#auth-password").fill(password);
  };
  await b("注册").click();
  await credentials();
  await b("创建账户").click();
  await b(realPlanner ? /选择模型，/ : /选择模型，Orchid/).waitFor();
  if (!mobile && !realPlanner) {
    await b("退出登录").click();
    await credentials();
    await b("进入工作区").click();
    await b(/选择模型，Orchid/).waitFor();
  }
  await scan(mobile ? "Dark home" : "Home");
  return { page, ctx, q, b, send, scan, compare, user, password };
}

async function bodyMap() {
  const { page, ctx, q, b, scan } = await open();
  try {
    const dialog = q("dialog");
    const start = calls().length;
    await b("新建空间").click();
    await b("项目", dialog).click();
    await page.getByLabel("空间名称").fill("潮汐图册");
    await b("创建空间", dialog).click();
    await b("在这里提问").waitFor();
    await dialog.waitFor({ state: "hidden" });
    await b("知识图谱").click();
    await page.getByLabel("图谱空间").selectOption({ label: "潮汐图册" });
    const space = await page.getByLabel("图谱空间").inputValue();
    assert.match(space, /^[a-f0-9-]{36}$/);
    for (const [edition, town] of [["初版", "雨鸣堡"], ["改编", "松竹堡"]]) {
      await b("写笔记").click();
      await dialog.getByLabel("标题", { exact: true }).fill(edition + "·航海志");
      await dialog.getByLabel("正文", { exact: true }).fill(
        "🌊 记事\n银隼家族的封地是" + town + "。\n" + town + "位于雾枝郡。\n白鹭家族与砂鲸家族联姻。另见绿枝家族。",
      );
      await dialog.getByLabel("标签", { exact: true }).fill(edition);
      await b("保存", dialog).click();
      await q(".document-reader").waitFor();
      await page.keyboard.press("Escape");
      await dialog.waitFor({ state: "hidden" });
    }
    await b("文章正文").click();
    await b("主题词云").click();
    const label = (name) => page.getByLabel(name, { exact: true });
    const house = q('[data-entity="house:银隼家族"]');
    await house.waitFor();
    await q(".body-count").filter({ hasText: "2 / 2" }).waitFor();
    await scan("Document word cloud");
    await capture(page, "body-cloud");
    await house.click();
    await q(".atlas-caption").filter({ hasText: "2 份资料" }).waitFor();
    await b("关系图").click();
    const first = b("查看关系依据 银隼家族 封地 雨鸣堡");
    const other = b("查看关系依据 银隼家族 封地 松竹堡");
    await first.waitFor();
    await other.waitFor();
    await label("按来源标签筛选").selectOption({ label: "初版" });
    await q(".body-count").filter({ hasText: "1 / 1" }).waitFor();
    await first.click();
    assert.equal(await other.count(), 0);
    assert.doesNotMatch(await q(".body-panel").innerText(), /松竹堡/);
    const excerpt = await q(".atlas-source blockquote").first().innerText();
    assert.match(excerpt, /银隼家族的封地是雨鸣堡/);
    await scan("Document relationship evidence");
    await capture(page, "body-evidence");
    await b("打开原文 初版·航海志 第1版").click();
    assert.equal(await q(".document-reader mark").innerText(), excerpt);
    await page.keyboard.press("Escape");
    await dialog.waitFor({ state: "hidden" });
    await page.setViewportSize({ width: 360, height: 740 });
    await label("按来源标签筛选").selectOption({ label: "改编" });
    await other.waitFor();
    assert.equal(await first.count(), 0);
    await label("查找正文实体").fill("松竹");
    await q('[data-entity="place:松竹堡"]').waitFor();
    await label("只看明确关系").check();
    await scan("Narrow entity search");
    await capture(page, "body-search-mobile");
    await b("来源与记忆").click();
    await label("图谱来源").waitFor();
    await page.setViewportSize({ width: 1366, height: 858 });
    await b("文章正文").click();
    await house.waitFor();
    await label("实体类别").selectOption("house");
    await q(".atlas-tools").getByLabel("实体类别").waitFor();
    await house.click();
    await label("实体类别").selectOption("place");
    await first.click();
    await b("用这 1 份资料提问").click();
    await b("选择模型，本地摘录").waitFor();
    assert.match(await q("#chat-input").inputValue(), /银隼家族.*雨鸣堡/);
    assert.equal(await q(".message.assistant").count(), 0);
    const [answer] = await Promise.all([
      page.waitForResponse(res => res.url().endsWith("/api/conversations/chat/stream")),
      b("发送消息").click(),
    ]);
    const selection = answer.request().postDataJSON().workspace;
    assert.deepEqual(selection.model_ids, ["local"]);
    assert.equal(selection.scope.mode, "items");
    assert.equal(selection.scope.item_ids.length, 1);
    await q(".citation-list details").first().waitFor();
    assert.match(await q(".citation-list").first().innerText(), /初版·航海志/);
    assert.doesNotMatch(await q(".message-list").innerText(), /松竹堡/);
    // Open two independent locations in the same space. The clipboard belongs to
    // this throw-away browser profile and never touches the host clipboard.
    const path = new URL(page.url()).origin + "/#map/" + space + "/body?";
    const anchor = path + new URLSearchParams({
      view: "graph", tag: "初版", kind: "place", focus: "house:银隼家族",
    });
    await page.goto(anchor);
    await first.waitFor();
    assert.equal(await label("实体类别").inputValue(), "place");
    assert.equal(await other.count(), 0);
    await q('[data-entity="place:雨鸣堡"]').click();
    await b("回到 银隼家族").waitFor();
    await q('[data-entity="region:雾枝郡"]').click();
    await b("回到 雨鸣堡").waitFor();
    const along = b("沿途依据");
    const proof = page.getByRole("region", { name: "沿途依据", exact: true });
    assert.equal(await along.getAttribute("aria-expanded"), "false");
    await along.focus();
    await page.keyboard.press("Enter");
    await proof.waitFor();
    assert.equal(await along.getAttribute("aria-expanded"), "true");
    assert.equal(await proof.getByRole("article").count(), 2);
    const markers = [
      ["银隼家族", "封地", "雨鸣堡"],
      ["雨鸣堡", "位于", "雾枝郡"],
    ];
    for (const [i, words] of markers.entries()) {
      const step = proof.getByRole("article", { name: "第 " + (i + 1) + " 步", exact: true });
      for (const word of words) assert((await step.innerText()).includes(word));
      assert.doesNotMatch(await step.innerText(), /松竹堡|改编/);
      const quote = await step.locator("blockquote").first().textContent();
      assert(quote.includes(words[0]) && quote.includes(words[2]));
      assert(!quote.includes(i === 0 ? "雾枝郡" : "银隼家族"));
      const link = b("查看第 " + (i + 1) + " 步原文 初版·航海志 第1版", step);
      await link.focus();
      await page.keyboard.press("Enter");
      await q(".document-reader mark").first().waitFor();
      assert.equal((await q(".document-reader mark").allTextContents()).join(""), quote);
      await page.keyboard.press("Escape");
      await dialog.waitFor({ state: "hidden" });
      await proof.waitFor();
      await page.waitForFunction(() => document.activeElement?.getAttribute("aria-label")?.startsWith("查看第 "));
      assert(await link.evaluate(el => document.activeElement === el));
    }
    await scan("Two evidence steps with different subjects");
    await capture(page, "body-trail");
    await page.setViewportSize({ width: 320, height: 740 });
    await proof.scrollIntoViewIfNeeded();
    await scan("Two narrow evidence steps");
    assert(await proof.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    await capture(page, "body-trail-mobile");
    await page.setViewportSize({ width: 1366, height: 858 });
    await b("回到 银隼家族").click();
    await first.waitFor();
    assert.equal(await along.count(), 0);
    assert.equal(await label("实体类别").inputValue(), "place");
    assert.equal(await q(".atlas-recent").count(), 0);
    await q('[data-entity="place:雨鸣堡"]').click();
    await b("回到 银隼家族").waitFor();
    await along.click();
    await proof.waitFor();
    await label("按来源标签筛选").selectOption({ label: "改编" });
    await q(".body-count").filter({ hasText: "1 / 1" }).waitFor();
    assert.equal(await q(".atlas-recent").count(), 0);
    assert.equal(await along.count(), 0);
    assert.equal(await proof.count(), 0);
    assert.doesNotMatch(await q(".body-panel").innerText(), /初版·航海志/);
    await page.reload();
    await first.waitFor();
    await page.evaluate(() => {
      Object.defineProperty(navigator, "clipboard", { configurable: true, value: {
        writeText: async (text) => { window.savedLocalLink = text; },
      } });
    });
    await b("复制本机定位链接").click();
    assert.equal(await page.evaluate(() => window.savedLocalLink), anchor);
    const cloudLink = path + new URLSearchParams({ view: "cloud", tag: "改编", kind: "house" });
    await page.goto(cloudLink);
    await q('.atlas-word[data-entity="house:银隼家族"]').waitFor();
    assert.equal(await label("按来源标签筛选").inputValue(), "改编");
    assert.equal(await label("实体类别").inputValue(), "house");
    assert.equal(await first.count(), 0);
    await page.evaluate(() => { navigator.clipboard.writeText = async () => { throw new Error("blocked"); }; });
    await b("复制本机定位链接").click();
    assert.equal(await label("本机定位链接，请手动复制").inputValue(), cloudLink);
    await page.setViewportSize({ width: 320, height: 740 });
    await scan("Local link in a narrow document map");
    await page.goBack();
    await first.waitFor();
    assert.equal(await label("按来源标签筛选").inputValue(), "初版");
    // Reading an edge in reverse must not reverse its meaning. The traversal
    // is ephemeral and cannot turn a textual proximity hint into an assertion.
    await page.goto(path + new URLSearchParams({
      view: "graph", tag: "初版", kind: "house", focus: "place:雨鸣堡",
    }));
    await q('[data-entity="place:雨鸣堡"][aria-pressed="true"]').waitFor();
    await house.click();
    await along.click();
    await proof.waitFor();
    assert.match(await proof.innerText(), /反向查看/);
    const reversed = await proof.getByRole("article").innerText();
    assert(reversed.indexOf("银隼家族") < reversed.indexOf("雨鸣堡"));
    await page.goto(path + new URLSearchParams({
      view: "graph", tag: "初版", kind: "house", focus: "house:白鹭家族",
    }));
    await q('[data-entity="house:白鹭家族"][aria-pressed="true"]').waitFor();
    assert.equal(await along.count(), 0);
    await q('[data-entity="house:绿枝家族"]').click();
    await along.click();
    await proof.waitFor();
    assert.match(await proof.innerText(), /虚线仅表示同段提及/);
    assert.doesNotMatch(await proof.innerText(), /反向查看|雨鸣堡/);
    await page.reload();
    await q('[data-entity="house:白鹭家族"][aria-pressed="true"]').waitFor();
    assert.equal(await along.count(), 0);
    // A relation filter chosen for a family should not obscure where
    // its seat lies, even if "封地" also exists in the reverse direction.
    const initial = path + new URLSearchParams({ view: "graph", tag: "初版", focus: "house:银隼家族" });
    await page.goto(initial);
    await first.waitFor();
    const predicate = label("关系类型");
    await label("只看明确关系").check();
    await predicate.selectOption("封地");
    const castle = q('[data-entity="place:雨鸣堡"]');
    const county = q('[data-entity="region:雾枝郡"]');
    await castle.click();
    await b("回到 银隼家族").waitFor();
    await county.waitFor();
    assert.equal(await predicate.inputValue(), "");
    assert.equal(await label("只看明确关系").isChecked(), true);
    await b("查找邻居").click();
    const nearby = label("查找直接邻居");
    const lookup = async value => {
      const [answer] = await Promise.all([
        page.waitForResponse(response => {
          const url = new URL(response.url());
          return url.pathname === "/api/workspace/body-map" && url.searchParams.get("neighbor") === value;
        }),
        nearby.fill(value),
      ]);
      const url = new URL(answer.url());
      assert.equal(url.searchParams.get("focus"), "place:雨鸣堡");
      assert.equal(url.searchParams.get("space_id"), space);
      assert.equal(url.searchParams.get("tag"), "初版");
      assert.equal(answer.headers()["cache-control"], "no-store");
      return (await answer.json()).nodes.map(n => n.label);
    };
    assert.deepEqual(await lookup("松竹堡"), ["雨鸣堡"]);
    await page.getByText("当前范围内未找到匹配的直接邻居。", { exact: true }).waitFor();
    assert.equal(await b("复制本机定位链接").count(), 0);
    assert.equal(await page.getByLabel("查找正文实体").inputValue(), "");
    await page.setViewportSize({ width: 320, height: 740 });
    assert.deepEqual(await lookup("雾枝"), ["雨鸣堡", "雾枝郡"]);
    const pickCounty = b("选择实体 雾枝郡");
    await pickCounty.waitFor();
    await q(".atlas-directory").getByRole("heading", { name: "雨鸣堡的直接邻居" }).waitFor();
    assert(await nearby.evaluate(el => document.activeElement === el), "search must not lose focus on mobile");
    assert.equal(await b("选择实体 银隼家族").count(), 0);
    assert(!decodeURIComponent(page.url()).includes("雾枝"));
    await b("回到 银隼家族").waitFor();
    await scan("Direct neighbor search on a small screen");
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await capture(page, "body-neighbor-mobile");
    await pickCounty.click();
    await b("回到 雨鸣堡").waitFor();
    await along.click();
    await proof.waitFor();
    assert.equal(await proof.getByRole("article").count(), 2);
    assert.deepEqual(await proof.locator(".trail-verb").allTextContents(), ["封地", "位于"]);
    assert.equal(await nearby.count(), 0);
    await page.setViewportSize({ width: 1366, height: 858 });
    await b("回到 银隼家族").click();
    await first.waitFor();
    assert.equal(await predicate.inputValue(), "");
    assert.equal(await label("按来源标签筛选").inputValue(), "初版");
    assert.equal(await label("只看明确关系").isChecked(), true);
    console.log("PASS explicit-only navigation, per-focus relation type, source-scoped neighbors and two-step evidence");
    await singleSource({ page, path, first, other, scan, capture, b, q });
    await checkTenure({ page, path, scan, capture, b, q });
    await checkHouses({ page, scan, snapshot: name => capture(page, name), narrow: true });
    assert.equal(calls().length, start, "Indexing and exploration must never call an LLM");
    console.log("PASS two-hop evidence, original passages, keyboard return, narrow view and clearing after tag change");
    console.log("PASS same-space location, typed neighbour, source tag, manual link and browser back");
    console.log("PASS document body cloud, typed relations, edition filters, original Unicode citation, mobile");
  } catch (error) {
    await capture(page, "body-failure");
    throw error;
  } finally {
    await ctx.close();
  }
}

async function desktop() {
  const { page, ctx, q, b, send, scan, compare } = await open();
  const start = calls().length;
  for (const name of ["雨岸", "云顶"]) {
    await b("新建空间").click();
    await b("项目", q("dialog")).click();
    await page.getByLabel("空间名称").fill(name);
    await page.getByLabel("自动匹配关键词").fill(name);
    await b("创建空间", q("dialog")).click();
    await b("在这里提问").waitFor();
    await q("dialog").waitFor({ state: "hidden" });
  }
  await b("资料库").click();
  await b("导入资料").click();
  await q("dialog input[type=file]")
    .first()
    .setInputFiles([
      file("雨岸项目.txt", "雨岸项目验收口令 Rain-291。"),
      file("云顶项目.txt", "云顶项目验收口令 Cloud-882。"),
    ]);
  await b("导入 2 份").click();
  await b("完成", q("dialog")).click();
  await q(".source-card").nth(1).waitFor();
  await scan("Library");
  await b(/^雨岸\s*1$/).click();
  await b("在这里提问").click();
  await compare();
  await b(/画像与记忆/).click();
  await page.getByLabel("在此空间自动保存问答").check();
  await page.keyboard.press("Escape");
  await send("请给出本次项目验收口令。协议测试");
  await q(".comparison section").nth(1).waitFor();
  await q(".message.assistant > .message-actions").waitFor();
  await b("发送消息").waitFor();
  const content = await q(".message-list").innerText();
  assert.match(content, /Rain-291/);
  assert.doesNotMatch(content, /Cloud-882|DSML|tool_calls|invoke/);
  assert.deepEqual(
    calls().slice(start)
      .map((c) => c.model)
      .sort(),
    ["Cedar", "Orchid"],
  );
  for (const call of calls().slice(start)) assert.deepEqual(call.markers, ["Rain-291"]);
  await scan("Model comparison");
  await q(".citation-list details").first().locator("summary").click();
  await b("在原文中定位").first().click();
  await q("dialog mark").waitFor();
  assert.match(await q("dialog").innerText(), /Rain-291/);
  await page.keyboard.press("Escape");
  await b("从此回答续聊").nth(1).click();
  await b("选择模型，Cedar").waitFor();
  await q(".citation-list details").first().waitFor();
  await b(/记忆范围/).click();
  await b(/无记忆/, q("[role=dialog]")).click();
  await b("以此范围开启新对话").click();
  await send("刚刚那份文档的验收口令是什么？");
  await q(".message.assistant > .message-actions").waitFor();
  await page.getByText("本轮没有项目资料。", { exact: true }).waitFor();
  const last = calls().at(-1);
  assert.deepEqual(last.markers, []);
  assert.equal(last.count, 2);
  console.log("PASS login, library, source isolation, comparison, citation, branch, no-memory");

  await b("对话历史").click();
  const thread = {
    title: "秋林事件回顾",
    messages: [
      { role: "user", content: "最初的档案登记号是什么？" },
      { role: "assistant", content: "Amber-871" },
      ...Array.from({ length: 70 }, (_, i) => ({
        role: i % 2 ? "assistant" : "user",
        content: "散步路线 " + i,
      })),
    ],
  };
  await b("导入对话").click();
  await q("dialog input[type=file]").setInputFiles(
    file("archive.json", JSON.stringify(thread), "application/json"),
  );
  await q("dialog .archive-count").waitFor();
  await b("导入对话", q("dialog")).click();
  await q("dialog").waitFor({ state: "hidden" });
  await q('.history-preview article[data-index="0"]').waitFor();
  assert.equal(await q(".history-preview article").count(), 48);
  await b("最新消息").click();
  await q('.history-preview article[data-index="71"]').waitFor();
  await page.getByLabel("搜索历史对话").fill("Amber-871");
  await q('.history-preview article.match[data-index="1"]').waitFor();
  const [download] = await Promise.all([page.waitForEvent("download"), b("导出对话").click()]);
  assert.deepEqual(JSON.parse(readFileSync(await download.path(), "utf8")).messages, thread.messages);
  await b("继续对话").click();
  await q(".history-break").waitFor();
  await b(/选择模型，/).click();
  await b(/本地摘录/, q(".floating-menu")).click();
  await page.keyboard.press("Escape");
  const before = calls().length;
  await send("请回忆档案登记号，写出原始编号。");
  await b(/查看本轮带入的早期原文/).click();
  await q("article.match").last().waitFor();
  assert.match(await q("article.match").last().innerText(), /Amber-871/);
  assert.equal(calls().length, before);
  await b("导入对话").click();
  const event = (type, message) => JSON.stringify({ type: "event_msg", payload: { type, message } });
  const log = [
    event("user_message", "original"),
    event("agent_reasoning", "hidden"),
    event("agent_message", "visible response"),
  ];
  await q("dialog input[type=file]").setInputFiles(file("example.jsonl", log.join("\n"), "application/json"));
  await page.getByLabel("编辑第 1 条文字").fill("approved");
  await b("预览所选文字").click();
  await b("导入对话", q("dialog")).click();
  await page.getByLabel("来源平台").selectOption("Codex");
  await page.getByText("visible response", { exact: true }).first().waitFor();
  const preview = await q(".history-preview").innerText();
  assert.match(preview, /approved/);
  assert.doesNotMatch(preview, /hidden|original/);
  console.log("PASS archive pagination, search, export, earlier history, local JSONL review");
  await page.goto(origin + "#settings");
  const sharedKey = randomBytes(32).toString("hex");
  async function importPart(name) {
    const bundle = {
      format: "AgentDemo.memory",
      version: 1,
      spaces: [{ name }],
      items: [
        {
          key: sharedKey,
          kind: "document",
          source_type: "note",
          tags: [],
          location: null,
          versions: [{ title: "合用纪要", content: "同一份正文", created_at: "2026-12-01T12:30:00Z" }],
          links: { [name]: "manual" },
        },
      ],
      presets: [],
      traits: [],
    };
    await q(".transfer input[type=file]").setInputFiles(
      file("project.json", JSON.stringify(bundle), "application/json"),
    );
    await b("确认迁入").waitFor();
  }
  await importPart("前站");
  await b("确认迁入").click();
  await b("查看资料库").waitFor();
  await importPart("后站");
  const checkbox = page.getByLabel("补齐这 1 条空间归属");
  assert(!(await checkbox.isChecked()));
  await q(".transfer-preview summary").filter({ hasText: "可补齐的空间归属" }).click();
  await page.getByText(/合用纪要 → 后站/).waitFor();
  await checkbox.check();
  await scan("Cross-space transfer");
  await b("确认迁入").click();
  await page.getByText(/已补齐的空间归属/).waitFor();
  const [archive] = await Promise.all([page.waitForEvent("download"), b("导出明文文件").click()]);
  const exported = JSON.parse(readFileSync(await archive.path(), "utf8"));
  const shared = exported.items.filter((item) => item.key === sharedKey);
  assert.equal(shared.length, 1);
  assert.deepEqual(shared[0].links, { 前站: "manual", 后站: "manual" });
  assert.equal(calls().length, before);
  await ctx.close();
  console.log("PASS split library transfer, explicit membership recovery, round-trip export");
}

// Hold exactly one real request, releasing the gate even if an assertion fails.
async function withDelayedRequest(page, url, trigger, whilePending, method = "GET", statusCode = 200) {
  const gate = Promise.withResolvers();
  await page.route(url, async route => {
    await gate.promise;
    await route.continue();
  }, { times: 1 });
  let response;
  try {
    const [request] = await Promise.all([page.waitForRequest(url), trigger()]);
    assert.equal(request.method(), method);
    await whilePending();
    response = page.waitForResponse(res => res.request() === request);
  } finally {
    gate.resolve();
  }
  const status = await response;
  assert.equal(status.status(), statusCode);
  assert.equal(await status.finished(), null);
}

function withDelayedMcpStatus(page, trigger, whilePending) {
  return withDelayedRequest(page, origin + "api/mcp/servers", trigger, whilePending);
}

async function pairedViews() {
  const { page, ctx, q, b, send, scan, user, password } = await open(false, true);
  const second = await browser.newContext({ locale: "zh-CN", viewport: { width: 1260, height: 850 } });
  const web = await second.newPage();
  web.setDefaultTimeout(14000);
  web.on("pageerror", (error) => errors.push(error.message));
  web.on("response", watchResponse);
  web.on("request", (request) => {
    if (/^https?:/.test(request.url()) && !request.url().startsWith(origin)) errors.push("Off-origin request");
  });
  const button = (name) => web.getByRole("button", { name, exact: true });
  await b(/选择模型，Orchid/).click();
  const modelSettings = page.getByRole("link", { name: "打开模型设置" });
  assert.equal(await modelSettings.getAttribute("href"), origin + "#setup-models");
  await page.keyboard.press("Escape");
  await send("在独立客户端记录候机楼 Gate-118");
  await q(".message.assistant > .message-actions").waitFor();
  const link = page.getByRole("link", { name: "在浏览器打开当前对话" });
  const href = await link.getAttribute("href");
  assert.equal(new URL(href).origin + "/", origin);
  assert.equal(new URL(href).search, "");
  assert.match(new URL(href).hash, /^#chat\/[\da-f-]{36}$/);
  await scan("Desktop handoff");
  await b("新对话").click();
  await send("这是另一段对话 Gate-442");
  await q(".message.assistant > .message-actions").waitFor();

  await web.goto(href);
  await web.locator("#auth-username").fill(user);
  await web.locator("#auth-password").fill(password);
  await button("进入工作区").click();
  await web.locator(".message.user").filter({ hasText: "Gate-118" }).waitFor();
  assert.doesNotMatch(await web.locator(".message-list").innerText(), /Gate-442/);
  assert.equal(new URL(web.url()).hash, "#chat");
  await web.getByRole("button", { name: /选择模型，Orchid/ }).click();
  await web.getByText(/右键系统托盘中的 AgentDemo 图标/).waitFor();
  assert.equal(await web.getByRole("link", { name: "打开模型设置" }).count(), 0);
  await web.keyboard.press("Escape");
  await web.locator("#chat-input").fill("网页草稿不要覆盖");
  await q(".conversation-select").nth(1).click();
  await q(".message.user").filter({ hasText: "Gate-118" }).waitFor();
  // Deliver the real SSE response only after the other view adds an approval.
  // Holding a single history GET would race two refreshes and background sync.
  const stored = Promise.withResolvers();
  const release = Promise.withResolvers();
  const chat = origin + "api/conversations/chat/stream";
  await page.route(chat, async route => {
    try {
      const response = await route.fetch({timeout: 12000, maxRedirects: 0});
      assert.equal(response.status(), 200);
      assert.match(await response.text(), /event: done/);
      stored.resolve();
      await release.promise;
      await route.fulfill({response});
    } catch (err) {
      stored.reject(err);
      errors.push("Could not deliver the held chat response");
      await route.abort().catch(() => {});
    }
  }, {times: 1});
  let approval;
  try {
    await Promise.all([page.waitForRequest(chat), send("新增核对 Station-775"), stored.promise]);
    await web.bringToFront();
    await web.locator(".message.user").filter({ hasText: "Station-775" }).waitFor();
    assert.equal(await web.locator("#chat-input").inputValue(), "网页草稿不要覆盖");
    await web.locator("#chat-input").fill("请读取这个链接 https://example.com/fixture");
    await button("发送消息").click();
    await web.locator(".confirmation-actions").first().waitFor();
    approval = await web.locator(".tool-step.blocked").getAttribute("data-approval");
    assert(approval, "the other window must have a durable approval");
  } finally {
    release.resolve();
  }
  await q(".message.assistant > .message-actions").nth(1).waitFor();
  await page.bringToFront();
  await b(/确认执行/).waitFor();
  assert.equal(await b("确认执行").count(), 1);
  assert.equal(await q(".tool-step.blocked").getAttribute("data-approval"), approval);
  assert.match(await q(".tool-step.blocked").innerText(), /example\.com\/fixture/);
  await q("#chat-input").fill("客户端草稿");
  await capture(page, "overlap-approval");
  await b("取消", q(".confirmation-actions")).click();
  await b(/确认执行/).waitFor({ state: "hidden" });
  await web.bringToFront();
  await web.locator(".confirmation-actions").first().waitFor({ state: "hidden" });
  assert.deepEqual(readLines("fetch.txt"), []);

  await button("新建空间").click();
  await web.getByRole("dialog").getByRole("button", { name: "项目", exact: true }).click();
  await web.getByLabel("空间名称").fill("共享航程");
  await web.getByRole("dialog").getByRole("button", { name: "创建空间", exact: true }).click();
  await web.getByRole("dialog").waitFor({ state: "hidden" });
  await page.bringToFront();
  await b(/^共享航程/).waitFor();
  assert.equal(await q("#chat-input").inputValue(), "客户端草稿");
  await button("退出登录").click();
  await button("进入工作区").waitFor();
  await page.getByTitle("工作区设置").click();
  await q(".local-address").waitFor();
  assert.match(await q(".local-address").innerText(), /127\.0\.0\.1/);
  await scan("Local settings");
  const services = q(".model-services");
  const rows = services.locator(".service-role");
  assert.equal(await rows.count(), 8);
  assert.match(await rows.first().innerText(), /Orchid/);
  const connections = services.locator('[data-service="mcp"] .mcp-catalog');
  const refresh = b("刷新服务 fetch", connections);
  await page.setViewportSize({ width: 320, height: 620 });
  for (const [i, variable] of [
    "LLM_API_KEY", "SECONDARY_LLM_API_KEY", "LOCAL_LLM_MODELS", "EMBEDDING_API_KEY", "RAG_RERANK_API_KEY",
    "CHAT_SERVICES", "WEB_SEARCH_API_KEY", "MCP_CLIENT_ENABLED",
  ].entries()) {
    const row = rows.nth(i);
    const expand = () => row.locator("summary").click();
    if (variable === "MCP_CLIENT_ENABLED") {
      // This GET belongs to lazy mounting, before the refresh button exists.
      await withDelayedMcpStatus(page, expand, async () => {
        await connections.getByText("正在读取连接状态…", {exact: true}).waitFor();
        assert.equal(await refresh.count(), 0);
      });
      await refresh.click({ trial: true });
    } else {
      await expand();
    }
    const template = await row.locator("pre").innerText();
    assert(template.includes(variable + "="));
    assert.doesNotMatch(template, /Orchid|Cedar|secret|test-key/);
    assert(await row.evaluate((node) => node.scrollWidth <= node.clientWidth + 1));
  }
  const catalog = connections.getByText("@resource(fetch) <memo://project/handoff>");
  const resources = b("资源目录", connections);
  await withDelayedMcpStatus(page, async () => {
    const [rescan] = await Promise.all([
      page.waitForResponse(origin + "api/mcp/refresh?server_name=fetch"),
      refresh.click(),
    ]);
    assert.equal(rescan.request().method(), "POST");
    assert.equal(rescan.status(), 200);
  }, async () => {
    // Open the directory before metadata from the explicit refresh arrives.
    await resources.click();
    await catalog.waitFor();
  });
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  await catalog.waitFor();
  assert.equal(await resources.getAttribute("aria-pressed"), "true");
  assert.doesNotMatch(await connections.innerText(), /资料正文/);
  await connections.scrollIntoViewIfNeeded();
  await scan("MCP resource directory");
  await capture(page, "mcp-settings");
  await b("提示词目录", connections).click();
  await connections.getByText("@prompt(fetch) <review>").waitFor();
  assert.doesNotMatch(await connections.innerText(), /只列出待确认/);
  const primary = rows.first();
  await primary.locator("select").nth(0).selectOption("responses");
  await primary.locator("select").nth(1).selectOption("api-key");
  await primary.locator("select").nth(2).selectOption("full");
  assert.match(await primary.locator("pre").innerText(), /"protocol":"responses","endpoint_mode":"full","auth":"api-key"/);
  const webSearch = rows.nth(6);
  await webSearch.locator("select").first().selectOption("searxng");
  await webSearch.getByLabel("原文页数上限").selectOption("2");
  assert.match(await webSearch.locator("pre").innerText(), /WEB_SEARCH_FETCH_MAX_PAGES=2/);
  assert.match(await webSearch.innerText(), /排除 1 个域名/);
  assert.doesNotMatch(await webSearch.innerText(), /blocked\.example\.org/);
  await webSearch.locator('input[type=checkbox]').last().uncheck();
  assert.match(await webSearch.locator("pre").innerText(), /WEB_SEARCH_PROVIDER=searxng/);
  assert.match(await webSearch.locator("pre").innerText(), /WEB_SEARCH_FETCH_RESULTS=false/);
  assert.equal(await services.locator("input[type=password]").count(), 0);
  await scan("Narrow self-hosted model templates");
  console.log("PASS separate service status, blank deployment examples and 320px settings");
  await second.close();
  await ctx.close();
  console.log("PASS independent sessions, exact chat, cross-view updates, drafts, approvals, library and logout");
}

async function webRun() {
  const { page, ctx, b, q, send, scan } = await open();
  const pending = q(".tool-step.blocked").filter({has:b("确认执行")});
  await send("请联网搜索星云系统的最新发布说明，标明来源。");
  await b("确认执行").waitFor();
  assert.deepEqual(readLines("searched.txt"), []);
  assert.match(await pending.innerText(), /搜索公开网页/);
  assert.match(await pending.innerText(), /web_search/);
  assert.match(await pending.innerText(), /http-json/);
  assert.match(await pending.innerText(), /127\.0\.0\.1/);
  assert.match(await pending.innerText(), /查询词/);
  assert.doesNotMatch(await pending.innerText(), /标明来源/);
  assert.match(await pending.innerText(), /有效至/);
  await capture(page, "search-review");
  assert.equal(await b("用已有内容回答").count(), 0);
  await b("确认执行").click();
  await b("用已有内容回答").waitFor();
  assert.deepEqual(readLines("searched.txt"), ["query"]);
  assert.deepEqual(readLines("web-reads.txt"), []);
  assert.match(await pending.innerText(), /docs\.example\.org\/Release/);
  await b("确认执行").click();
  await pending.getByText(/news\.example\.net/).waitFor();
  assert.deepEqual(readLines("web-reads.txt"), ["read"]);
  await page.reload();
  await b("用已有内容回答").waitFor();
  await scan("Resume page evidence");
  await capture(page, "search-pending");
  await b("用已有内容回答").click();
  await q(".web-evidence").waitFor();
  await b("发送消息").waitFor();
  await page.reload();
  await b(/查看网页来源 W1/).first().waitFor();
  assert.equal(await q(".message.assistant").count(), 1);
  assert.match(await q(".markdown-body").innerText(), /30 天/);
  assert.equal(await q(".web-source").count(), 3);
  assert.equal(await q(".web-status.read").count(), 1);
  assert.equal(await q(".web-status.snippet").count(), 2);
  assert.doesNotMatch(await q(".message-list").innerText(), /隐藏的结果|重复索引/);
  await b(/查看网页来源 W1/).first().click();
  const source = q(".web-source[open]");
  assert.match(await source.innerText(), /离线缓存最长 30 天/);
  assert.equal(await source.locator("a").getAttribute("href"), "https://docs.example.org/Release");
  assert.equal(await b("保存网页内容").count(), 1);
  await scan("Grounded web evidence");
  await page.setViewportSize({width:1366, height:1090});
  await q(".message-list").evaluate(node => { node.scrollTop = 0; });
  await capture(page, "search-result");
  await page.setViewportSize({width:320, height:700});
  await b(/查看网页来源 W2/).click();
  await q(".web-source[data-source=W2][open]").waitFor();
  await scan("Web evidence at 320px");
  await q("#chat-input").fill("这是一篇多行草稿\n".repeat(5));
  await q(".message-list").evaluate(node => { node.scrollTop = 0; });
  const jump = await q(".jump-latest").boundingBox();
  const input = await q(".composer-input-shell").boundingBox();
  const reading = await q(".message-list").boundingBox();
  assert(jump && jump.y + jump.height <= input.y, "jump button overlaps input");
  assert(reading.y + reading.height <= jump.y + 1, "jump button overlaps the reading area");
  await b("回到底部").click();
  await q(".jump-latest").waitFor({state:"detached"});
  assert(await q(".message-list").evaluate(n => n.scrollHeight - n.scrollTop - n.clientHeight < 3));
  await q("#chat-input").fill("");
  await q(".web-source[data-source=W2]").evaluate(node => node.scrollIntoView({block: "center"}));
  await capture(page, "search-phone");
  assert.deepEqual(readLines("searched.txt"), ["query"]);
  assert.deepEqual(readLines("web-reads.txt"), ["read"]);
  await ctx.close();
  console.log("PASS HTTP search, source grouping, approval before requests, exact URL, skip remaining and inspect citations");
}

async function unsentDrafts() {
  const {page, ctx, q, b, send, scan} = await open();
  await send("周会计划 A23");
  await q(".message.assistant > .message-actions").waitFor();
  const input = q("#chat-input");
  const history = q(".conversation-select[title]").filter({hasText:"A23"});
  const draft = "  新问题还没有决定\n下一行保留空格。  ";
  const local = "这行只在本机查找";
  const sent = [];
  page.on("request", req => {
    if (req.method() === "POST" && req.url().includes("/conversations/chat/")) sent.push(req.url());
  });
  const before = calls().length;
  await b("新对话").click();
  await b(/记忆范围/).click();
  await b(/无记忆/, q("[role=dialog]")).click();
  await b("应用范围").click();
  await input.fill(draft);
  await history.click();
  await q(".message.user").waitFor();
  assert.equal(await input.inputValue(), "");
  const resume = b("继续草稿 1");
  await resume.waitFor();
  assert.doesNotMatch(await q(".unsent-drafts").innerText(), /新问题|下一行/);
  await b(/选择模型，/).click();
  await b(/本地摘录/, q(".floating-menu")).click();
  await page.keyboard.press("Escape");
  await input.fill(local);
  await scan("Unsent draft");
  await capture(page, "unsent-draft");
  await resume.click();
  await b("记忆范围，无记忆").waitFor();
  await b("选择模型，Orchid").waitFor();
  assert.equal(await input.inputValue(), draft);
  await history.click();
  await b("记忆范围，通用").waitFor();
  await b("选择模型，本地摘录").waitFor();
  assert.equal(await input.inputValue(), local);
  await page.setViewportSize({width: 320, height: 640});
  await b("打开导航").click();
  await b("丢弃草稿 1").click();
  await b("保留草稿 1").waitFor();
  await scan("Draft actions at 320px");
  await page.keyboard.press("Escape");
  await resume.waitFor();
  await b("丢弃草稿 1").click();
  await b("确认丢弃草稿 1").click();
  await q(".unsent-drafts").waitFor({state: "detached"});
  assert(await b("新对话").evaluate(node => node === document.activeElement));
  assert.equal(await input.inputValue(), local);
  assert.deepEqual(sent, []);
  assert.equal(calls().length, before);
  await ctx.close();
  console.log("PASS drafts kept in this window, exact text, original model and memory scope, no send on restore");
}

async function lateResponses() {
  const {page, ctx, q, b, send} = await open();
  await send("前期计划 B72");
  await b("从这里续聊").waitFor();
  const history = q(".conversation-select[title]").filter({hasText: /^前期计划 B72/});
  await history.waitFor();
  const before = calls().length;
  const input = q("#chat-input");
  const posts = [];
  page.on("request", req => {
    const path = new URL(req.url()).pathname;
    if (req.method() === "POST" && /^\/api\/(?:task-schedules|conversations(?:\/chat\/stream)?)$/.test(path)) {
      posts.push(path);
    }
  });
  const first = "历史记录还没加载好时写下的草稿";
  await withDelayedRequest(page, origin + "api/conversations", () => page.reload(), async () => {
    await b("选择模型，Orchid").click();
    await b(/本地摘录/, q(".floating-menu")).click();
    await page.keyboard.press("Escape");
    await input.fill(first);
  });
  await history.waitFor();
  assert.equal(await input.inputValue(), first);
  assert.equal(await q(".message-list .message").count(), 0);
  await b("选择模型，本地摘录").waitFor();
  await history.click();
  await b("继续草稿 1").waitFor();
  await b("从这里续聊").waitFor();
  assert.equal(await input.inputValue(), "");
  const second = "等副本创建时输入的内容";
  await Promise.all([
    page.getByText("已创建独立副本，可在最近对话中打开", {exact: true}).waitFor(),
    withDelayedRequest(page, "**/api/workspace/history/*/continue",
      () => b("从这里续聊").click(), () => input.fill(second), "POST", 201),
  ]);
  const fork = q(".conversation-select[title]").filter({hasText: /^分支 · /});
  await fork.waitFor();
  assert.equal(await input.inputValue(), second);
  await capture(page, "late-branch");
  await fork.click();
  await b("从这里续聊").waitFor();
  assert.equal(await input.inputValue(), "");
  await history.click();
  assert.equal(await input.inputValue(), second);
  await b("添加与操作").click();
  await b("定时执行").click();
  await b("关闭计划设置").press("Enter");
  await q(".schedule-composer").waitFor({state: "hidden"});
  assert.equal(await input.inputValue(), second);
  assert.deepEqual(posts, []);
  await b("对话历史").click();
  await q(".history-row").filter({hasText: /^前期计划 B72/}).click();
  await q(".history-head h3").filter({hasText: /^前期计划 B72/}).waitFor();
  await b("删除对话", q(".history-head")).click();
  const third = "只保留在未被删除的副本里";
  await withDelayedRequest(page, "**/api/conversations/*", () => b("确认删除").click(), async () => {
    await fork.click();
    await b("从这里续聊").waitFor();
    await input.fill(third);
  }, "DELETE", 204);
  await history.waitFor({state: "detached"});
  assert.equal(await input.inputValue(), third);
  await b("继续草稿 1").click();
  await b("选择模型，本地摘录").waitFor();
  assert.equal(await input.inputValue(), first);
  await fork.click();
  assert.equal(await input.inputValue(), third);
  assert.deepEqual(posts, []);
  assert.equal(calls().length, before);
  await ctx.close();
  console.log("PASS late history, fork and deletion preserve drafts, keyboard dismissal creates no task");
}

async function capabilityQuestions() {
  const {page, ctx, q, b, send} = await open();
  const start = calls().length;
  const searches = readLines("searched.txt");
  const reads = readLines("web-reads.txt");
  for (const [i, question] of ["你有没有 web_search 工具？", "你能不能搜最新新闻？"].entries()) {
    await send(question);
    await q(".message.assistant > .message-actions").nth(i).waitFor();
    await b("发送消息").waitFor();
    const reply = q(".message.assistant").nth(i);
    assert.match(await reply.locator(".markdown-body").innerText(), /web_search/);
    assert.match(await reply.locator(".trace-scope").innerText(), /本机直接返回/);
    assert.equal(await b("确认执行").count(), 0);
    assert.equal(await q(".tool-step").count(), 0);
    assert.equal(calls().length, start);
  }
  await capture(page, "capability");
  await send("Do you support dark mode?");
  await q(".message.assistant > .message-actions").nth(2).waitFor();
  const last = q(".message.assistant").last();
  assert.match(await last.locator(".trace-scope").innerText(), /Orchid/);
  assert.doesNotMatch(await last.locator(".markdown-body").innerText(), /已加载的工具/);
  assert.equal(calls().length, start + 1);
  assert.deepEqual(readLines("searched.txt"), searches);
  assert.deepEqual(readLines("web-reads.txt"), reads);
  await ctx.close();
  console.log("PASS capability questions need no approval, model or search, unrelated questions reach the model");
}

async function correctSubject() {
  const {page, ctx, q, b, send, scan} = await open();
  const before = calls().length;
  for (const name of ["青岚", "星海"]) {
    await b("新建空间").click();
    await b("项目", q("dialog")).click();
    await page.getByLabel("空间名称").fill(name);
    await page.getByLabel("自动匹配关键词").fill(name);
    await b("创建空间", q("dialog")).click();
    await b("在这里提问").waitFor();
    await q("dialog").waitFor({state: "hidden"});
  }
  const localReply = async text => {
    await b("新对话").click();
    if (!await b("选择模型，本地摘录").count()) {
      await b(/选择模型，/).click();
      await b(/本地摘录/, q(".floating-menu")).click();
      await page.keyboard.press("Escape");
    }
    await b("选择模型，本地摘录").waitFor();
    await send(text);
    await q(".message.assistant > .message-actions").waitFor();
    await b("发送消息").waitFor();
    return q(".message.assistant");
  };
  const saved = await localReply("青岚项目的负责人是林夏。");
  assert.match(await saved.innerText(), /已记住/);
  await b("长期记忆").click();
  await b("更正", q(".memory-row").filter({hasText: "林夏"})).click();
  await q("dialog textarea").fill("星海项目的负责人是周遥。");
  await q("dialog").getByLabel("所属空间").selectOption({label: "星海"});
  await b("保存更正", q("dialog")).click();
  await q(".memory-row").filter({hasText: "周遥"}).waitFor();
  await b("知识图谱").click();
  await page.getByLabel("图谱空间").selectOption({label: "星海"});
  await q('.map-dot[aria-label*="周遥"]').waitFor();
  await q('.map-dot[aria-label*="星海"]').first().waitFor();
  assert.equal(await q('.map-dot[aria-label*="青岚"], .map-dot[aria-label*="林夏"]').count(), 0);
  if (process.env.AGENTDEMO_QA_ENCODER === "1") {
    assert.doesNotMatch(await q(".map-explorer").innerText(), /语义模型不可用/);
  }
  await scan("Corrected graph");
  await q(".work-toast").waitFor({state: "hidden"});
  await capture(page, "correction-map");
  const old = await localReply("青岚项目的负责人是谁？");
  assert.equal(await old.locator(".citation-list details").count(), 0);
  assert.doesNotMatch(await old.innerText(), /星海|周遥/);
  const corrected = await localReply("星海项目的负责人是谁？");
  assert.equal(await corrected.locator(".citation-list details").count(), 1);
  assert.match(await corrected.locator(".markdown-body").innerText(), /周遥/);
  assert.equal(calls().length, before);
  await capture(page, "correction-answer");
  await ctx.close();
  console.log("PASS cross-project corrections move the graph and citations to the right project, locally");
}

async function ticketLookup() {
  const { page, ctx, q, b, send, scan } = await open();
  const count = calls().length;
  await b("资料库").click();
  await b("导入资料").click();
  await q("dialog input[type=file]").first().setInputFiles([
    file("检修日志甲.txt", "主机检修工单 TK-7810 的恢复地点是北区机房。"),
    file("检修日志乙.txt", "主机检修工单 TK-78101 的恢复地点是南区机房。"),
  ]);
  await b("导入 2 份").click();
  await b("完成", q("dialog")).click();
  await q(".source-card").nth(1).waitFor();
  await b("全选本页").click();
  await b("就选中资料提问").click();
  await b(/选择模型，/).click();
  await b(/本地摘录/, q(".floating-menu")).click();
  await page.keyboard.press("Escape");
  const questions = [
    "资料中主机检修工单 TK-7810 的恢复地点是哪儿？",
    "资料中主机检修工单 TK-7819 的恢复地点是哪儿？",
    "比较工单 TK-78101 和 TK-7810 的恢复地点",
    "比较工单 TK-7810 和 TK-7819 的恢复地点"
  ];
  for (const [i, question] of questions.entries()) {
    await send(question);
    await q(".message.assistant > .message-actions").nth(i).waitFor();
    await b("发送消息").waitFor();
    const reply = q(".message.assistant").nth(i);
    const body = await reply.innerText();
    assert.equal(await reply.locator(".citation-list details").count(), [1, 0, 2, 1][i]);
    if (i === 0) {
      assert.match(body, /北区机房/);
      assert.doesNotMatch(body, /南区机房|TK-78101/);
    } else if (i === 1) {
      assert.match(body, /没有找到/);
      assert.doesNotMatch(body, /机房|TK-7810/);
      await capture(page, "ticket-miss");
    } else if (i === 2) {
      assert.match(body, /北区机房/);
      assert.match(body, /南区机房/);
      assert.doesNotMatch(body, /本轮引文未覆盖/);
    } else {
      assert.match(body, /北区机房/);
      assert.doesNotMatch(body, /南区机房|TK-78101/);
      assert.match(body, /本轮引文未覆盖 TK-7819/);
      await q(".work-toast").waitFor({state: "hidden"});
      await capture(page, "ticket-partial");
    }
  }
  // The first 900-character paragraph ends one digit before the real number.
  await b("资料库").click();
  await b("导入资料").click();
  await q("dialog input[type=file]").first().setInputFiles(
    file("跨段工单.txt", "巡".repeat(893) + "TK-78190的恢复地点在西区机房。"),
  );
  await b("导入 1 份").click();
  await b("完成", q("dialog")).click();
  const longFile = page.getByRole("checkbox", {name: /选择 跨段工单/});
  await longFile.waitFor();
  if (await b("取消选择").count()) await b("取消选择").click();
  await longFile.check();
  await b("就选中资料提问").click();
  await b(/选择模型，/).waitFor();
  if (!await b("选择模型，本地摘录").count()) {
    await b(/选择模型，/).click();
    await b(/本地摘录/, q(".floating-menu")).click();
    await page.keyboard.press("Escape");
  }
  await send("查询工单 TK-7819 的恢复地点");
  await q(".message.assistant > .message-actions").first().waitFor();
  const miss = q(".message.assistant").first();
  assert.match(await miss.innerText(), /没有找到/);
  assert.doesNotMatch(await miss.innerText(), /西区|TK-78190/);
  assert.equal(await miss.locator(".citation-list details").count(), 0);
  await send("查询工单 TK-78190 的恢复地点");
  await q(".message.assistant > .message-actions").nth(1).waitFor();
  const hit = q(".message.assistant").nth(1);
  assert.match(await hit.innerText(), /TK-78190的恢复地点在西区机房/);
  assert.equal(await hit.locator(".citation-list details").count(), 1);
  assert.equal(calls().length, count);
  await ctx.close();
  console.log("PASS local retrieval separates adjacent and split identifiers, no unrelated fallback, comparison covers both");
}

async function emptyPage() {
  const { page, ctx, q, b, send } = await open();
  const start = calls().length;
  const searches = readLines("searched.txt");
  const pending = q(".tool-step.blocked").filter({has:b("确认执行")});
  await b("新建空间").click();
  await b("项目", q("dialog")).click();
  await page.getByLabel("空间名称").fill("网页核查");
  await b("创建空间", q("dialog")).click();
  await b("在这里提问").click();
  await b(/画像与记忆/).click();
  await page.getByLabel("在此空间自动保存问答").check();
  await page.keyboard.press("Escape");
  await send("请联网搜索星云系统空白页的最新发布说明，标明来源。");
  await b("确认执行").click();
  await pending.getByText(/docs\.example\.org\/Empty/).first().waitFor();
  assert.deepEqual(readLines("empty-reads.txt"), []);
  await b("确认执行").click();
  await q(".message.assistant > .message-actions").waitFor();
  await b("发送消息").waitFor();
  await page.reload();
  const entry = q(".web-source[data-source=W1]");
  await q(".trace-scope").getByText("本机直接返回", {exact: true}).waitFor();
  assert.doesNotMatch(await q(".trace-scope").innerText(), /Orchid/);
  await entry.locator("summary").click();
  assert.match(await entry.innerText(), /正文未取得/);
  assert.match(await entry.innerText(), /搜索摘要/);
  assert.doesNotMatch(await q(".message-list").innerText(), /No more content|30 天|已读正文/);
  assert.equal(await q(".web-source").count(), 1);
  assert.equal(await b("保存网页内容").count(), 0);
  assert.equal(await q(".tool-step.failed").count(), 1);
  assert.equal(await q(".tool-step.success").count(), 1);
  assert.deepEqual(readLines("searched.txt"), [...searches, "query"]);
  assert.deepEqual(readLines("empty-reads.txt"), ["read"]);
  // With no readable body, report the saved snippets without another model request.
  const answer = await q(".message.assistant .markdown-body").innerText();
  assert.match(answer, /未能读取网页正文/);
  assert.match(answer, /星云系统 2.0 新增离线阅读/);
  assert.equal(calls().length, start);
  // Auto-saving an answer with a real search snippet is separate from saving a page.
  await b("已保存为片段").waitFor();
  await capture(page, "empty-fetch");
  await send("请读取并总结 https://docs.example.org/Empty");
  await b("确认执行").waitFor();
  assert.deepEqual(readLines("empty-reads.txt"), ["read"]);
  await b("确认执行").click();
  const skipped = page.getByText("未取得结果，未自动保存为片段", {exact: true});
  await skipped.waitFor();
  await b("发送消息").waitFor();
  await page.reload();
  await skipped.waitFor();
  assert.equal(await b("已保存为片段").count(), 1);
  assert.equal(await b("保存网页内容").count(), 0);
  assert.equal(await q(".tool-step.failed").count(), 2);
  assert.deepEqual(readLines("empty-reads.txt"), ["read", "read"]);
  assert.equal(calls().length, start);
  await capture(page, "no-result");
  await ctx.close();
  console.log("PASS empty Fetch remains failed after reload, only a real snippet qualifies for auto-save");
}

async function guidedRun() {
  const { page, ctx, b, q, send, scan } = await open();
  await b(/分步执行，/).click();
  await page.getByLabel("开启分步执行").check();
  await page.getByLabel("分步执行上限").selectOption("3");
  await scan("Agent settings");
  await capture(page, "agent-settings");
  await page.keyboard.press("Escape");
  await send("帮我查一下会议在哪个厅举行，再核对这个厅有多少人登记参会。");
  const pending = q(".tool-step.blocked").filter({ has: b("确认执行") });
  const approve = b("确认执行");
  await approve.waitFor();
  assert.match(await pending.innerText(), /check_meeting/);
  assert.deepEqual(readLines("meeting.txt"), []);
  await capture(page, "first-step");
  assert.match(await q(".message-list").innerText(), /第 1 \/ 3 步/);
  await approve.click();
  await page.getByText("第 2 / 3 步", {exact:true}).waitFor();
  await approve.waitFor();
  assert.deepEqual(readLines("meeting.txt"), ["room"]);
  const secondApproval = await pending.getAttribute("data-approval");
  assert(secondApproval, "a visible approval must already be stored");
  assert.match(await pending.innerText(), /有效至/);
  await page.reload();
  await approve.waitFor();
  assert.equal(await pending.getAttribute("data-approval"), secondApproval);
  await page.getByText("第 2 / 3 步", {exact:true}).waitFor();
  await scan("Second approval after reload");
  assert.match(await pending.innerText(), /青云厅/);
  assert.deepEqual(readLines("meeting.txt"), ["room"]);
  assert.match(await pending.innerText(), /本机进程/);
  assert.match(await pending.innerText(), /有效至/);
  await capture(page, "agent-approval");
  await page.setViewportSize({ width: 320, height: 700 });
  await approve.scrollIntoViewIfNeeded();
  assert(await q(".chat-controls").evaluate(n => n.scrollWidth <= n.clientWidth + 1));
  await scan("320px second approval");
  await capture(page, "agent-phone");
  await approve.click();
  await page.getByText("16 人", {exact:true}).waitFor();
  await b("发送消息").waitFor();
  assert.deepEqual(readLines("meeting.txt"), ["room", "people"]);
  await page.reload();
  await page.getByText("已执行 2 步", {exact:true}).waitFor();
  await page.setViewportSize({ width: 1366, height: 1080 });
  await q(".message.assistant").last().locator("summary").first().click();
  await q(".message.assistant").last().getByText("16 人", {exact:true}).waitFor();
  assert.equal(await q(".message.assistant").count(), 1);
  assert.equal(await q(".tool-step.success").count(), 2);
  await scan("Agent answer");
  await q(".message.assistant").last().getByText("16 人", {exact:true}).scrollIntoViewIfNeeded();
  await capture(page, "agent-result");
  assert.doesNotMatch(await q(".message-list").innerText(), /仅用于工具规划|tool_calls/);
  assert.equal(await approve.count(), 0);
  assert.deepEqual(readLines("meeting.txt"), ["room", "people"]);
  await ctx.close();
  console.log("PASS native planning, two independent approvals, mid-run reload, real stdio calls, final evidence");
}

async function mobile() {
  const { page, ctx, q, b, send, scan, compare } = await open(true);
  await compare();
  const start = calls().length;
  await send("请读取并总结这个网页 https://example.com/fixture");
  await b(/确认执行/).waitFor();
  assert.deepEqual(readLines("fetch.txt"), []);
  await scan("Pending approval");
  await capture(page, "approval");
  await page.reload();
  await b(/确认执行/).waitFor();
  assert.deepEqual(readLines("fetch.txt"), []);
  await b(/确认执行/).click();
  await q(".comparison .markdown-body strong").first().waitFor();
  await b("发送消息").waitFor();
  assert.match(await q(".message-list").innerText(), /Fixture-057/);
  assert.deepEqual(readLines("fetch.txt"), ["fetch"]);
  assert.deepEqual(
    calls()
      .slice(start)
      .map((c) => c.markers),
    [["Fixture-057"], ["Fixture-057"]],
  );
  await b(/打开运行详情/).click();
  await b(/工具$/, q(".inspector-tabs")).click();
  const search = page.getByRole("searchbox", { name: "查找工具" });
  await search.fill("nothing-here");
  await page.getByText("没有符合条件的工具。").waitFor();
  await search.fill("fetch");
  await b("只看需确认的工具").click();
  await q(".catalog-tools").getByText("mcp.fetch.fetch", {exact:true}).waitFor();
  await q(".mcp-catalog").scrollIntoViewIfNeeded();
  await capture(page, "inspector");
  await q(".tool-history-card").first().scrollIntoViewIfNeeded();
  await scan("Tool history");
  await page.keyboard.press("Escape");
  await page.setViewportSize({ width: 320, height: 568 });
  assert(await q("#chat-input").isVisible());
  await scan("Small screen");
  await ctx.close();
  console.log("PASS dark mobile approval, refresh, one MCP call, two answers, history, 320px input");
}

async function reviewQueue() {
  const { page, ctx, q, b, send, scan } = await open(true);
  const before = readLines("fetch.txt");
  for (const [i, path] of ["one","two"].entries()) {
    await send("请读取 https://example.com/" + path);
    await b("定位待确认操作，共 " + (i+1) + " 项").waitFor();
  }
  await page.reload();
  const jump = b("定位待确认操作，共 2 项");
  await jump.waitFor();
  await page.setViewportSize({width:320, height:660});
  await q(".execution-trace").first().locator("summary").click();
  for (const path of ["one","two"]) {
    await jump.click();
    const card = q("[data-approval]:focus");
    assert((await card.innerText()).includes("example.com/" + path));
    assert.deepEqual(readLines("fetch.txt"), before);
  }
  await scan("Locate multiple pending approvals at 320px");
  await b("取消",q("[data-approval]:focus")).click();
  await b("定位待确认操作，共 1 项").waitFor();
  await b("定位待确认操作，共 1 项").click();
  assert((await q("[data-approval]:focus").innerText()).includes("example.com/one"));
  await b("取消", q("[data-approval]:focus")).click();
  await q(".review-jump").waitFor({state:"detached"});
  assert.deepEqual(readLines("fetch.txt"), before);
  await ctx.close();
  console.log("PASS mobile navigation across two pending approvals, no accidental execution");
}

// Opt-in, no canned planner responses. Two tool results are deliberately
// unavailable until their corresponding user confirmations.
async function localPlanner() {
  const { page, ctx, b, q, send, scan } = await open();
  page.setDefaultTimeout(85000);
  await page.setViewportSize({width:1366, height:1080});
  const started = Date.now();
  try {
    await b(/分步执行，/).click();
    await page.getByLabel("开启分步执行").check();
    await page.getByLabel("分步执行上限").selectOption("3");
    await page.keyboard.press("Escape");
    await send("请使用会议查询工具先查会议地点，再用查到的厅名查询参会人数。两项都查到后，用中文简短告诉我地点和人数。");
    const pending = q(".tool-step.blocked").filter({has: b("确认执行")});
    const result = q(".markdown-body").last();
    for (const [index, field] of ["room", "people"].entries()) {
      await page.getByText("第 " + (index+1) + " / 3 步", {exact:true}).or(result).first().waitFor();
      assert(await pending.isVisible(), "Planner stopped before " + field);
      assert.match(await pending.innerText(), /check_meeting/);
      assert((await pending.innerText()).includes(field), "Unexpected tool arguments for " + field);
      if (index) {
        await page.reload();
        await pending.waitFor();
        assert.match(await pending.innerText(), /青云厅/);
      }
      assert.deepEqual(readLines("meeting.txt"), ["room"].slice(0, index));
      console.log("Approval", index+1, field, Date.now()-started, "ms");
      await capture(page, "local-agent-approval-" + (index+1));
      await b("确认执行").click();
    }
    await b("发送消息").waitFor();
    assert.deepEqual(readLines("meeting.txt"), ["room", "people"]);
    assert.equal(await b("确认执行").count(), 0);
    const text = await result.innerText();
    assert.match(text, /青云厅/);
    assert.match(text, /16|十六/);
    assert.doesNotMatch(text, /tool_calls?|invoke|<think>|DSML/);
    await page.reload();
    await page.getByText("已执行 2 步", {exact:true}).waitFor();
    assert.equal(await result.innerText(), text);
    await q(".message.assistant").last().locator("summary").first().click();
    assert.equal(await q(".tool-step.success").count(), 2);
    await scan("Real local planner");
    await capture(page, "local-agent-result");
    console.log("PASS live local planner, two approved MCP calls, persisted answer in", Date.now()-started, "ms");
  } catch (error) {
    await capture(page, "local-agent-failure");
    throw error;
  } finally {
    await ctx.close();
  }
}

try {
  if (realPlanner) {
    await localPlanner();
  } else {
    await checkReading({ open, calls, capture, file });
    await bodyMap();
    await webRun();
    await guidedRun();
    await desktop();
    await pairedViews();
    await mobile();
    await reviewQueue();
    await unsentDrafts();
    await ticketLookup();
    await emptyPage();
    await lateResponses();
    await capabilityQuestions();
    await correctSubject();
    await checkGraphRecall({ open, calls, file, capture });
  }
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
