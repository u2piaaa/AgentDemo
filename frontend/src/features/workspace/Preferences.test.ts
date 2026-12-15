import { describe, expect, it } from "vitest";
import { preferenceSentence } from "./Preferences";

describe("manual trait suggestions", () => {
  it("copies just a short preference, without adding the surrounding facts", () => {
    expect(preferenceSentence("项目编号 203。请用短句回答。试点地区 A")).toBe("请用短句回答");
    expect(preferenceSentence("I prefer short answers")).toBe("I prefer short answers");
  });
  it("requires manual text for ordinary messages and likely credentials", () => {
    for (const sentence of [
      "验收截止明天",
      "请用这个密码登录",
      "Please use my API key",
      "请使用 https://example.com",
      "我希望" + "字".repeat(250),
    ]) {
      expect(preferenceSentence(sentence)).toBe("");
    }
  });
});
