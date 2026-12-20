// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { BodyAtlas, type BodyEdge, type BodyEvidence, type BodyNode, type BodyProjection } from "./BodyAtlas";

afterEach(cleanup);
const excerpt: BodyEvidence = {
  item_id: "folio", title: "星绢档案", version: 4,
  excerpt: "  逐灯者保管着雾弦。\n霜织台在远处。", start: 17, end: 36,
  tags: ["卷首", "织影录"],
};
const data: BodyProjection = {
  nodes: [
    { id: "keeper", label: "逐灯者", kind: "person", mentions: 12, documents: 3, score: 5, evidence: [excerpt] },
    { id: "string", label: "雾弦", kind: "object", mentions: 9, documents: 2, score: 3, evidence: [excerpt] },
    { id: "hall", label: "霜织台", kind: "place", mentions: 6, documents: 1, score: 2, evidence: [excerpt] },
  ],
  edges: [
    { left: "keeper", right: "string", predicate: "保管", inferred: false, documents: 2, evidence: [excerpt] },
    { left: "hall", right: "keeper", predicate: "保管", inferred: true, documents: 1, evidence: [excerpt] },
  ],
};
const params = () => ({
  data, view: "graph" as const, focus: "", onFocus: vi.fn(), onOpen: vi.fn(),
});
const by = (name: string | RegExp) => screen.getByRole("button", { name });
const panel = () => within(screen.getByRole("region", { name: "正文依据" }));
const graph = () => within(screen.getByRole("region", { name: "正文实体关系图" }));

it("opens the citation for a corresponding name without merging or changing focus", () => {
  const props = params();
  const name = { ...data.nodes[0], id: "foreign", label: "Lantern Keeper" };
  const proof = { ...excerpt, excerpt: "逐灯者（Lantern Keeper）" };
  const bridge = { ...data.edges[0], predicate: "文中对译", left: "keeper", right: name.id, evidence: [proof] };
  const source = { nodes: [...data.nodes, name], edges: [...data.edges, bridge] };
  render(<BodyAtlas {...props} data={source} focus="keeper" />);
  fireEvent.click(by("核对译名 · Lantern Keeper"));
  expect(screen.getByRole("blockquote").textContent).toBe(proof.excerpt);
  expect(props.onFocus).not.toHaveBeenCalled();
  fireEvent.click(by("聚焦 Lantern Keeper"));
  expect(props.onFocus).toHaveBeenCalledExactlyOnceWith("foreign");
});

it("keeps statement direction, verbatim evidence, offsets, tags and source revision", () => {
  const props = params();
  render(<BodyAtlas {...props} focus="string" />);
  fireEvent.click(by("查看关系依据 逐灯者 保管 雾弦"));
  expect(panel().getByText("明确陈述")).toBeTruthy();
  expect(panel().getByText("卷首")).toBeTruthy();
  expect(panel().getByText("织影录")).toBeTruthy();
  expect(screen.getByRole("blockquote").textContent).toBe(excerpt.excerpt);
  fireEvent.click(by("打开原文 星绢档案 第4版"));
  expect(props.onOpen).toHaveBeenCalledExactlyOnceWith(excerpt);
  fireEvent.click(by("聚焦 逐灯者"));
  expect(props.onFocus).toHaveBeenCalledExactlyOnceWith("keeper");
});

it("keeps past-tense relations distinct from current roles and follows the selected source from an overview", () => {
  const onLimit = vi.fn();
  const house = { ...data.nodes[1], id: "house", kind: "house" as const, label: "辉弦家族" };
  const land = { ...data.nodes[2], id: "land", kind: "region" as const, label: "织月原" };
  const source = { ...excerpt, item_id: "33333333-3333-3333-3333-333333333333", excerpt: "辉弦家族曾统治织月原。" };
  const history = { ...data.edges[0], left: house.id, right: land.id, predicate: "曾统治", evidence: [source] };
  const head = { ...history, left: "keeper", right: house.id, predicate: "曾任族长",
    evidence: [{ ...source, excerpt: "逐灯者曾任辉弦家族族长。" }] };
  const projection = { nodes: [data.nodes[0], house, land], edges: [history, head] };
  render(<BodyAtlas {...params()} data={projection} onLimit={onLimit} />);
  expect(by("查看关系依据 逐灯者 曾任族长 辉弦家族")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("关系类型"), { target: { value: "曾统治" } });
  fireEvent.click(by("查看关系依据 辉弦家族 曾统治 织月原"));
  expect(panel().getByRole("heading", { name: "曾统治" })).toBeTruthy();
  expect(panel().getByRole("blockquote").textContent).toBe(source.excerpt);
  const limit = by("只看此文");
  expect(limit.getAttribute("aria-describedby")).toBe(by("打开原文 星绢档案 第4版").id);
  fireEvent.click(limit);
  expect(onLimit).toHaveBeenCalledExactlyOnceWith(source, house.id);
});

it("never labels or draws a co-mention as a directed fact", () => {
  const { container } = render(<BodyAtlas {...params()} />);
  const inferred = container.querySelector('svg [data-inferred="true"]');
  expect(inferred).toBeTruthy();
  expect(inferred!.hasAttribute("marker-end")).toBe(false);
  expect(container.querySelector('svg [data-inferred="false"][marker-end]')).toBeTruthy();
  fireEvent.click(by("查看关系依据 霜织台 同段出现 逐灯者"));
  expect(panel().getByText(/不能据此确定/)).toBeTruthy();
  expect(panel().queryByText("保管")).toBeNull();
  fireEvent.click(screen.getByRole("checkbox", { name: "只看明确关系" }));
  expect(container.querySelector('svg [data-inferred="true"]')).toBeNull();
  expect(panel().queryByText(/不能据此确定/)).toBeNull();
  expect(by("查看关系依据 逐灯者 保管 雾弦")).toBeTruthy();
});

