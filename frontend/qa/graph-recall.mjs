// Exercise on-demand indexing. Never visit the atlas before the first question.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const sources = ["北岸服务依赖白塔服务", "白塔服务的负责人是林溪"];
const question = "北岸服务所依赖的服务由谁负责？";

export async function checkGraphRecall({ open, calls, file, capture }) {
  const { page, ctx, b, q, send, scan } = await open();
  const start = calls?.().length;
  try {
    const dialog = q("dialog[open]");
    await b("新建空间").click();
    await b("项目", dialog).click();
    await page.getByLabel("空间名称").fill("依赖核查");
    await page.getByLabel("自动匹配关键词").fill("白塔服务");
    await b("创建空间", dialog).click();
    await b("在这里提问").waitFor();
    await dialog.waitFor({ state: "hidden" });
    await b("资料库").click();
    await b("导入资料").click();
    const samples = ["架构说明.txt", "值班名册.txt"].map(name =>
      file(name, readFileSync(new URL("../../examples/graph-context/" + name, import.meta.url), "utf8"))
    );
    await dialog.locator("input[type=file]").first().setInputFiles(samples);
    await b("导入 2 份", dialog).click();
    await b("完成", dialog).click();
    await b(/^依赖核查\s*2$/).click();
    await b("在这里提问").click();
    await b(/选择模型，/).waitFor();
    if (!(await b("选择模型，本地摘录").count())) {
      await b(/选择模型，/).click();
      await b(/本地摘录/, q(".floating-menu")).click();
      await page.keyboard.press("Escape");
    }

    const ask = async (turn, enabled, prompt = question) => {
      await b("选择模型，本地摘录").waitFor();
      const [answer] = await Promise.all([
        page.waitForResponse(r => r.url().endsWith("/api/conversations/chat/stream")),
        send(prompt),
      ]);
      assert.equal(answer.status(), 200);
      const { workspace } = answer.request().postDataJSON();
      assert.deepEqual(workspace.model_ids, ["local"]);
      assert.equal(workspace.scope.mode, "spaces");
      assert.equal(workspace.scope.space_ids.length, 1);
      assert.equal(workspace.graph_recall !== false, enabled);
      await q(".message.assistant > .message-actions").nth(turn).waitFor();
      await b("发送消息").waitFor();
      return q(".message.assistant").nth(turn);
    };
    const first = await ask(0, true);
    const labels = first.locator(".citation-list .graph-label");
    await labels.nth(1).waitFor();
    assert.equal(await labels.count(), 2);
    await page.reload();
    await labels.nth(1).waitFor();
    await labels.last().scrollIntoViewIfNeeded();
    await capture(page, "context-linked");
    for (const [i, sentence] of sources.entries()) {
      const row = first.locator(".citation-list details").filter({
        hasText: "关联依据 " + (i + 1) + "/2",
      });
      await row.locator("summary").click();
      await b("在原文中定位", row).click();
      const mark = q(".document-reader mark");
      await mark.first().waitFor();
      assert.equal((await mark.allTextContents()).join("").replace(/。$/, ""), sentence);
      if (i === 1) await capture(page, "context-original");
      await page.keyboard.press("Escape");
      await dialog.waitFor({ state: "hidden" });
    }
    await b(/^记忆范围，/).click();
    const scope = page.getByRole("dialog", { name: "记忆范围" });
    const recall = scope.getByRole("checkbox", { name: "关联检索" });
    assert(await recall.isChecked());
    await recall.uncheck();
    await b("应用范围", scope).click();
    const plain = await ask(1, false);
    assert.equal(await plain.locator(".citation-list .graph-label").count(), 0);
    assert.match(await plain.locator(".markdown-body").innerText(), /白塔服务/);
    assert.equal(await labels.count(), 2, "Changing recall must not rewrite older evidence");
    await b(/^记忆范围，/).click();
    assert.equal(await recall.isChecked(), false);
    await recall.check();
    await b("应用范围", scope).click();
    await ask(2, true, "北岸服务依赖哪个服务？");
    const next = await ask(3, true, "那个服务的负责人是谁？");
    await next.locator(".citation-list .graph-label").nth(1).waitFor();
    assert.match(await next.locator(".graph-note").innerText(), /沿用上一问的对象/);
    assert.match(await next.locator(".markdown-body").innerText(), /林溪/);
    await next.locator(".graph-label").last().scrollIntoViewIfNeeded();
    await capture(page, "context-followup");
    if (calls) assert.equal(calls().length, start);
    await page.setViewportSize({ width: 320, height: 740 });
    await labels.first().scrollIntoViewIfNeeded();
    await scan("Local graph citations at 320px");
    await capture(page, "context-narrow");
    console.log("PASS local two-document graph recall, persisted passages, opt-out and follow-up");
  } finally {
    await ctx.close();
  }
}
