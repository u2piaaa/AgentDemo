// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { App } from "./App";
import * as api from "./api";
import type { StreamEvent } from "./types";

vi.mock("./api", async (importOriginal) => ({
  ...await importOriginal<typeof import("./api")>(),
  workspaceApi: vi.fn(async (path: string) => path === "models"
    ? { models: [{ id: "default", name: "Test", host: "fixture.local" }], default_id: "default" }
    : path === "preferences" ? {revision:0,traits:[],defaults:null} : []),
  getAuthStatus: vi.fn().mockResolvedValue({ required: false }),
  getCurrentUser: vi.fn().mockResolvedValue({ id: "u1", username: "fixture" }),
  getConversations: vi.fn().mockResolvedValue([
    { id: "c1", title: "First chat" }, { id: "c2", title: "Second chat" },
  ]),
  getChatWindow: vi.fn(async (id) => ({ offset: 0, total: 1, earlier_tools: [], matches: [],
    items: [{ id: `a-${id}`, role: "assistant", content: id === "c1" ? "First saved answer" : "Second saved answer" }] })),
  getDocuments: vi.fn().mockResolvedValue([]), getTools: vi.fn().mockResolvedValue([]),
  getMcpServers: vi.fn().mockResolvedValue([]), getMcpResources: vi.fn().mockResolvedValue([]),
  getMcpPrompts: vi.fn().mockResolvedValue([]), getTasks: vi.fn().mockResolvedValue([]),
  getTaskSchedules: vi.fn().mockResolvedValue([]), streamChat: vi.fn(),
  logout: vi.fn().mockResolvedValue(undefined), uploadDocument: vi.fn(),
  deleteConversation: vi.fn(), updateConversationTitle: vi.fn(),
}));

beforeEach(() => {
  vi.clearAllMocks();
  window.matchMedia = vi.fn().mockImplementation(() => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
});
afterEach(() => cleanup());

async function openWorkspace() {
  render(<App />);
  await screen.findByText("First saved answer");
}

describe("workspace streaming lifecycle", () => {
  it("does not apply a late token or completion to a newly selected conversation", async () => {
    let receive!: (event: StreamEvent) => void;
    let finish!: () => void;
    let signal!: AbortSignal;
    vi.mocked(api.streamChat).mockImplementation((_text, _conversation, callback, incoming) => {
      receive = callback; signal = incoming!;
      return new Promise<void>((resolve) => { finish = resolve; });
    });
    await openWorkspace();
    fireEvent.change(screen.getByRole("textbox", { name: "输入消息" }), { target: { value: "Start streaming" } });
    fireEvent.click(screen.getByRole("button", { name: "发送消息" }));
    await act(async () => receive({ event: "token", data: { text: "Old live answer" } }));
    fireEvent.click(screen.getByRole("button", { name: "Second chat" }));
    await screen.findByText("Second saved answer");
    expect(signal.aborted).toBe(true);
    await act(async () => {
      receive({ event: "token", data: { text: "Late leaked text" } });
      receive({ event: "done", data: { conversation_id: "c1", citations: [] } });
      finish();
    });
    expect(screen.queryByText(/Old live answer|Late leaked text/)).toBeNull();
    expect(screen.getByRole("heading", { name: "Second chat" })).toBeTruthy();
  });

  it("keeps a partial answer visible when the user stops generation", async () => {
    let receive!: (event: StreamEvent) => void;
    vi.mocked(api.streamChat).mockImplementation((_text, _conversation, callback, signal) => {
      receive = callback;
      return new Promise((_resolve, reject) => signal!.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError"))));
    });
    await openWorkspace();
    fireEvent.change(screen.getByRole("textbox", { name: "输入消息" }), { target: { value: "Start streaming" } });
    fireEvent.click(screen.getByRole("button", { name: "发送消息" }));
    await act(async () => receive({ event: "token", data: { text: "A useful partial answer" } }));
    fireEvent.click(screen.getByRole("button", { name: "停止生成" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "停止生成" })).toBeNull());
    expect(screen.getByText("A useful partial answer")).toBeTruthy();
    expect(screen.getAllByText("生成已停止").length).toBeGreaterThan(0);
  });

  it("keeps reading position while tokens arrive and provides a jump-to-latest control", async () => {
    let receive!: (event: StreamEvent) => void;
    vi.mocked(api.streamChat).mockImplementation((_text, _conversation, callback) => {
      receive = callback; return new Promise(() => {});
    });
    await openWorkspace();
    fireEvent.change(screen.getByRole("textbox", { name: "输入消息" }), { target: { value: "Long answer" } });
    fireEvent.click(screen.getByRole("button", { name: "发送消息" }));
    const list = document.querySelector(".message-list")!;
    Object.defineProperties(list, { scrollHeight: { configurable: true, value: 2000 }, clientHeight: { configurable: true, value: 500 } });
    list.scrollTop = 100;
    fireEvent.scroll(list);
    await act(async () => receive({ event: "token", data: { text: "More content" } }));
    expect(list.scrollTop).toBe(100);
    fireEvent.click(screen.getByRole("button", { name: "回到底部" }));
    expect(list.scrollTop).toBe(2000);
  });
});

it("opens a mobile inspector as a modal and closes it with Escape", async () => {
  window.matchMedia = vi.fn().mockImplementation(() => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
  await openWorkspace();
  fireEvent.click(screen.getByRole("button", { name: "打开运行详情" }));
  const dialog = screen.getByRole("dialog", { name: "运行详情" });
  expect(dialog.getAttribute("aria-modal")).toBe("true");
  expect(document.querySelector(".chat-panel")?.hasAttribute("inert")).toBe(true);
  fireEvent.keyDown(dialog, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "运行详情" })).toBeNull());
  expect(document.querySelector(".chat-panel")?.hasAttribute("inert")).toBe(false);
});

