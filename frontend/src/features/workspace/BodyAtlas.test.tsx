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
