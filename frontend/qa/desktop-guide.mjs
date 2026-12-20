// Build the offline user guide from the checked-in instructions and synthetic release screenshots.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { createElement as h } from "react";
import { renderToStaticMarkup as render } from "react-dom/server";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { chromium } from "playwright-core";
import { AxeBuilder } from "@axe-core/playwright";

const root = resolve(import.meta.dirname, "../..");
const output = resolve(process.argv[2] ?? resolve(root, ".local/releases"));
const pictures = resolve(process.argv[3] ?? resolve(root, ".local/desktop-qa"));
const visitor = process.argv[4] ? resolve(process.argv[4]) : undefined;
const read = (file) => readFileSync(resolve(root, file), "utf8");
const version = read("desktop/AgentDemo/AgentDemo.csproj").match(/<Version>(\d+\.\d+\.\d+)<\/Version>/)?.[1];
assert(version && read("desktop/Setup/Setup.csproj").includes("<Version>" + version + "</Version>"));
const revision = execFileSync("git", ["rev-parse", "HEAD"], { cwd: root, encoding: "ascii" }).trim();
assert.match(revision, /^[0-9a-f]{40}$/);
const base = "https://github.com/u2piaaa/AgentDemo/blob/" + revision + "/docs/desktop/";
const installer = resolve(output, "AgentDemo-Setup.exe");
const hash = createHash("sha256").update(readFileSync(installer)).digest("hex");
assert.equal(read(installer + ".sha256").split(/\s+/)[0], hash, "Installer digest mismatch");
const style = read("frontend/qa/desktop-guide.css");
const logo = "data:image/svg+xml;base64," + readFileSync(resolve(root, "frontend/dist/mark.svg")).toString("base64");
const sections = read("docs/desktop/guide.md").replaceAll("\r\n", "\n").split(/^## /m).slice(1)
  .map((part) => ({ title: part.split("\n")[0], body: part.slice(part.indexOf("\n")).trim() }));

function figure(name, caption, directory = pictures) {
  const png = readFileSync(resolve(directory, name + ".png"));
  return h("figure", null, h("img", { alt: caption, src: "data:image/png;base64," + png.toString("base64") }),
    h("figcaption", null, caption));
}

function examples(title) {
  if (title === "让 Agent 沿关系补查原文") return h("div", { className: "demo" },
    figure("context-linked", "问题只提到北岸服务。应用先定位它的依赖，再从值班名册找到林溪。"),
    figure("context-original", "打开第二条关联依据，核对值班名册中的原句与版本。"),
    figure("context-followup", "紧接着追问时，应用会标明沿用了上一问的对象。"));
  if (title === "直接开始工作") return h("div", null,
    h("h3", null, "用一份样例资料试一试"),
    h("p", null, "把下面的句子保存为「候机记录.txt」并导入，输入「松林航空航班确认编号」查找原文。"),
    h("blockquote", null, "松林航空航班确认编号为 Pine-372，上午十点半在三号登机口集合。"),
    h("div", { className: "demo" },
      figure("empty-home", "在新对话首页导入资料，选择本地摘录。"),
      figure("empty-answer", "核对编号 Pine-372，展开摘录来源查看原文。")));
  if (title === "试画第一张图") return figure("knowledge-trial", "点击人物，再选择一个金额，沿共同的项目查看原话。返回我的图谱会清空试画内容。");
  if (title === "从词云查看家徽和族语") return h("div", { className: "demo" },
    figure("knowledge-traits-cloud", "按家族查看词云。银松家族的名称下有家徽，待核对的原句可以单独展开。"),
    figure("knowledge-traits-source", "点家族名称，分别查看家徽、驻地和族语的原文。"),
    figure("knowledge-traits-graph", "在「家徽与族语」中点一条明确关系，核查原文里提到的双方。"),
    figure("knowledge-traits-library", "「查同名条目」按主题回到原文，读到的习俗或器物未必属于这个家族。"));
  if (title === "从人物和家族查到地方史") return h("div", { className: "demo" },
    figure("knowledge-field-members", "选「人物与家族」，从方向和原文分辨族长、出身和效忠。"),
    figure("knowledge-field-kin", "从人物转到「亲属与抚养」。晴岚和栖雪的关系可直接回到笔记中的原句。"),
    figure("knowledge-field-item", "「器物持有与使用」保留家族传承与个人经历。使用过一件器物，不能证明今天仍然持有。"),
    figure("knowledge-field-region", "箭头区分「发生于」和「居民参与」。点关系可以看到这次参战的原句。"),
    figure("knowledge-field-belief", "查地方文化时保留原句中的范围。这里记载的是多数居民的信仰。"),
    figure("knowledge-field-context", "当前全是同段提及时，可用「显示同段线索」恢复阅读。选中的地区与来源会保留。"),
    figure("knowledge-field-motifs", "读英文家徽时，短提示优先保留图案。省略号标出略去文字的位置。"));
  if (title === "从家族查往来和地点") return h("div", { className: "demo" },
    figure("knowledge-house-names", "同尾的三个名字分开计数。短名的出处指向它独立出现的原句。"),
    figure("knowledge-house-links", "选择「家族往来」，按原文核对谁向谁宣战。联合和联姻分别保留。"),
    figure("knowledge-house-places", "选择「家族与地点」，分开核对封地和统治区域。"));
  if (title === "核对历史职务") return figure("knowledge-tenure", "在《古港年鉴》里对照时任和曾任族长，核对时期与出处。切回全部关系还可看到现任族长。");
  if (title === "只看一篇资料") return figure("knowledge-single-source", "按一条关系的出处限定到《航海志 · 家族》。解除限制后能继续核对同标签的其他资料。");
  if (title === "从正文查人物和关系") return h("div", { className: "demo" },
    figure("knowledge-body-cloud", "用来源标签限定到航海志，词云显示正文内的家族、地点和人物。"),
    figure("knowledge-body-evidence", "聚焦银隼家族，选择封地关系，在右侧查看可定位的原句。"));
  if (title === "用图谱找回项目决定") return h("div", { className: "demo" },
    figure("knowledge-graph", "按项目浏览负责人、日期、预算和相关文档。"),
    figure("knowledge-path", "从周遥到 18 万元，沿着青岚项目核对两条原始记录。"),
    figure("knowledge-cloud", "在主题词云中点选青岚，筛选同项目的记忆和文档。"),
    figure("knowledge-answer", "在新对话中沿人物和项目找回预算，逐条展开依据。"));
  if (title === "管理长期记忆") return figure("knowledge-list", "从长期记忆返回原始对话、查看变更、更正或忘记。");
  if (title === "邀请其他网络的访客" && visitor) return h("div", { className: "demo" },
    figure("remote-download", "下载进度示例。可在本机取消，另一窗口新开的下载会继续。完成后需手动开启访问。", visitor),
    figure("remote-transport", "连接器就绪后才有连接方式选项。图中用模拟状态演示仅 TCP。通常保持自动即可。", visitor),
    figure("remote-limit", "模拟 Cloudflare 暂时限制申请。可以等待，或手动进入备用设置。", visitor),
    figure("remote-tunnl-gg", "模拟地址申请受限后，主人手动选择 tunnl.gg。访客首次访问时请核实域名和邀请来源。", visitor),
    figure("remote-localhost-run", "切换后需重新确认。这里模拟 Windows 已安装系统 OpenSSH 的状态。", visitor),
    figure("remote-setup", "本机选择访问方式和时长。图中为自管隧道的合成地址。", visitor),
    figure("remote-workspace", "访客只处理自己导入的资料，可从关系和引文核对信息。", visitor));
  if (title === "对照阅读") return figure("knowledge-comparison", "将两份合成的航海志加入对照。每一栏保留自己的版本和原文入口。");
  if (title === "模型和数据去向") return figure("model-services", "初次使用可以直接离线检索。打开模型设置后，可分别接入对话、向量化、重排、搜索和 MCP 工具。");
  if (title === "找回原账号与设置启动密码") {
    return figure("account-settings", "点击左下角的本地工作区，在设置顶部关联已有账号或设置启动密码。图中网页端口为测试示例，请以本机为准。");
  }
}

function guide() {
  const markdown = {
    remarkPlugins: [remarkGfm],
    components: { a: ({ href, children }) =>
      h("a", { href: new URL(href, base).href, target: "_blank", rel: "noreferrer noopener" }, children) },
  };
  const navigation = h("nav", { "aria-label": "使用指南目录" },
    ...sections.map(({ title }, i) => h("a", { href: "#s" + i }, title)));
  const content = sections.map(({ title, body }, i) => h("section", { id: "s" + i },
    h("h2", null, h("b", { "aria-hidden": true }, String(i + 1).padStart(2, "0")), title),
    h(Markdown, markdown, body), examples(title)));
  const intro = h("div", { className: "intro" }, h("p", null, "个人记忆工作区"),
    h("h1", null, "从桌面打开，在浏览器接着用"),
    h("p", null, "首次打开会自动建立本地工作区，无需注册。重启电脑后双击任一快捷方式，就能继续使用自己的对话和资料。"));
  const footer = h("footer", null, h("a", { href: "#top" }, "回到顶部 ↑"),
    h("strong", null, "安装文件校验"), h("p", null, "AgentDemo-Setup.exe · SHA-256"), h("code", null, hash),
    h("p", null, "本指南可离线阅读。示例使用测试账号和虚构资料，打开外部参考链接需要联网。"));
  const head = h("head", null, h("meta", { charSet: "UTF-8" }),
    h("meta", { name: "viewport", content: "width=device-width, initial-scale=1" }),
    h("meta", { name: "referrer", content: "no-referrer" }),
    h("meta", { httpEquiv: "Content-Security-Policy",
      content: "default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'" }),
    h("title", null, "AgentDemo · Windows 使用指南"), h("link", { rel: "icon", href: logo }), h("style", null, style));
  const header = h("header", null, h("div", null, h("img", { src: logo, width: 36, height: 36, alt: "" }),
    "AgentDemo", h("span", null, "Windows x64 · " + version)));
  const body = h("body", { id: "top" }, header, h("main", null,
    h("article", null, intro, navigation, ...content, footer)));
  return "<!doctype html>" + render(h("html", { lang: "zh-CN" }, head, body));
}

const file = resolve(output, "AgentDemo-使用指南.html");
const html = guide();
assert(!/([a-z]:\\|file:\/\/\/|<script\b)/i.test(html), "Unintended local path or script");
writeFileSync(file, html, "utf8");
const browser = await chromium.launch(process.env.CHROME_PATH
  ? { executablePath: process.env.CHROME_PATH } : { channel: "chrome" });
try {
  const context = await browser.newContext({ locale: "zh-CN", offline: true });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", () => errors.push("page error"));
  page.on("request", (r) => { if (/^https?:/.test(r.url())) errors.push("unexpected network request"); });
  await page.goto(pathToFileURL(file).href);
  assert.equal(await page.locator("figure img").count(), visitor ? 39 : 32);
  const linked = page.locator("section").filter({ has: page.getByRole("heading", { name: "让 Agent 沿关系补查原文", exact: true }) });
  assert.equal(await linked.locator("figure img").count(), 3);
  assert.match(await linked.locator("figcaption").last().innerText(), /上一问的对象/);
  const localHistory = page.locator("section").filter({ has: page.getByRole("heading", { name: "从人物和家族查到地方史", exact: true }) });
  assert.equal(await localHistory.locator("figure img").count(), 7);
  assert.match(await localHistory.locator("figcaption").nth(2).innerText(), /器物持有与使用/);
  assert.match(await localHistory.locator("figcaption").nth(3).innerText(), /发生于.*居民参与/);
  assert.match(await localHistory.locator("figcaption").nth(5).innerText(), /显示同段线索/);
  assert.match(await localHistory.locator("figcaption").nth(6).innerText(), /英文家徽/);
  const clues = page.locator("section").filter({ has: page.getByRole("heading", { name: "从词云查看家徽和族语", exact: true }) });
  assert.equal(await clues.locator("figure img").count(), 4);
  assert.match(await clues.locator("figcaption").nth(1).innerText(), /家徽、驻地和族语/);
  const families = page.locator("section").filter({ has: page.getByRole("heading", { name: "从家族查往来和地点", exact: true }) });
  assert.equal(await families.locator("figure img").count(), 3);
  assert.match(await families.locator("figcaption").nth(1).innerText(), /谁向谁宣战/);
  assert.match(await families.locator("figcaption").last().innerText(), /封地和统治区域/);
  const offices = page.locator("section").filter({ has: page.getByRole("heading", { name: "核对历史职务", exact: true }) });
  assert.equal(await offices.locator("figure img").count(), 1);
  assert.match(await offices.locator("figcaption").innerText(), /时任和曾任族长/);
  assert(await page.evaluate(() => Array.from(document.images).every((i) => i.complete && i.naturalWidth > 0)));
  assert.equal(await page.locator("footer code").innerText(), hash);
  for (const width of [1160, 375, 320]) {
    await page.setViewportSize({ width, height: 780 });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "Layout at " + width);
    const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    assert.deepEqual(violations.map((item) => item.id), []);
  }
  await page.getByRole("link", { name: "直接开始工作" }).click();
  assert.equal(new URL(page.url()).hash, "#s1");
  await page.getByRole("link", { name: "邀请其他网络的访客", exact:true }).click();
  assert.equal(await page.locator("section:target h2").count(), 1);
  assert.deepEqual(errors, []);
  console.log("Verified offline illustrated guide for AgentDemo", version, "at desktop and mobile widths");
} finally {
  await browser.close();
}