describe("recoverable chat actions", () => {
  it("keeps the failure and prompt after an SSE error in a fresh conversation", async () => {
    vi.mocked(api.streamChat).mockImplementationOnce(async (_text, _conversation, receive) => {
      receive({event: "error", data: {message: "Model request exceeded its total time budget"}});
    });
    await openWorkspace();
    fireEvent.click(screen.getByRole("button", {name:"新对话"}));
    const input = screen.getByRole("textbox", {name:"输入消息"}) as HTMLTextAreaElement;
    fireEvent.change(input, {target:{value:"Try this question"}});
    fireEvent.click(screen.getByRole("button", {name:"发送消息"}));
    const feedback = await screen.findByRole("alert");
    expect(feedback.textContent).toContain("模型响应超时");
    expect(input.value).toBe("Try this question");
    expect(api.streamChat).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button",{name:"关闭提示"}));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("retains a new draft and recovers the old question only when requested", async () => {
    let reject!: (reason:Error) => void;
    vi.mocked(api.streamChat).mockImplementationOnce(() =>
      new Promise<void>((_,fail)=>{reject=fail;}));
    await openWorkspace();
    const input = screen.getByRole("textbox",{name:"输入消息"}) as HTMLTextAreaElement;
    fireEvent.change(input,{target:{value:"original"}});
    fireEvent.click(screen.getByRole("button",{name:"发送消息"}));
    fireEvent.change(input,{target:{value:"next thought"}});
    await act(async()=>reject(new Error("offline")));
    expect(input.value).toBe("next thought");
    fireEvent.click(await screen.findByRole("button",{name:"追加原提问"}));
    expect(input.value).toBe("next thought\noriginal");
    fireEvent.click(screen.getByRole("button",{name:"Second chat"}));
    await screen.findByText("Second saved answer");
    expect(input.value).toBe("");
    fireEvent.click(screen.getByRole("button",{name:"First chat"}));
    await screen.findByText("First saved answer");
    expect(input.value).toBe("next thought\noriginal");
  });

  it("discards an upload finishing after a conversation switch",async()=>{
    let fail!: (reason:Error)=>void;
    vi.mocked(api.uploadDocument).mockImplementationOnce(()=>new Promise((_,reject)=>{fail=reject;}));
    await openWorkspace();
    const input = document.querySelector("#document-upload")!;
    fireEvent.change(input,{target:{files:[new File(["sample"],"sample.txt")]}});
    expect(api.uploadDocument).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button",{name:"Second chat"}));
    await screen.findByText("Second saved answer");
    await act(async()=>fail(new Error("late failure from previous chat")));
    expect(screen.queryByText(/late failure/)).toBeNull();
    expect(screen.getByText("Second saved answer")).toBeTruthy();
  });
});
