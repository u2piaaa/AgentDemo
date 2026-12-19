// Generate a local, offline companion to the versioned record from synthetic QA runs only.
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

const [out, visitor, testRun, stableRun] = process.argv.slice(2);
const paced = process.env.AGENTDEMO_QA_PACED_DIR;
assert(out && visitor, "Supply the release and synthetic visitor QA screenshot directories");
assert((!testRun && !stableRun) ||
  (testRun !== stableRun && [testRun, stableRun].every(id => /^\d+$/.test(id ?? ""))));
const root = resolve(import.meta.dirname, "../..");
const read = file => readFileSync(resolve(root, file), "utf8").replaceAll("\r\n", "\n");
const revision = execFileSync("git", ["rev-parse", "HEAD"], {cwd: root, encoding: "ascii"}).trim();
assert.match(revision, /^[a-f0-9]{40}$/);
const repo = "https://github.com/u2piaaa/AgentDemo";
const version = JSON.parse(read("frontend/package.json")).version;
assert.match(version, /^\d+\.\d+\.\d+$/);
const record = read("docs/desktop/remote-verification.md");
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
const headings = ["开启与关闭", "访客页面", "核对原文", "数据去向", "仓库调整", "改进过程", "测试结果", "公网实测", "升级回退"];
const sections = record.split(/^## /m).slice(1);
assert.equal(sections.length, headings.length);
const evidence = [
  [
    ["remote-download", "模拟连接器下载进度。可随时取消本次下载，完成后仍需手动开启远程访问"],
    ["remote-transport", "临时地址的连接方式。这里模拟已校验的连接器，展示选择仅 TCP 后需要重新确认"],
    ["remote-limit", "模拟地址申请遇到 429，备用入口仅在点击后打开设置"],
    ["remote-tunnl-gg", "模拟 Cloudflare 申请受限后选中 tunnl.gg。重新确认中继方和访问范围后才可开启"],
    ["remote-localhost-run", "模拟系统 OpenSSH 可用。备用入口默认未授权，主人核对后手动开启"],
    ["remote-setup", "本机设置中的自管 HTTPS 地址、独立端口、访问时长和模型选项"],
    ["remote-open", "只把访客端口交给隧道，地址与安全码分开发送"],
  ],
  [
    ["remote-loading-light", "人为延迟脚本加载。浅色页面显示等待提示，还不能输入安全码"],
    ["remote-loading-dark", "深色等待页同样不接收安全码。脚本就绪后再继续"],
    ["remote-gate", "访客第一次进入时使用一次性安全码，无需本机账号"],
    ["remote-gate-mobile", "在 320 像素窄屏阅读访问范围并输入安全码"],
    ["remote-recovery-mobile", "刻意延迟刷新请求。核对访客身份期间可取消恢复，页面不显示旧资料"],
    ...(paced ? [["remote-transfer-mobile", "本机 HTTPS 限速到每秒 1,800 字节。在深色窄屏上查看恢复进度"]] : []),
    ...(existsSync(resolve(visitor, "remote-upload-mobile.png"))
      ? [["remote-upload-mobile", "在浏览器里延迟资料回执。窄屏显示提交状态，等待期间仍可退出"]] : []),
    ["remote-dark", "另一位访客在独立的深色页面中使用自己的资料"],
  ],
  [
    ["remote-workspace", "从访客自己的资料核对工单 TK-7810 和原文"],
    ["remote-review", "另一标签页更换资料后，旧页保留问题并显示最新资料，等访客核对后再提问"],
    ["remote-source-mobile", "手机布局中的资料编辑区与知识图谱入口"],
    ["remote-graph-mobile", "核对负责人和预算，点引用提问回到输入框"],
    ["remote-chat-mobile", "窄屏中展开本地摘录引文"],
  ],
  [["remote-model-mobile", "访客问题里没有编号，回答可对照资料中的会议室预订编号核实"]],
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
      const png = readFileSync(resolve(name === "remote-transfer-mobile" ? paced : visitor, name + ".png"));
      assert.equal(png.subarray(0, 8).toString("hex"), "89504e470d0a1a0a");
      return h("figure", {key: name, className: name.endsWith("-mobile") || name.startsWith("remote-loading-") ? "phone" : undefined}, h("figcaption", null, alt),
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
.phone img{max-width:380px;margin-inline:auto}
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
      h("p", null, "2026 年 12 月 19 日　/　使用与验收"),
      h("h1", null, "邀请别人使用临时访客空间"),
      h("p", null, "打开本机工作区的远程访问设置，按需要选择隧道和时长。展开实测画面可离线查看操作。示例画面来自模拟连接器和本机 HTTPS 转发，使用虚构资料和示例域名。公网实测另列，不展示临时地址和安全码。"),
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
  await page.getByRole("link", {name: "公网实测", exact:true}).click();
  assert.equal(new URL(page.url()).hash, "#s7");
  assert.match(await page.locator("#s7 h2").innerText(), /真实公网验证/);
  await page.getByRole("link", {name: "核对原文", exact:true}).click();
  assert.equal(new URL(page.url()).hash, "#s2");
  await page.getByRole("link", {name: "完整使用指南"}).click();
  await page.waitForURL(pathToFileURL(resolve(out, "AgentDemo-使用指南.html")).href);
  assert.equal(await page.locator("footer code").innerText(), digest);
  assert.deepEqual(errors, []);
  console.log("PASS offline verification report at three widths,", evidence.flat().length, "screenshots");
} finally {
  await browser.close();
}