it("groups only distinct explicit historical offices and still lets readers choose each exact relation", () => {
  const family = { ...data.nodes[1], id: "family", label: "辉弦家族", kind: "house" as const };
  const guild = { ...data.nodes[2], id: "guild", label: "晨絮社", kind: "group" as const };
  const nodes = [data.nodes[0], family, guild];
  const office = (right: string, predicate: string) => ({ ...data.edges[0], right, predicate });
  const before = office(family.id, "曾任族长");
  const during = office(family.id, "时任族长");
  const current = { ...before, left: family.id, right: "keeper", predicate: "现任族长" };
  const unknown = office(guild.id, "曾任候选人");
  const near = { ...office(guild.id, "当时任职于"), inferred: true };
  const edges = [before, { ...before, left: "other" }, current, unknown, near];
  const partial = { nodes: [...nodes, { ...nodes[0], id: "other", label: "点烛者" }], edges };
  const { rerender } = render(<BodyAtlas {...params()} data={partial} />);
  const group = () => screen.queryByRole("option", { name: "历史与期间任职" });
  expect(group()).toBeNull();
  const all = { nodes, edges: [before, during, office(guild.id, "曾任职于"), office(guild.id, "当时任职于"),
    current, unknown, near] };
  rerender(<BodyAtlas {...params()} data={all} focus="keeper" />);
  const select = screen.getByRole("combobox", { name: "关系类型" }) as HTMLSelectElement;
  const choose = (value: string) => fireEvent.change(select, { target: { value } });
  select.focus();
  choose((group() as HTMLOptionElement).value);
  expect(document.activeElement).toBe(select);
  expect(panel().getAllByRole("button", { name: /查看关系依据/ }).map(b => b.getAttribute("aria-label"))).toEqual([
    "查看关系依据 逐灯者 曾任族长 辉弦家族", "查看关系依据 逐灯者 时任族长 辉弦家族",
    "查看关系依据 逐灯者 曾任职于 晨絮社", "查看关系依据 逐灯者 当时任职于 晨絮社",
  ]);
  for (const name of ["时任族长", "当时任职于", "曾任族长", "曾任职于"]) {
    choose(name);
    const exact = panel().getByRole("button", { name: /查看关系依据/ });
    expect(exact.getAttribute("aria-label")).toContain(name);
    fireEvent.click(exact);
    expect(panel().getByRole("heading", { name })).toBeTruthy();
    expect(panel().getByText(name.startsWith("曾")
      ? "原文说明曾任此职，不能据此判断目前是否在任。"
      : "仅说明原文所述时期的职务，任期起止及此后情况需另查。")).toBeTruthy();
  }
  for (const name of ["现任族长", "曾任候选人", "同段出现"]) {
    choose(name);
    fireEvent.click(panel().getByRole("button", { name: /查看关系依据/ }));
    expect(panel().getByRole("heading", { name })).toBeTruthy();
    expect(panel().queryByText(/目前是否在任|任期起止/)).toBeNull();
  }
  choose("");
  expect(panel().getAllByRole("button", { name: /查看关系依据/ })).toHaveLength(all.edges.length);
});

const ledger = (id: string, label: string, kind: BodyNode["kind"]): BodyNode =>
  ({ id, label, kind, documents: 1, mentions: 2, score: 1, evidence: [] });
const reed = ledger("reed", "织苇家族", "house");
const silk = ledger("silk", "绒蹄家族", "house");
const reef = ledger("reef", "鸣贝堡", "place");
const basin = ledger("basin", "鼓禾原", "region");
const rider = ledger("rider", "飞穗·织苇", "person");
const ledgerNodes = [reed, silk, reef, basin, rider];
function entry(from: BodyNode, predicate: string, to: BodyNode, inferred = false): BodyEdge {
  const text = from.label + predicate + to.label + "。";
  return {
    left: from.id, predicate, right: to.id, inferred, documents: 1,
    evidence: [{ item_id: "book", title: "铜羽册", version: 2, excerpt: text, start: 0, end: text.length, tags: [] }],
  };
}
function selectRelation(value: string) {
  const select = screen.getByLabelText("关系类型") as HTMLSelectElement;
  expect(Array.from(select.options, option => option.value)).toContain(value);
  fireEvent.change(select, { target: { value } });
  expect(select.value).toBe(value);
}
const labels = () => panel().getAllByRole("button", { name: /查看关系依据/ }).map(b => b.getAttribute("aria-label"));

const crest = ledger("crest", "红帆下的双翎鹭", "object");
const motto = ledger("motto", "We weave the dawn", "culture");
function fact(predicate: "家徽" | "驻地" | "族语", value: string, title: string, alternatives = false) {
  const excerpt = reed.label + "的" + predicate + "是" + value + "。";
  return { predicate, value, alternatives, evidence: {
    item_id: "22222222-2222-2222-2222-222222222222", title, version: 3,
    excerpt, start: 13, end: 13 + Array.from(excerpt).length, tags: ["图志"],
  } };
}
const emblem = fact("家徽", crest.label, "织苇图志");
const seat = fact("驻地", reef.label, "港务笔录");
const saying = fact("族语", motto.label, "织苇述闻");
const familyData = (...facts: typeof emblem[]) => ({
  nodes: [{ ...reed, house_facts: facts }, crest, reef, motto],
  edges: [entry(reed, "家徽", crest), entry(reed, "驻地", reef), entry(reed, "族语", motto)],
});

