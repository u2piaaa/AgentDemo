// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { extractLatestCitations } from "../runtime/runtimeTrace";
import { TaskScope } from "../tasks/TaskScope";
import type { Citation } from "../../types";
import { AnswerBody } from "./ChatControls";
import { graphEvidence, retrievalLabel } from "./graphEvidence";
import { allowsGraphRecall, freshOptions, type WorkspaceTrace } from "./types";
import { WorkspaceContext, type Workspace } from "./Workspace";

afterEach(cleanup);

const person: Citation = {
  source_number: 5, title: "人物小传", document_id: "doc1", chunk_index: 2, content: "栖雪出身于云枝家族。",
  retrieval_method: "graph",
  metadata: {item_id:"person", version:2, start_char:100, end_char:110, graph_step:1, graph_predicate:"出身于"},
};
const house: Citation = {
  source_number: 3, title: "家族档案", document_id: "doc2", chunk_index: 8, content: "雾桥堡是云枝家族的居城。",
  retrieval_method: "graph",
  metadata: {item_id:"house", version:4, start_char:122, end_char:134, graph_step:2, graph_predicate:"驻地"},
};
const direct: Citation = {
  source_number: 1, title: "地名索引", document_id: "doc3", chunk_index: 1,
  retrieval_method: "keyword", content: "雾桥堡",
};
const trace: WorkspaceTrace = {
  options: { ...freshOptions(), model_ids:["default"] }, models:[], spaces:[], persona:null,
  history_count:2, graph_recall:true, graph_status:"used",
};

function show(citations: Citation[], workspace?: WorkspaceTrace) {
  const open = vi.fn();
  const message = {
    id: "history", role: "assistant" as const, content:"依据见 [3] 和 [5]。",
    metadata_: { citations, workspace },
  };
  const screen = render(
    <WorkspaceContext.Provider value={{open, spaces:[]} as unknown as Workspace}>
      <AnswerBody message={message} conversation="saved" busy={false} />
    </WorkspaceContext.Provider>
  );
  return { open, message, ...screen };
}

it("labels saved graph steps independently of source order and opens the cited version at the original range", () => {
  const {open, message, container} = show([direct, house, person], trace);
  const labels = graphEvidence(extractLatestCitations([message]));
  expect(labels.get(house)).toBe("关联依据 2/2 · 驻地");
  expect(labels.get(person)).toBe("关联依据 1/2 · 出身于");
  expect(labels.has(direct)).toBe(false);
  expect(retrievalLabel(house)).toBe("关联检索");
  const second = container.querySelector<HTMLDetailsElement>('details[data-number="3"]')!;
  expect(second.querySelector("summary")?.textContent).toContain("关联依据 2/2 · 驻地");
  expect(second.querySelector("summary")?.textContent).toContain("v4 · 第 9 段");
  expect(screen.getByText(/根据关联依据 1 的线索/)).toBeTruthy();
  second.scrollIntoView = vi.fn();
  fireEvent.click(screen.getByRole("button", {name:"查看资料 3，家族档案"}));
  expect(second.open).toBe(true);
  expect(within(second).getByRole("region").textContent).toBe(house.content);
  fireEvent.click(within(second).getByRole("button", {name:"在原文中定位"}));
  expect(open).toHaveBeenCalledWith({type:"detail",id:"house",version:4,start:122,end:134});
});

it("explains the previous subject only for a complete follow-up path", () => {
  const followed = { ...trace, graph_followup: true };
  const pair = show([person, house], followed);
  expect(pair.container.textContent).toContain("沿用上一问的对象");
  pair.unmount();
  const incomplete = show([person], followed);
  expect(incomplete.container.textContent).not.toContain("沿用上一问的对象");
});

it("does not invent graph steps for missing, truncated, duplicate, or ordinary citations", () => {
  for (const rows of [[person], [person, person], [person, house, house], [person, direct],
    [person,{...house,metadata:{...house.metadata,truncated:true}}],
    [person,{...house,metadata:{...house.metadata,graph_predicate:""}}]]) {
    expect(graphEvidence(rows).size).toBe(0);
  }
  const {container} = show([person], trace);
  expect(container.textContent).not.toMatch(/关联依据|家族档案|雾桥堡/);
});

it("keeps the original evidence on a fork without inventing its previous model or route", () => {
  const {container} = show([house, person]);
  expect(container.querySelectorAll(".graph-label")).toHaveLength(2);
  expect(container.textContent).toContain("检索到的资料");
  expect(container.textContent).not.toMatch(/提供给模型|摘录来源/);
  expect(container.querySelector(".trace-scope")).toBeNull();
  expect(retrievalLabel({...direct,retrieval_method:"memory"})).toBe("长期记忆");
  expect(retrievalLabel({...direct,retrieval_method:"conversation_context"})).toBe("附件上下文");
});

it("explains a missing pair without exposing the dropped excerpts or claiming a model used them", () => {
  const {container,unmount} = show([], {...trace, graph_status:"budget"});
  expect(container.textContent).toContain("上下文长度不足");
  expect(container.querySelector(".citation-list")).toBeNull();
  unmount();
  const fallback = show([direct], {...trace, graph_status:"fallback"});
  expect(fallback.container.textContent).toContain("本轮使用常规检索");
  expect(fallback.container.textContent).toContain("「知识图谱」的「文章正文」");
  expect(fallback.container.textContent).not.toMatch(/关联依据|云枝家族/);
  expect(fallback.container.querySelectorAll(".citation-list details")).toHaveLength(1);
});

it("keeps the scope and task preference separate from the retrieved result", () => {
  const base = freshOptions().scope;
  expect(allowsGraphRecall({...base,mode:"items",item_ids:["only"]})).toBe(true);
  expect(allowsGraphRecall({...base,mode:"items",edition:"first",item_ids:["only"]})).toBe(false);
  const scope = {...base, mode:"spaces" as const,space_ids:["s"]};
  expect(allowsGraphRecall(scope)).toBe(true);
  const options = {...trace.options,graph_recall:false,scope};
  const {container,rerender} = render(<TaskScope value={{ ...trace, options, graph_status:"off" }} />);
  expect(container.textContent).toContain("关联检索关闭");
  rerender(<TaskScope value={null}/>);
  expect(container.textContent).toBe("");
});

it("separates local excerpts from model input and ignores graph hints on runtime responses", () => {
  const local = show([person,house], { ...trace, options: {...trace.options, model_ids:["local"]} });
  expect(local.container.textContent).toContain("摘录来源");
  expect(local.container.textContent).not.toContain("本轮提供给模型");
  expect(local.container.querySelectorAll(".graph-label")).toHaveLength(2);
  local.unmount();
  const runtime = show([], {...trace, answer_origin:"runtime", graph_status:"budget"});
  expect(runtime.container.textContent).not.toMatch(/关联依据|上下文长度不足/);
});
