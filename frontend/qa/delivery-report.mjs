// Offline release artifact. Only include named screenshots from synthetic QA workspaces.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { chromium } from "playwright-core";
import { AxeBuilder } from "@axe-core/playwright";

const root = resolve(import.meta.dirname, "../..");
const name = "AgentDemo-2.0-交付报告.html";
const source = resolve(root, "docs", name);
const original = readFileSync(source, "utf8");
const [output, meetingAndSearch, workspace, settings, previews] = process.argv.slice(2);
const documents = new Map([
  ["agent/modernization.md", "决策、实施和复盘"],
  ["desktop/api-review.md", "第三方 API 调用核查"],
  ["desktop/model-services.md", "部署、配置与数据去向"],
  ["memory-workspace/knowledge-map.md", "知识图谱和词云"],
  ["memory-workspace/automatic-memory.md", "自动记忆和中文检索基准"],
  ["desktop/verification.md", "Windows 安装与升级验收"],
  ["../AGENTS.md", "开发与交付规则"],
]);
const agentPictures = {
  "local-agent-approval-1": "本机模型提出地点查询",
  "local-agent-approval-2": "刷新后核对厅名与第二步参数",
  "local-agent-result": "模型回答及两次操作记录",
  "agent-settings": "分步执行与步数上限",
  "search-review": "确认发送的搜索词",
  "search-pending": "阅读正文后选择是否继续",
  "search-result": "展开网页来源与正文",
  "search-phone": "窄屏查看网页引用",
  "mcp-settings": "接入的 MCP 工具",
  "inspector": "对话的运行记录",
  "agent-phone": "窄屏检查执行步骤",
};
const settingsPictures = {
  "desktop-provider": "对话协议与模型名称",
  "desktop-local": "本机推理端点",
  "desktop-embedding": "向量维度与请求参数",
  "desktop-rerank": "独立重排服务",
  "desktop-search": "搜索范围与确认选项",
  "desktop-mcp": "添加远程 MCP 服务",
};
const workspacePictures = {
  "empty-home": "首次打开工作区",
  "model-services": "模型与外部服务入口",
  "knowledge-graph": "查看知识图谱",
  "knowledge-path": "沿关系核对负责人和预算",
  "knowledge-answer": "回到问题的两条依据",
  "knowledge-cloud": "主题词云",
  "knowledge-list": "管理长期记忆",
};

function build() {
  assert(workspace && meetingAndSearch && settings, "Supply release, browser QA, installer QA and native window QA directories");
  const dest = resolve(output, name);
  assert.notEqual(dest, source);
  const setup = resolve(output, "AgentDemo-Setup.exe");
  const hash = createHash("sha256").update(readFileSync(setup)).digest("hex");
  assert(original.includes(hash), "Use the installer verified in this report");
  assert(readFileSync(setup + ".sha256", "utf8").startsWith(hash));
  const revision = execFileSync("git", ["rev-parse", "HEAD"], {cwd: root, encoding: "utf8"}).trim();
  assert.match(revision, /^[0-9a-f]{40}$/);
  const base = "https://github.com/u2piaaa/AgentDemo/blob/" + revision + "/docs/";
  const embeds = {};
  for (const [dir, group] of [[meetingAndSearch, agentPictures], [workspace, workspacePictures], [settings, settingsPictures]]) {
    for (const [key, title] of Object.entries(group)) {
      const image = readFileSync(resolve(dir, key + ".png"));
      assert.equal(image.subarray(0, 8).toString("hex"), "89504e470d0a1a0a");
      embeds[key] = {title, src: "data:image/png;base64," + image.toString("base64")};
    }
  }
  const anchors = new Map([...documents.keys()].map((file, i) => [file, "#doc-" + i]));
  const files = new Map(Array.from(anchors, ([file, id]) => [new URL(file, base).href, id]));
  const notes = Array.from(documents, ([file, title]) => {
    const text = readFileSync(resolve(root, "docs", file), "utf8");
    const markdown = {
      remarkPlugins: [remarkGfm],
      skipHtml: true,
      components: {
        h1: () => null,
        h2: ({children}) => h("h3", null, children),
        h3: ({children}) => h("h4", null, children),
        h4: ({children}) => h("h5", null, children),
        img: ({alt}) => h("span", null, alt),
        table: ({children}) => h("div", {
          className: "table-reader", tabIndex: 0, role: "group", "aria-label": "可横向滚动的表格",
        }, h("table", null, children)),
        a: ({href, children}) => {
          const address = new URL(href, new URL(file, base));
          const anchor = files.get(address.href);
          if (anchor) return h("a", {href: anchor}, children);
          if (address.protocol !== "https:") return h("span", null, children);
          return h("a", {href: address.href, target: "_blank", rel: "noopener noreferrer"}, children);
        },
      },
    };
    return h("details", {key: file, id: anchors.get(file).slice(1), className: "notes"},
      h("summary", null, title),
      h("article", null, h(Markdown, markdown, text), h("a", {href: "#appendix"}, "返回附录目录 ↑")));
  });
  const appendix = renderToStaticMarkup(h("section", {
    className: "appendix", id: "appendix", "aria-labelledby": "appendix-title",
  }, h("h2", {id: "appendix-title"}, "离线附录"),
  h("p", {className: "subtitle"}, "展开相应记录可查看具体参数、操作步骤和历次验证。"), ...notes));
  const guide = "AgentDemo-使用指南.html";
  assert(existsSync(resolve(output, guide)));
  const html = original
    .replace('id="captures">{}</script>', () => 'id="captures">' + JSON.stringify(embeds) + "</script>")
    .replace('href="AgentDemo-项目介绍.html#delivery-rule"', 'href="../AGENTS.md"')
    .replace('href="desktop/guide.md"', 'href="' + guide + '"')
    .replace(/href="([^"]+\.md)"/g, (_, file) => {
      assert(anchors.has(file), "Unknown local documentation link " + file);
      return 'href="' + anchors.get(file) + '"';
    })
    .replace("<!-- embedded-appendix -->", () => appendix);
  writeFileSync(dest, html, "utf8");
  return dest;
}