it("adds one described hint per house even without graph edges, leaving the name and keyboard navigation intact", () => {
  const props = { ...params(), view: "cloud" as const };
  const projection = { ...familyData(saying, seat, emblem), edges: [] };
  const { rerender } = render(<BodyAtlas {...props} data={projection} />);
  const node = by("家族 织苇家族，2 次提及，1 份资料");
  const hint = node.querySelector("small")!;
  expect(hint.dataset.predicate).toBe("家徽");
  expect(hint.textContent).toContain(crest.label);
  expect(node.getAttribute("aria-describedby")).toBe(hint.id);
  expect(node.querySelector("button")).toBeNull();
  node.focus();
  fireEvent.keyDown(node, { key: "ArrowRight" });
  expect(document.activeElement).toBe(by(/器物 红帆下的双翎鹭/));
  fireEvent.click(hint);
  expect(props.onFocus).toHaveBeenCalledExactlyOnceWith(reed.id);
  rerender(<BodyAtlas {...props} data={familyData(saying, seat)} />);
  expect(node.querySelector("small")?.dataset.predicate).toBe("驻地");
  rerender(<BodyAtlas {...props} data={familyData(saying)} />);
  expect(node.querySelector("small")?.dataset.predicate).toBe("族语");
});

it("skips disputed cloud clues and opens only the cited reading, not an arbitrary occurrence", () => {
  const props = { ...params(), view: "cloud" as const, focus: reed.id };
  const other = fact("家徽", "双翎鹭飞过白帆", "帆纹记", true);
  const data = familyData({ ...emblem, alternatives: true }, other, fact("家徽", "白羽", "第三份", true), seat);
  const { rerender } = render(<BodyAtlas {...props} data={data} />);
  const node = by(/家族 织苇家族，/);
  expect(node.querySelector("small")?.dataset.predicate).toBe("驻地");
  const details = within(panel().getByRole("region", { name: "家族线索" }));
  expect(details.getByText(/当前范围内有多种记述.*最多展示两种/)).toBeTruthy();
  expect(details.getByText(crest.label)).toBeTruthy();
  expect(details.getByText(other.value)).toBeTruthy();
  expect(details.queryByText("白羽")).toBeNull();
  fireEvent.click(details.getByRole("button", { name: "查看家徽原文 帆纹记 第3版" }));
  expect(props.onOpen).toHaveBeenCalledExactlyOnceWith(other.evidence);
  rerender(<BodyAtlas {...props} data={familyData({ ...emblem, alternatives: true })} />);
  expect(node.querySelector("small")).toBeNull();
  expect(node.hasAttribute("aria-describedby")).toBe(false);
  expect(panel().getByText(/多种记述/)).toBeTruthy();
  const stale = { ...emblem, value: "未经记载的纹样" };
  rerender(<BodyAtlas {...props} data={familyData(stale)} />);
  expect(panel().queryByRole("region", { name: "家族线索" })).toBeNull();
  expect(node.querySelector("small")).toBeNull();
});

it("opens same-title article passages by theme without asserting a fact, including on isolated houses", () => {
  const props = { ...params(), focus: reed.id, onAsk: vi.fn(), onLimit: vi.fn() };
  const lead = (message: string, title: string, i: number) => ({
    ...emblem.evidence, item_id: "11111111-1111-1111-1111-11111111111" + i,
    title, excerpt: message, start: 46, end: 46 + Array.from(message).length, tags: ["志书", "校注" + i],
  });
  const prior = lead("  旧时有人用星纹作家徽。🌙\n图案归属有争议。", "织苇家族 · 日录", 1);
  const rumor = lead("据说附近商队的家徽上有蓝花。", "织苇家族 · 月刊", 2);
  const tools = lead("The wheels were carried through the pass.", "织苇家族 · 绘图记", 3);
  const house: BodyNode = { ...reed, article_passages: [
    { topic: "器物", evidence: tools }, { topic: "家徽", evidence: prior }, { topic: "家徽", evidence: rumor },
  ] };
  const { rerender } = render(<BodyAtlas {...props} data={{ nodes: [house], edges: [] }} />);
  expect(panel().queryByRole("region", { name: "家族线索" })).toBeNull();
  const toggle = by("查同名条目");
  expect(toggle.getAttribute("aria-expanded")).toBe("false");
  expect(toggle.textContent).toMatch(/家徽.*器物/);
  expect(panel().queryByRole("blockquote")).toBeNull();
  fireEvent.click(toggle);
  expect(toggle.getAttribute("aria-expanded")).toBe("true");
  expect(panel().getByText(/传闻.*其他对象.*过往设定.*未据此连线/)).toBeTruthy();
  const topics = screen.getByLabelText("同名条目主题") as HTMLSelectElement;
  expect(Array.from(topics.options, option => option.value)).toEqual(["家徽", "器物"]);
  expect(panel().getAllByRole("blockquote").map(e => e.textContent)).toEqual([prior.excerpt, rumor.excerpt]);
  expect(panel().getByText("校注2")).toBeTruthy();
  fireEvent.click(by("查看同名条目原文 织苇家族 · 月刊 第3版"));
  expect(props.onOpen).toHaveBeenCalledExactlyOnceWith(rumor);
  topics.focus();
  fireEvent.change(topics, { target: { value: "器物" } });
  expect(document.activeElement).toBe(topics);
  expect(panel().getByRole("blockquote").textContent).toBe(tools.excerpt);
  expect(panel().queryByText("校注2")).toBeNull();
  expect(screen.queryByRole("button", { name: /只看此文|提问|查看关系依据/ })).toBeNull();
  fireEvent.click(toggle);
  expect(panel().queryByRole("blockquote")).toBeNull();
  fireEvent.click(toggle);
  const alt: BodyNode = { ...house, article_passages: [{ topic: "器物", evidence: tools }] };
  rerender(<BodyAtlas {...props} data={{ nodes: [alt], edges: [] }} />);
  expect(by("查同名条目").getAttribute("aria-expanded")).toBe("false");
  expect(panel().queryByText("校注1")).toBeNull();
  rerender(<BodyAtlas {...props} data={{ nodes: [{ ...alt, kind: "person" }], edges: [] }} />);
  expect(screen.queryByRole("button", { name: "查同名条目" })).toBeNull();
  rerender(<BodyAtlas {...props} data={{ nodes: [{ ...alt, article_passages: [
    { topic: "家徽", evidence: { ...prior, excerpt: "" } },
  ] }], edges: [] }} />);
  expect(screen.queryByRole("button", { name: "查同名条目" })).toBeNull();
});

