// Generate a local, offline companion to the versioned record from synthetic QA runs only.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { chromium } from "playwright-core";
import { AxeBuilder } from "@axe-core/playwright";

const [out, workspace, planner, testRun, stableRun] = process.argv.slice(2);
assert(out && workspace && planner, "Supply the release directory and two synthetic QA screenshot directories");
assert((!testRun && !stableRun) ||
  (testRun !== stableRun && [testRun, stableRun].every(id => /^\d+$/.test(id ?? ""))));
const root = resolve(import.meta.dirname, "../..");
const read = file => readFileSync(resolve(root, file), "utf8").replaceAll("\r\n", "\n");
const revision = execFileSync("git", ["rev-parse", "HEAD"], {cwd: root, encoding: "ascii"}).trim();
assert.match(revision, /^[a-f0-9]{40}$/);
const repo = "https://github.com/u2piaaa/AgentDemo";
const version = JSON.parse(read("frontend/package.json")).version;
assert.match(version, /^\d+\.\d+\.\d+$/);
const record = read("docs/desktop/reliability.md");
assert(record.startsWith("# AgentDemo " + version + " "));
const setup = resolve(out, "AgentDemo-Setup.exe");
const digest = createHash("sha256").update(readFileSync(setup)).digest("hex");
assert.equal(readFileSync(setup + ".sha256", "utf8").split(/\s+/)[0], digest);
const release = read("docs/desktop/verification.md").split(/^## /m)
  .find(part => part.split("\n")[0].endsWith("Windows " + version));
assert(release?.includes(digest), "The package must match the installer tested for this version");
const guide = readFileSync(resolve(out, "AgentDemo-使用指南.html"), "utf8");
assert(guide.includes("Windows x64 · " + version) && guide.includes(digest) && guide.includes(revision),
  "Generate the guide first from this checkout and the same installer");
const title = "AgentDemo " + version + " 使用与验收";
const headings = ["切换对话", "编号检索", "图谱更正", "搜索与保存", "实施过程", "测试结果", "检索基准", "更新与回退"];
const sections = record.split(/^## /m).slice(1);
assert.equal(sections.length, headings.length);
const evidence = [
  [
    ["unsent-draft", "同一窗口中的草稿入口与已有对话的本地摘录选择"],
    ["late-branch", "等待副本时继续输入，副本留在最近对话"],
    ["overlap-approval", "从另一窗口发起的审批仍可核对，输入框中的文字保留"],
  ],
  [
    ["ticket-miss", "相近编号不会填补未找到的工单"],
    ["ticket-partial", "两份资料中核对两个编号，标明本轮引文缺少的编号"],
  ],
  [
    ["correction-map", "在星海项目中查看更正后的关系和依据"],
    ["correction-answer", "另开对话核对更正后的负责人和引用来源"],
  ],
  [
    ["capability", "询问搜索能力，页面显示本机直接返回"],
    ["empty-fetch", "有搜索摘要，正文未取得，仍可核对出处"],
    ["no-result", "直接读取失败的提示仅保留在聊天和执行记录"],
  ],
  [],
  [
    ["local-agent-approval-1", "本机 Qwen 提出查询会议地点，等待第一次确认"],
    ["local-agent-approval-2", "页面刷新后以青云厅为参数，等待第二次确认"],
    ["local-agent-result", "本机 Qwen 给出地点和人数，两次操作均可核对"],
  ],
];
const link = (url, text) => h("a", {href: url, rel: "noreferrer noopener"}, text);
const markdown = {
  remarkPlugins: [remarkGfm],
  components: {
    a: ({href, children}) => link(new URL(href, repo + "/blob/" + revision + "/docs/desktop/").href, children),
  },
};
function gallery(index) {
  const rows = evidence[index] ?? [];
  if (!rows.length) return null;
  return h("details", null, h("summary", null, "查看实测画面 · " + rows.length + " 张"),
    rows.map(([name, alt]) => {
      const base = name.startsWith("local-agent-") ? planner : workspace;
      const png = readFileSync(resolve(base, name + ".png"));
      assert.equal(png.subarray(0, 8).toString("hex"), "89504e470d0a1a0a");
      return h("figure", {key: name}, h("figcaption", null, alt),
        h("img", {src: "data:image/png;base64," + png.toString("base64"), alt}));
    }));
}
const style = read("frontend/qa/desktop-guide.css") + `
details{margin:18px 0;padding:0 17px;border:1px solid #d8d4f1;border-radius:12px;background:#f8f8ff}
details[open]{padding-bottom:17px}
summary{padding:12px 0;color:#4931aa;cursor:pointer;font-weight:600}
summary:focus-visible{outline:3px solid #6750ca}
figcaption{margin:10px 0 8px}
figure+figure{margin-top:28px}
article{overflow-wrap:anywhere}
td:first-child,th:first-child{width:25%}
section table{table-layout:fixed}
.artifact{margin:18px 0 0;display:flex;gap:6px 18px;flex-wrap:wrap;font-size:14px}
@media(max-width:430px){th,td{font-size:13px;padding:8px 5px}details{padding-inline:8px}}
`;
const logo = "data:image/svg+xml;base64," + readFileSync(resolve(root, "frontend/dist/mark.svg")).toString("base64");
const head = h("head", null, h("meta", {charSet: "utf-8"}), h("title", null, title),
  h("meta", {name: "viewport", content: "width=device-width, initial-scale=1"}),
  h("meta", {httpEquiv: "Content-Security-Policy", content:
    "default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"}),
  h("link", {rel: "icon", href: logo}), h("style", null, style));
const body = h("body", {id: "top"},
  h("header", null, h("div", null, h("img", {src: logo, width: 36, height: 36, alt: ""}),
    "AgentDemo", h("span", null, "Windows x64 · " + version))),
  h("main", null, h("article", null,
    h("div", {className: "intro"},
      h("p", null, "2026 年 12 月 18 日　/　使用与验收"),
      h("h1", null, "找回草稿，核对资料，追溯每一次调用"),
      h("p", null, "双击 AgentDemo 或 AgentDemo 网页版进入工作区。展开各节的实测画面可查看合成示例，离线也能阅读。"),
      h("div", {className: "artifact"},
        link("AgentDemo-使用指南.html", "完整使用指南"),
        link(repo + "/commit/" + revision, "源码 " + revision.slice(0, 8)),
        testRun && link(repo + "/actions/runs/" + testRun, "开发分支检查"),
        stableRun && link(repo + "/actions/runs/" + stableRun, "稳定分支检查"))),
    h("nav", {"aria-label": "验收目录"}, ...headings.map((name, i) => link("#s" + i, name))),
    sections.map((part, i) => h("section", {id: "s" + i, key: i},
      h("h2", null, h("b", {"aria-hidden": true}, String(i + 1).padStart(2, "0")), part.split("\n")[0]),
      h(Markdown, markdown, part.slice(part.indexOf("\n")).trim()), gallery(i))),
    h("footer", null, link("#top", "回到顶部 ↑"), h("strong", null, "安装文件校验"),
      h("p", null, "AgentDemo-Setup.exe · SHA-256"), h("code", null, digest),
      h("p", null, "截图使用隔离的测试账号和虚构资料。访问外部文档和 GitHub 检查需要联网。")))));
const html = "<!doctype html>" + renderToStaticMarkup(h("html", {lang: "zh-CN"}, head, body));
assert(!/([a-z]:\\|file:\/\/\/|<script\b)/i.test(html));
const file = resolve(out, "AgentDemo-" + version + "-验收报告.html");
writeFileSync(file, html, "utf8");
const browser = await chromium.launch(process.env.CHROME_PATH
  ? {executablePath: process.env.CHROME_PATH} : {channel: "chrome"});
try {
  const ctx = await browser.newContext({offline: true, locale: "zh-CN"});
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("request", request => {if (/^https?:/.test(request.url())) errors.push("Unexpected network request");});
  await page.goto(pathToFileURL(file).href);
  assert.equal(await page.locator("footer code").innerText(), digest);
  for (const item of await page.locator("summary").all()) await item.click();
  assert.equal(await page.locator("details[open] figure img").count(), evidence.flat().length);
  assert(await page.evaluate(() => [...document.images].every(image => image.complete && image.naturalWidth)));
  for (const width of [1366, 375, 320]) {
    await page.setViewportSize({width, height: 800});
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    const result = await new AxeBuilder({page}).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    assert.deepEqual(result.violations.map(v => v.id), []);
  }
  await page.getByRole("link", {name: "图谱更正"}).click();
  assert.equal(new URL(page.url()).hash, "#s2");
  await page.getByRole("link", {name: "完整使用指南"}).click();
  await page.waitForURL(pathToFileURL(resolve(out, "AgentDemo-使用指南.html")).href);
  assert.equal(await page.locator("footer code").innerText(), digest);
  assert.deepEqual(errors, []);
  console.log("PASS offline verification report at three widths,", evidence.flat().length, "screenshots");
} finally {
  await browser.close();
}