const file = output ? build() : source;
const browser = await chromium.launch(process.env.CHROME_PATH
  ? { executablePath: process.env.CHROME_PATH } : { channel: "chrome" });
try {
  const context = await browser.newContext({locale: "zh-CN", offline: true});
  const page = await context.newPage();
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", message => { if (message.type() === "error") errors.push(message.text()); });
  page.on("request", req => { if (/^https?:/.test(req.url())) errors.push("Unexpected request"); });
  await page.goto(pathToFileURL(file).href);
  const q = selector => page.locator(selector);
  const layout = async () => assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
    "Layout overflow at " + page.viewportSize().width);
  async function scan() {
    const {violations} = await new AxeBuilder({page}).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    assert.deepEqual(violations.map(v => [v.id, v.nodes.slice(0, 4).map(n => n.target)]), []);
  }
  await page.evaluate(() => {
    for (const ref of document.querySelectorAll('a[href^="#"]')) {
      if (!document.getElementById(ref.hash.slice(1))) throw Error(ref.hash + " is missing");
    }
  });
  if (!output) {
    for (const link of await q('a[href]:not([href^="#"]):not([href^="https:"])').evaluateAll(
      items => items.map(item => item.getAttribute("href").split("#")[0]))) {
      assert(existsSync(resolve(root, "docs", link)), "Missing local source " + link);
    }
  }
  for (const width of [1366, 390, 320]) {
    await page.setViewportSize({width, height: width === 1366 ? 945 : 812});
    await q("#cases button").first().click();
    await page.evaluate(() => window.scrollTo(0, 0));
    await scan();
    if (previews) {
      await page.screenshot({path: resolve(previews, "report-" + width + ".png"), animations: "disabled"});
    }
    for (const [i, expected] of ["16 人", "30 天", "18 万元"].entries()) {
      await q("#cases button").nth(i).click();
      for (let step = 0; step < 3; step++) {
        assert.equal(await q("#counter").innerText(), "0" + (step + 1) + " / 03");
        assert.equal(await q("#previous").isDisabled(), step === 0);
        await layout();
        if (step === 2) assert((await q(".answer").innerText()).includes(expected));
        assert.equal(await q("#inspect").isVisible(), Boolean(output));
        if (output && width === 1366) {
          await q("#inspect").click();
          await q("#photo").evaluate(image => image.decode());
          await q("#zoom").click();
          assert.equal(await q(".pic-window.full").count(), 1);
          await page.keyboard.press("Escape");
        }
        await q("#next").click();
      }
      assert(await q("#previous").isDisabled());
      await q("#steps button").last().click();
      await q("#previous").click();
      assert.equal(await q("#counter").innerText(), "02 / 03");
    }
    for (const [i, label] of ["93.79%", "97.27%", "0.9539"].entries()) {
      await q("#switch-metric button").nth(i).click();
      assert.equal(await q(".strong b").innerText(), label);
      await layout();
    }
    for (const [i, label] of ["无需密钥", "Responses", "127.0.0.1", "1536", "SearXNG", "Streamable HTTP"].entries()) {
      await q("#roles button").nth(i).click();
      assert((await q(".info").innerText()).includes(label));
      if (output) {
        const buttons = q("#api-shots button");
        assert.equal(await buttons.count(), i === 3 ? 2 : 1);
        if (width === 1366) for (const button of await buttons.all()) {
          await button.click();
          await q("#photo").evaluate(image => image.decode());
          await q("#close").click();
        }
      }
      await layout();
    }
    if (output) {
      await q("#album-link").click();
      assert.equal(await q("#pictures button").count(), Object.keys(agentPictures).length + Object.keys(workspacePictures).length + Object.keys(settingsPictures).length);
      await q("#pictures button").last().click();
      await q("#photo").evaluate(image => image.decode());
      await layout();
      if (width === 320) await scan();
      await q("#close").click();
      await q('.details-list [href="#doc-0"]').click();
      await q("#doc-0[open]").waitFor();
      await layout();
      await q(".appendix details").evaluateAll(nodes => nodes.forEach(node => node.open = true));
      await layout();
      if (width === 1366) await scan();
      await q(".appendix details").evaluateAll(nodes => nodes.forEach(node => node.open = false));
    }
    await q('footer a').click();
    await q("#switch-metric button").nth(1).click();
    await q("#roles button").first().click();
  }
  if (output) {
    await q("#pictures img").evaluateAll(images => Promise.all(images.map(image => {
      image.loading = "eager";
      return image.decode();
    })));
  }
  assert.deepEqual(errors, []);
  console.log("PASS", output ? "Illustrated report with offline documentation" : "Source report",
    "· all scenarios, sources, API roles, metrics, layout and accessibility");
} finally {
  await browser.close();
}