it("opens region and object readings in both views without treating a passage as a relationship", () => {
  const props = { ...params(), onAsk: vi.fn(), onLimit: vi.fn() };
  const lead = (title: string, excerpt: string) => ({
    ...seat.evidence, title, excerpt, start: 27, end: 27 + Array.from(excerpt).length,
  });
  const migration = lead("栖潮原 · 异本", "相传曾有三支商队穿过栖潮原。🌱");
  const custom = lead("栖潮原 · 志略", "沿岸居民在云节放灯。");
  const bearer = lead("翠羽弓 · 图说", "传说中曾有人将它交给塘风。");
  const region: BodyNode = { ...ledger("region:栖潮原", "栖潮原", "region"), article_passages: [
    { topic: "家徽", evidence: emblem.evidence }, { topic: "文化", evidence: custom },
    { topic: "史事", evidence: migration },
  ] };
  const bow: BodyNode = { ...ledger("object:翠羽弓", "翠羽弓", "object"), article_passages: [
    { topic: "族语", evidence: saying.evidence }, { topic: "人物", evidence: bearer },
  ] };
  const { rerender } = render(<BodyAtlas {...props} data={{ nodes: [region], edges: [] }} focus={region.id} />);
  expect(by("查同名条目").textContent).toBe("查同名条目史事 · 文化");
  fireEvent.click(by("查同名条目"));
  expect(panel().getByRole("blockquote").textContent).toBe(migration.excerpt);
  fireEvent.change(panel().getByLabelText("同名条目主题"), { target: { value: "文化" } });
  fireEvent.click(by("查看同名条目原文 栖潮原 · 志略 第3版"));
  expect(props.onOpen).toHaveBeenCalledExactlyOnceWith(custom);
  rerender(<BodyAtlas {...props} view="cloud" data={{ nodes: [bow], edges: [] }} focus={bow.id} />);
  expect(by("查同名条目").getAttribute("aria-expanded")).toBe("false");
  expect(panel().queryByRole("blockquote")).toBeNull();
  fireEvent.click(by("查同名条目"));
  expect(panel().getByRole("blockquote").textContent).toBe(bearer.excerpt);
  expect(panel().getByText(/未据此连线/)).toBeTruthy();
  expect(panel().queryByText(/族语|家徽|栖潮原/)).toBeNull();
  expect(panel().queryByRole("button", { name: /只看此文|提问|查看关系依据/ })).toBeNull();
  expect(props.onAsk).not.toHaveBeenCalled();
  expect(props.onLimit).not.toHaveBeenCalled();
});

it("keeps article leads separate from direct evidence and unmounts them when reading an edge", () => {
  const props = { ...params(), focus: reed.id };
  const family: BodyNode = { ...reed, house_facts: [seat], article_passages: [
    { topic: "族语", evidence: saying.evidence },
  ] };
  const graph = { nodes: [family, reef], edges: [entry(reed, "驻地", reef)] };
  render(<BodyAtlas {...props} data={graph} />);
  fireEvent.click(by("查同名条目"));
  expect(by("查看驻地原文 港务笔录 第3版")).toBeTruthy();
  expect(by("查看同名条目原文 织苇述闻 第3版")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /查看族语原文/ })).toBeNull();
  fireEvent.click(by("查看关系依据 织苇家族 驻地 鸣贝堡"));
  expect(screen.queryByRole("button", { name: "查同名条目" })).toBeNull();
  expect(panel().getByRole("blockquote").textContent).toBe(graph.edges[0].evidence[0].excerpt);
  fireEvent.click(by("返回关系列表"));
  expect(by("查同名条目").getAttribute("aria-expanded")).toBe("false");
});

