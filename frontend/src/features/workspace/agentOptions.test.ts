import { expect, it } from "vitest";
import { freshOptions, normalizeAgent } from "./types";

const guided = {...freshOptions(), model_ids:["chat"], tools_enabled:true, agent_mode:true};
it("requires a single eligible model, tool permission and a memory scope", () => {
  expect(normalizeAgent(guided).agent_steps).toBe(4);
  expect(normalizeAgent({...guided, agent_steps:7}, 3).agent_steps).toBe(3);
  for (const invalid of [
    {model_ids:["local"]}, {model_ids:[]}, {model_ids:["chat","chat-2"]},
    {auto_route:true}, {tools_enabled:null}, {tools_enabled:false},
    {scope:{...guided.scope,mode:"none" as const}},
  ]) {
    const disabled = normalizeAgent({...guided, ...invalid});
    expect(disabled.agent_mode).toBe(false);
    expect(normalizeAgent({...guided,agent_mode:disabled.agent_mode}).agent_mode).toBe(false);
  }
});