it("groups only explicit house emblems and words, keeping relation evidence separate from house clues", () => {
  const props = { ...params(), focus: reed.id };
  const projection = familyData(emblem, saying);
  const invalid = [entry(reed, "族语", motto, true), entry(reed, "族语", reef), entry(crest, "族语", reed)];
  const { rerender } = render(<BodyAtlas {...props}
    data={{ ...projection, edges: [projection.edges[0], ...invalid] }} />);
  expect(screen.queryByRole("option", { name: "家徽与族语" })).toBeNull();
  rerender(<BodyAtlas {...props} data={{ ...projection, edges: [...projection.edges, ...invalid] }} />);
  selectRelation("家徽与族语");
  expect(labels()).toEqual(["查看关系依据 织苇家族 家徽 红帆下的双翎鹭", "查看关系依据 织苇家族 族语 We weave the dawn"]);
  fireEvent.click(by("查看关系依据 织苇家族 族语 We weave the dawn"));
  expect(panel().queryByRole("region", { name: "家族线索" })).toBeNull();
  expect(panel().getByRole("blockquote").textContent).toBe(projection.edges[2].evidence[0].excerpt);
  fireEvent.click(by("返回关系列表"));
  expect(by("查看族语原文 织苇述闻 第3版")).toBeTruthy();
  selectRelation("家徽");
  expect(labels()).toHaveLength(1);
});

it("groups explicit family ties and places by both endpoint kinds while keeping every original predicate", () => {
  const ties = ["分支", "联姻", "结盟", "效忠", "封臣", "联合", "敌对", "宣战"];
  const locations = ["封地", "封地所在", "驻地", "昔日驻地", "来自", "地域关联", "统治", "曾统治"];
  const edges = [
    ...ties.map(p => entry(silk, p, reed)),
    ...locations.map((p, i) => entry(reed, p, i < 5 ? reef : basin)),
    entry(rider, "效忠", reed), entry(rider, "来自", basin), entry(reed, "联合", rider),
    entry(silk, "曾统治", reed), entry(reef, "封地", basin), entry(reed, "驻地", rider),
    entry(reed, "协商", silk), entry(reed, "联姻", silk, true), entry(reef, "封地", reed, true),
  ];
  render(<BodyAtlas {...params()} data={{ nodes: ledgerNodes, edges }} />);
  const select = screen.getByLabelText("关系类型") as HTMLSelectElement;
  const options = Array.from(select.options, o => o.value);
  expect(options).toEqual(expect.arrayContaining(["家族往来", "家族与地点", ...ties, ...locations, "协商", "同段出现"]));
  select.focus();
  selectRelation("家族往来");
  expect(document.activeElement).toBe(select);
  expect(labels()).toEqual(ties.map(p => "查看关系依据 绒蹄家族 " + p + " 织苇家族"));
  expect(screen.getByText("仅列家族之间的明确关系。").id).toBe(select.getAttribute("aria-describedby"));
  fireEvent.click(by("查看关系依据 绒蹄家族 效忠 织苇家族"));
  selectRelation("家族与地点");
  expect(panel().queryByRole("blockquote")).toBeNull();
  expect(labels()).toEqual(locations.map((p, i) => "查看关系依据 织苇家族 " + p + (i < 5 ? " 鸣贝堡" : " 鼓禾原")));
  expect(screen.getByText("地点关联不代表领有，请核对原词。").id).toBe(select.getAttribute("aria-describedby"));
  expect(graph().queryByRole("button", { name: /绒蹄家族|飞穗/ })).toBeNull();
  selectRelation("效忠");
  expect(labels()).toEqual(["查看关系依据 绒蹄家族 效忠 织苇家族", "查看关系依据 飞穗·织苇 效忠 织苇家族"]);
  expect(select.hasAttribute("aria-describedby")).toBe(false);
  selectRelation("同段出现");
  expect(labels()).toHaveLength(2);
});

it("keeps each person's incoming and outgoing roles separate from ownership and co-mentions", () => {
  const props = { ...params(), focus: rider.id, onFollow: vi.fn() };
  const staff = ledger("staff", "岚灯杖", "object");
  const lead = entry(reed, "现任族长", rider);
  const oath = entry(rider, "效忠", silk);
  const used = entry(rider, "使用过", staff);
  const gave = entry(rider, "交付", staff);
  const projection = { nodes: [...ledgerNodes, staff], edges: [
    lead, oath, used, gave, entry(rider, "出身于", reef), entry(rider, "曾持有", staff, true),
    entry(staff, "文中对译", reef),
  ] };
  const { rerender } = render(<BodyAtlas {...props} data={projection} />);
  const relation = screen.getByLabelText("关系类型") as HTMLSelectElement;
  selectRelation("人物与家族");
  expect(labels()).toEqual(["查看关系依据 织苇家族 现任族长 飞穗·织苇", "查看关系依据 飞穗·织苇 效忠 绒蹄家族"]);
  expect(screen.getByText("效忠或任职不代表血缘关系。").id).toBe(relation.getAttribute("aria-describedby"));
  fireEvent.click(by("查看关系依据 织苇家族 现任族长 飞穗·织苇"));
  expect(panel().getByRole("blockquote").textContent).toBe(lead.evidence[0].excerpt);
  selectRelation("器物持有与使用");
  expect(panel().queryByRole("blockquote")).toBeNull();
  expect(screen.getByText("使用或交接不能证明当前归属。").id).toBe(relation.getAttribute("aria-describedby"));
  expect(labels()).toEqual(["查看关系依据 飞穗·织苇 使用过 岚灯杖", "查看关系依据 飞穗·织苇 交付 岚灯杖"]);
  fireEvent.click(by("查看关系依据 飞穗·织苇 交付 岚灯杖"));
  fireEvent.click(by("打开原文 铜羽册 第2版"));
  expect(props.onOpen).toHaveBeenCalledExactlyOnceWith(gave.evidence[0]);
  fireEvent.click(by("聚焦 岚灯杖"));
  expect(props.onFollow).toHaveBeenCalledExactlyOnceWith(staff.id, gave);
  rerender(<BodyAtlas {...props} focus={staff.id} data={projection} />);
  expect(relation.value).toBe("");
  expect(screen.queryByText(/不能证明当前归属/)).toBeNull();
  selectRelation("使用过");
  expect(labels()).toEqual(["查看关系依据 飞穗·织苇 使用过 岚灯杖"]);
});

it.each(["region", "place"] as const)("distinguishes a %s's residents from the site and named participants", kind => {
  const site = { ...basin, kind };
  const fair = ledger("fair", "草灯会", "event");
  const people = entry(site, "居民参与", fair);
  const data = { nodes: [site, reef, fair, rider], edges: [
    people, entry(fair, "发生于", reef), entry(rider, "参与", fair), entry(fair, "居民参与", site, true),
  ] };
  render(<BodyAtlas {...params()} focus={fair.id} data={data} />);
  const note = "居民参与了这件事。具体参与者和发生地点需另查原文。";
  selectRelation("居民参与");
  expect(labels()).toEqual(["查看关系依据 鼓禾原 居民参与 草灯会"]);
  fireEvent.click(by("查看关系依据 鼓禾原 居民参与 草灯会"));
  expect(panel().getByText(note)).toBeTruthy();
  expect(panel().getByRole("blockquote").textContent).toBe(people.evidence[0].excerpt);
  for (const verb of ["发生于", "参与", "同段出现"]) {
    selectRelation(verb);
    fireEvent.click(panel().getByRole("button", { name: /查看关系依据/ }));
    expect(panel().queryByText(note)).toBeNull();
  }
});

it("counts distinct applicable verbs only, reads the selected incoming edge and clears grouping on focus change", () => {
  const props = { ...params(), onFollow: vi.fn() };
  const home = entry(reed, "驻地", reef);
  const original = entry(reef, "封地所在", reed);
  original.evidence[0].excerpt = "鸣贝堡是织苇家族的封地所在。";
  original.evidence[0].end = original.evidence[0].excerpt.length;
  const partial = [home, entry(reed, "驻地", basin), entry(rider, "曾统治", basin), entry(reed, "来自", reef, true),
    entry(reed, "联合", silk), entry(silk, "联合", reed), entry(rider, "效忠", reed), entry(silk, "分支", reed, true)];
  const { rerender } = render(<BodyAtlas {...props} data={{ nodes: ledgerNodes, edges: partial }} />);
  expect(screen.queryByRole("option", { name: /家族往来|家族与地点/ })).toBeNull();
  const full = { nodes: ledgerNodes, edges: [...partial, original, entry(silk, "宣战", reed)] };
  rerender(<BodyAtlas {...props} data={full} focus="reed" />);
  selectRelation("家族与地点");
  fireEvent.click(by("查看关系依据 鸣贝堡 封地所在 织苇家族"));
  expect(panel().getByRole("blockquote").textContent).toBe(original.evidence[0].excerpt);
  fireEvent.click(by("打开原文 铜羽册 第2版"));
  expect(props.onOpen).toHaveBeenCalledExactlyOnceWith(original.evidence[0]);
  fireEvent.click(by("聚焦 鸣贝堡"));
  expect(props.onFollow).toHaveBeenCalledExactlyOnceWith(reef.id, original);
  rerender(<BodyAtlas {...props} data={full} focus="reef" />);
  expect((screen.getByLabelText("关系类型") as HTMLSelectElement).value).toBe("");
  expect(screen.queryByRole("option", { name: "家族往来" })).toBeNull();
  expect(screen.queryByText(/地点关联不代表领有/)).toBeNull();
});

it("never reinterprets an exact predicate as a group or a group as a new literal predicate after refresh", () => {
  const props = params();
  const base = { nodes: ledgerNodes, edges: [entry(reed, "联姻", silk), entry(silk, "效忠", reed)] };
  const conflict = { ...base, edges: [...base.edges, entry(rider, "家族往来", silk)] };
  const { rerender } = render(<BodyAtlas {...props} data={base} />);
  selectRelation("家族往来");
  expect(labels()).toHaveLength(2);
  rerender(<BodyAtlas {...props} data={conflict} />);
  expect(screen.getAllByRole("option", { name: "家族往来" })).toHaveLength(1);
  expect(labels()).toHaveLength(3);
  selectRelation("家族往来");
  expect(labels()).toEqual(["查看关系依据 飞穗·织苇 家族往来 绒蹄家族"]);
  expect(screen.queryByText(/仅列家族之间/)).toBeNull();
  rerender(<BodyAtlas {...props} data={base} />);
  expect((screen.getByLabelText("关系类型") as HTMLSelectElement).value).toBe("");
});

it("lets users inspect each predicate between the same endpoints and clear stale evidence", () => {
  const other = { ...excerpt, excerpt: "逐灯者修补了雾弦。", version: 3 };
  const props = params();
  const expanded = {
    nodes: data.nodes,
    edges: [...data.edges, { ...data.edges[0], predicate: "修补", evidence: [other] }],
  };
  const { rerender } = render(<BodyAtlas {...props} data={expanded} />);
  fireEvent.change(screen.getByRole("combobox", { name: "关系类型" }), { target: { value: "修补" } });
  expect(screen.queryByRole("button", { name: /查看关系依据.*保管/ })).toBeNull();
  fireEvent.click(by("查看关系依据 逐灯者 修补 雾弦"));
  expect(by("打开原文 星绢档案 第3版")).toBeTruthy();
  rerender(<BodyAtlas {...props} />);
  expect(screen.queryByText(other.excerpt)).toBeNull();
  expect(screen.queryByRole("button", { name: /打开原文.*第3版/ })).toBeNull();
  expect(by("查看关系依据 逐灯者 保管 雾弦")).toBeTruthy();
});

it("follows the inspected predicate or a visible edge, never one hidden by a filter", () => {
  const props = params();
  const onFollow = vi.fn();
  const selected = { ...data.edges[0], predicate: "修补" };
  const related = { nodes: data.nodes, edges: [...data.edges, selected] };
  render(<BodyAtlas {...props} data={related} focus="keeper" onFollow={onFollow} />);
  fireEvent.click(by("查看关系依据 逐灯者 修补 雾弦"));
  fireEvent.click(by("聚焦 雾弦"));
  expect(onFollow).toHaveBeenLastCalledWith("string", selected);
  fireEvent.change(screen.getByRole("combobox", { name: "关系类型" }), { target: { value: "保管" } });
  fireEvent.click(by(/器物 雾弦/));
  expect(onFollow).toHaveBeenLastCalledWith("string", data.edges[0]);
  fireEvent.click(by("本图实体 · 3"));
  fireEvent.click(by("选择实体 霜织台"));
  expect(onFollow).toHaveBeenLastCalledWith("hall", undefined);
  expect(props.onFocus).not.toHaveBeenCalled();
});

it("focuses an entity outside the canvas from the searchable catalogue, even without edges", () => {
  const props = params();
  const nodes = Array.from({ length: 90 }, (_, i) => ({ ...data.nodes[1], id: "n" + i, label: "雾弦" + i }));
  const isolated = { nodes, edges: [] };
  const { rerender } = render(<BodyAtlas {...props} data={isolated} />);
  expect(graph().queryByRole("button", { name: /雾弦89/ })).toBeNull();
  fireEvent.click(by("本图实体 · 90"));
  fireEvent.change(screen.getByRole("searchbox", { name: "在本图中查找实体" }), {
    target: { value: "雾弦89" },
  });
  fireEvent.click(by("选择实体 雾弦89"));
  expect(props.onFocus).toHaveBeenCalledWith("n89");
  rerender(<BodyAtlas {...props} data={isolated} view="cloud" focus="n89" />);
  const cloud = within(screen.getByRole("region", { name: "正文词云" }));
  expect(cloud.getByRole("button", { name: /雾弦89/ }).getAttribute("aria-pressed")).toBe("true");
  expect(by("打开原文 星绢档案 第4版")).toBeTruthy();
  fireEvent.click(by("返回总览"));
  expect(props.onFocus).toHaveBeenLastCalledWith("");
});

it("filters by entity kind, supports keyboard movement and exposes empty results", () => {
  const props = params();
  const { rerender } = render(<BodyAtlas {...props} />);
  expect(screen.queryByRole("option", { name: "文化" })).toBeNull();
  const first = graph().getByRole("button", { name: /人物 逐灯者，12 次提及/ });
  fireEvent.keyDown(first, { key: "End" });
  expect(document.activeElement?.getAttribute("data-entity")).toBe("hall");
  fireEvent.change(screen.getByRole("combobox", { name: "实体类别" }), { target: { value: "place" } });
  expect(graph().queryByRole("button", { name: /逐灯者/ })).toBeNull();
  fireEvent.click(graph().getByRole("button", { name: /霜织台/ }));
  expect(props.onFocus).toHaveBeenCalledWith("hall");
  rerender(<BodyAtlas {...props} data={{ nodes: [], edges: [] }} />);
  expect(screen.queryByText(/霜织台/)).toBeNull();
  expect(screen.getByText(/暂无.*实体/)).toBeTruthy();
});

const category = () => screen.getByRole("combobox", { name: "实体类别" }) as HTMLSelectElement;
it("delegates all nine categories to corpus browsing without trimming other endpoints", () => {
  const change = vi.fn();
  const props = params();
  render(<BodyAtlas {...props} browse={{ kind: "person", change }} />);
  expect([...category().options].map(option => option.text)).toEqual([
    "全部类别", "人物", "家族", "地点", "地区", "事件", "文化", "器物", "组织", "主题",
  ]);
  expect(category().value).toBe("person");
  expect(graph().getByRole("button", { name: /器物 雾弦/ })).toBeTruthy();
  expect(by("查看关系依据 逐灯者 保管 雾弦")).toBeTruthy();
  expect(by("查看关系依据 霜织台 同段出现 逐灯者")).toBeTruthy();
  fireEvent.change(category(), { target: { value: "culture" } });
  expect(change).toHaveBeenCalledExactlyOnceWith("culture");
  expect(category().value).toBe("person");
  fireEvent.change(screen.getByRole("combobox", { name: "关系类型" }), { target: { value: "保管" } });
  expect(screen.queryByRole("button", { name: /查看关系依据.*同段出现/ })).toBeNull();
  expect(by("查看关系依据 逐灯者 保管 雾弦")).toBeTruthy();
});

it("keeps the category control accessible for empty, missing and isolated focused entities", () => {
  const change = vi.fn();
  const props = { ...params(), view: "cloud" as const, browse: { kind: "culture", change } };
  const empty = { nodes: [], edges: [] };
  const { rerender } = render(<BodyAtlas {...props} data={empty} />);
  expect(category().value).toBe("culture");
  expect(screen.getByText(/暂无.*实体/)).toBeTruthy();
  fireEvent.change(category(), { target: { value: "object" } });
  expect(change).toHaveBeenCalledExactlyOnceWith("object");
  rerender(<BodyAtlas {...props} data={empty} focus="keeper" />);
  expect(category().options[0].text).toBe("全部邻居");
  fireEvent.click(by("返回总览"));
  expect(props.onFocus).toHaveBeenCalledExactlyOnceWith("");
  rerender(<BodyAtlas {...props} data={{ nodes: [data.nodes[0]], edges: [] }} focus="keeper" />);
  expect(category().value).toBe("culture");
  expect(by("打开原文 星绢档案 第4版")).toBeTruthy();
  fireEvent.change(category(), { target: { value: "" } });
  expect(change).toHaveBeenLastCalledWith("");
});

it("clears both the local explicit-only filter and the controlled category from an empty graph", () => {
  const change = vi.fn();
  const inferred = { nodes: data.nodes, edges: [data.edges[1]] };
  render(<BodyAtlas {...params()} data={inferred} browse={{ kind: "place", change }} />);
  fireEvent.click(screen.getByRole("checkbox", { name: "只看明确关系" }));
  expect(screen.queryByRole("button", { name: /查看关系依据/ })).toBeNull();
  fireEvent.click(by("清除图内筛选"));
  expect(change).toHaveBeenCalledExactlyOnceWith("");
  expect(by("查看关系依据 霜织台 同段出现 逐灯者")).toBeTruthy();
});

it("explains an all-dotted graph and restores just the hidden co-mentions without changing the scope", () => {
  const props = { ...params(), browse: { kind: "event", change: vi.fn() } };
  const fair = ledger("fair", "草灯会", "event");
  const festival = ledger("festival", "春汛祭", "event");
  const near = entry(basin, "同段出现", fair, true);
  const dotted = { nodes: [basin, fair, festival], edges: [near, entry(festival, "同段出现", basin, true)] };
  const { rerender } = render(<BodyAtlas {...props} data={dotted} />);
  expect(screen.getByText("本图仅有 2 条同段线索，请核对原文。").getAttribute("role")).toBe("status");
  expect(screen.queryByRole("button", { name: "显示同段线索" })).toBeNull();
  fireEvent.click(by("查看关系依据 鼓禾原 同段出现 草灯会"));
  const only = screen.getByRole("checkbox", { name: "只看明确关系" }) as HTMLInputElement;
  fireEvent.click(only);
  const hidden = screen.getByText("本图没有明确关系，已隐藏 2 条同段线索。");
  expect(hidden.id).toBe(only.getAttribute("aria-describedby"));
  expect(panel().queryByRole("blockquote")).toBeNull();
  const restore = by("显示同段线索");
  restore.focus();
  fireEvent.click(restore);
  expect(only.checked).toBe(false);
  expect(document.activeElement).toBe(only);
  expect(props.browse.change).not.toHaveBeenCalled();
  expect(category().value).toBe("event");
  expect(labels()).toHaveLength(2);
  expect(panel().queryByRole("blockquote")).toBeNull();
  fireEvent.click(only);
  rerender(<BodyAtlas {...props} data={{ ...dotted, edges: [near, entry(festival, "发生于", basin)] }} />);
  expect(screen.queryByText(/已隐藏.*同段线索/)).toBeNull();
  expect(screen.queryByRole("button", { name: "显示同段线索" })).toBeNull();
  expect(labels()).toEqual(["查看关系依据 春汛祭 发生于 鼓禾原"]);
  rerender(<BodyAtlas {...props} data={{ ...dotted, edges: [] }} />);
  expect(screen.queryByText(/条同段线索/)).toBeNull();
  expect(screen.queryByRole("button", { name: "显示同段线索" })).toBeNull();
});

it("keeps the corpus category for return to overview when following a directory entry", () => {
  const props = params();
  const change = vi.fn();
  render(<BodyAtlas {...props} browse={{ kind: "place", change }} />);
  fireEvent.click(by("本图实体 · 3"));
  fireEvent.click(by("选择实体 霜织台"));
  expect(props.onFocus).toHaveBeenCalledExactlyOnceWith("hall");
  expect(change).not.toHaveBeenCalled();
});

it("restores keyboard focus at the selected node when the graph is redrawn", () => {
  const props = params();
  const { rerender } = render(<BodyAtlas {...props} />);
  const current = graph().getByRole("button", { name: /器物 雾弦，9 次提及/ });
  current.focus();
  fireEvent.click(current);
  rerender(<BodyAtlas {...props} focus="string" />);
  expect(document.activeElement?.getAttribute("data-entity")).toBe("string");
});

it("does not let an unavailable relation filter hide a new set of standalone entities", () => {
  const props = params();
  const { rerender } = render(<BodyAtlas {...props} />);
  fireEvent.click(screen.getByRole("checkbox", { name: "只看明确关系" }));
  rerender(<BodyAtlas {...props} data={{ nodes: data.nodes, edges: [] }} />);
  expect(graph().getByRole("button", { name: /地点 霜织台/ })).toBeTruthy();
  expect(screen.queryByText("明确陈述")).toBeNull();
});

it("opens relation evidence from a focused word and highlights only literal mentions", () => {
  const props = params();
  render(<BodyAtlas {...props} view="cloud" focus="keeper" />);
  fireEvent.click(by("查看关系依据 逐灯者 保管 雾弦"));
  expect(panel().getByText("明确陈述")).toBeTruthy();
  const quote = panel().getByRole("blockquote");
  expect(quote.textContent).toBe(excerpt.excerpt);
  expect([...quote.querySelectorAll("mark")].map(m => m.textContent)).toEqual(["逐灯者", "雾弦"]);
  fireEvent.click(by("打开原文 星绢档案 第4版"));
  expect(props.onOpen).toHaveBeenCalledWith(excerpt);
});
