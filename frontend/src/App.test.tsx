// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { App } from "./App";
import { freshOptions } from "./features/workspace/types";
import * as api from "./api";
import type { Message, StreamEvent } from "./types";

vi.mock("./api", async (importOriginal) => ({
  ...await importOriginal<typeof import("./api")>(),
  workspaceApi: vi.fn(async (path: string) => path === "models"
    ? { models: [{ id: "default", name: "Test", host: "fixture.local" }, {id: "local", name: "离线查找"}], default_id: "default" }
    : path.startsWith("history?") ? {total: 1, items: [
      {id: "c1", title: "First chat", updated_at: "2026-01-01", count: 1, platform: "AgentDemo"}
    ]}
    : path === "preferences" ? {revision:0,traits:[],defaults:null} : []),
  getAuthStatus: vi.fn().mockResolvedValue({ required: false }),
  openLocalWorkspace: vi.fn(), checkLocalSession: vi.fn(), manageRemoteAccess: vi.fn(),
  getCurrentUser: vi.fn().mockResolvedValue({ id: "u1", username: "fixture" }),
  getConversations: vi.fn().mockResolvedValue([
    { id: "c1", title: "First chat" }, { id: "c2", title: "Second chat" },
  ]),
  getChatWindow: vi.fn(async (id) => ({ offset: 0, total: 1, earlier_tools: [], matches: [],
    items: [{ id: `a-${id}`, role: "assistant", content: id === "c1" ? "First saved answer" : "Second saved answer" }] })),
  getDocuments: vi.fn().mockResolvedValue([]), getTools: vi.fn().mockResolvedValue([]),
  getMcpServers: vi.fn().mockResolvedValue([]), getMcpResources: vi.fn().mockResolvedValue([]),
  getMcpPrompts: vi.fn().mockResolvedValue([]), getTasks: vi.fn().mockResolvedValue([]),
  getTaskSchedules: vi.fn().mockResolvedValue([]), streamChat: vi.fn(), streamConfirmedTool: vi.fn(),
  createConversation: vi.fn().mockResolvedValue({id: "c3", title: "New chat"}),
  createTaskSchedule: vi.fn().mockResolvedValue({id: "s1", name: "Test schedule"}),
  register: vi.fn(), login: vi.fn().mockResolvedValue({ token: "fixture", user: {id: "u2", username: "other"} }),
  setAuthToken: vi.fn(), logout: vi.fn().mockResolvedValue(undefined), uploadDocument: vi.fn(),
  deleteConversation: vi.fn(), updateConversationTitle: vi.fn(),
}));

beforeEach(() => {
  vi.clearAllMocks();
  window.history.replaceState(null, "", "#chat");
  window.matchMedia = vi.fn().mockImplementation(() => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
});
afterEach(() => cleanup());

async function openWorkspace() {
  render(<App />);
  await screen.findByText("First saved answer");
}

describe("independent server accounts", () => {
  const server = { required: false, server: true, registration: false };
  const button = (name: string) => screen.getByRole("button", { name });
  function expectServerLogin() {
    expect(screen.getByRole("heading", { name: "登录服务器工作区" })).toBeTruthy();
    expect(screen.getByText(location.host)).toBeTruthy();
    expect(screen.getByText(/账号由部署者创建/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "注册" })).toBeNull();
    expect(document.body.textContent).not.toMatch(/本机|客户端|首次使用|访问令牌/);
    expect((screen.getByLabelText("密码") as HTMLInputElement).autocomplete).toBe("current-password");
  }

  it("uses the current host, keeps server login after sign-out, and never offers local or guest access", async () => {
    api.setAccessToken("previous-project");
    vi.mocked(api.getAuthStatus).mockResolvedValueOnce(server);
    vi.mocked(api.getCurrentUser).mockRejectedValueOnce(new api.ApiError(401, "expired"));
    render(<App />);
    await screen.findByLabelText("用户名");
    expectServerLogin();
    expect(localStorage.getItem("agent_access_token")).toBeNull();
    fireEvent.change(screen.getByLabelText("用户名"), { target: { value: "reader" } });
    fireEvent.change(screen.getByLabelText("密码"), { target: { value: "fixture-sign-in" } });
    fireEvent.click(button("进入工作区"));
    await screen.findByText("First saved answer");
    expect(api.login).toHaveBeenCalledWith("reader", "fixture-sign-in");
    expect(api.register).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText("other"));
    await act(() => vi.dynamicImportSettled());
    const settings = await screen.findByRole("region", { name: "当前服务器" });
    expect(settings.textContent).toContain(location.host);
    expect(settings.textContent).toContain("对话和资料保存在当前服务器");
    expect(settings.textContent).toContain("共享模型由部署者配置");
    expect(button("使用原文摘录")).toBeTruthy();
    expect(document.querySelector(".service-local")?.textContent).toContain("原文摘录");
    expect(document.body.textContent).not.toMatch(/本机|桌面|系统托盘|远程访问|注册|打开模型设置|backend\//);
    expect(document.querySelector(".service-template")).toBeNull();
    expect(document.querySelector('[data-service="primary"]')?.textContent).toContain("已配置");
    expect(document.querySelector('[data-service="secondary"]')?.textContent).toContain("未接入");
    fireEvent.click(button("导入项目文档"));
    await screen.findByText(/文件会上传到当前服务器/);
    fireEvent.click(button("网页"));
    expect(screen.getByText(/当前服务器不读取网页/)).toBeTruthy();
    expect((screen.getByLabelText("正文") as HTMLTextAreaElement).required).toBe(true);
    expect(screen.queryByRole("button", { name: "准备读取请求" })).toBeNull();
    fireEvent.keyDown(document, { key: "Escape" });
    fireEvent.click(button("退出登录"));
    await screen.findByLabelText("用户名");
    expectServerLogin();
    expect((screen.getByLabelText("密码") as HTMLInputElement).value).toBe("");
    expect(api.openLocalWorkspace).not.toHaveBeenCalled();
    expect(api.checkLocalSession).not.toHaveBeenCalled();
    expect(api.manageRemoteAccess).not.toHaveBeenCalled();
  });

  it("restores a server session with only excerpts, then expires without offering account creation", async () => {
    vi.mocked(api.getAuthStatus).mockResolvedValueOnce({ ...server, local: true });
    const excerpt = { id: "local", name: "本地摘录", group: "extractive", host: "本机" };
    vi.mocked(api.getChatWindow).mockResolvedValueOnce({
      offset: 0, total: 1, earlier_tools: [], matches: [],
      items: [{ id: "saved", conversation_id: "c1", role: "assistant", created_at: "",
        content: "First saved answer\n\n原文中写着本地摘录。",
        metadata: { workspace: { options: { scope: { mode: "universal", space_ids: [] } }, spaces: [], models: [excerpt] } },
      }],
    });
    const original = vi.mocked(api.workspaceApi).getMockImplementation()!;
    vi.mocked(api.workspaceApi).mockImplementation(async (path, ...args) => path === "models"
      ? { models: [excerpt], default_id: "local" }
      : original(path, ...args));
    try {
      await openWorkspace();
      await screen.findByText(/服务器关键词检索/);
      expect(screen.getByText("原文中写着本地摘录。")).toBeTruthy();
      expect(document.querySelector(".trace-scope")?.textContent).toContain("原文摘录");
      fireEvent.click(button("选择模型，原文摘录"));
      expect(screen.getByRole("dialog", { name: "选择模型" }).textContent).toContain("原文摘录");
      fireEvent.click(button("关闭"));
      fireEvent.click(screen.getByText("fixture"));
      await act(() => vi.dynamicImportSettled());
      await screen.findByRole("region", { name: "当前服务器" });
      expect(screen.getByText(/未配置对话模型/)).toBeTruthy();
      expect(document.querySelector(".service-state.active")).toBeNull();
      act(() => { window.dispatchEvent(new Event("agent-session-expired")); });
      expectServerLogin();
      expect(screen.getByRole("alert").textContent).toContain("过期");
      expect(api.openLocalWorkspace).not.toHaveBeenCalled();
    } finally {
      vi.mocked(api.workspaceApi).mockImplementation(original);
    }
  });

  it("keeps registration for source workspaces on the same hostname", async () => {
    vi.mocked(api.getCurrentUser).mockRejectedValueOnce(new api.ApiError(401, "expired"));
    render(<App />);
    await screen.findByRole("heading", { name: "登录工作区" });
    fireEvent.click(button("注册"));
    expect(screen.getByRole("heading", { name: "创建本地账户" })).toBeTruthy();
    expect((screen.getByLabelText("密码") as HTMLInputElement).autocomplete).toBe("new-password");
  });
});

it("shows a local sharing shortcut across pages and focuses the remote controls without losing a draft", async () => {
  const off = {
    state: "off", connector: "ready", share_id: null, mode: null, url: null, port: null, expires_at: null,
    model_id: null, guests: 0, invite_expires_at: null, message: null,
  } as const;
  vi.mocked(api.getAuthStatus).mockResolvedValueOnce({required: false, local: true});
  vi.mocked(api.openLocalWorkspace).mockResolvedValueOnce({
    locked: false, linked: false, protected: true, lost_link: false, token: "local.test",
    user: {id: "u1", username: "fixture"}, expires_at: "2031-01-01T10:00:00Z",
  });
  vi.mocked(api.checkLocalSession).mockResolvedValueOnce("starting").mockResolvedValue("active");
  vi.mocked(api.manageRemoteAccess).mockResolvedValueOnce({
    ...off, state: "active", share_id: "demo", mode: "quick", url: "https://demo.example.org",
    model_id: "local", expires_at: new Date(Date.now() + 180000).toISOString(),
  }).mockResolvedValue(off);
  await openWorkspace();
  const button = (name: string) => screen.getByRole("button", {name});
  const composer = () => screen.getByRole("textbox", {name: "输入消息"}) as HTMLTextAreaElement;
  fireEvent.change(composer(), {target: {value: "未发的草稿"}});
  expect(button("远程连接中")).toBeTruthy();
  await act(async () => {fireEvent.focus(window);});
  expect(button("远程访问中")).toBeTruthy();
  expect(api.manageRemoteAccess).not.toHaveBeenCalled();
  expect(document.body.textContent).not.toContain("demo.example.org");
  fireEvent.click(button("打开常用应用"));
  // The first workspace navigation lazily imports Panels and its dependencies.
  // Finish that import before measuring the rendered controls on a cold worker.
  await act(() => vi.dynamicImportSettled());
  await screen.findByRole("button", {name: "返回对话"});
  expect(screen.getByRole("region", {name: "常用应用"})).toBeTruthy();
  fireEvent.click(button("远程访问中"));
  await screen.findByRole("button", {name: "关闭远程访问"});
  expect(document.activeElement).toBe(screen.getByRole("heading", {name: "远程访问"}));
  fireEvent.click(button("远程访问中"));
  expect(document.activeElement).toBe(screen.getByRole("heading", {name: "远程访问"}));
  await act(async () => {fireEvent.click(button("关闭远程访问"));});
  expect(api.manageRemoteAccess).toHaveBeenLastCalledWith({action: "stop", share_id: "demo"}, expect.anything());
  expect(screen.queryByRole("button", {name: "远程访问中"})).toBeNull();
  fireEvent.click(button("返回对话"));
  expect(composer().value).toBe("未发的草稿");
});

describe("workspace streaming lifecycle", () => {
  it.each([
    {eventId: "here", storedId: "here", otherId: "other"},
    {eventId: "here", storedId: "old", otherId: "other"},
    {eventId: undefined, storedId: undefined, otherId: undefined},
  ])("keeps another window's approval when a stream ends ($eventId / $storedId)", async ({eventId, storedId, otherId}) => {
    await openWorkspace();
    const shared = {conversation_id: "c1", created_at: ""};
    const items: Message[] = [
      {...shared, id: "local-question", role: "user", content: "本窗口提问"},
      {...shared, id: "local-answer", role: "assistant", content: "本窗口回答", metadata: {trace_id: storedId}},
      {...shared, id: "other-question", role: "user", content: "另一窗口提问"},
      {...shared, id: "other-approval", role: "assistant", content: "", metadata: {
        trace_id: otherId, tool_calls: [{
          tool_name: "web_search", arguments: {query: "只搜索这条"}, requires_confirmation: true,
          approval_status: "pending", approval_id: "other-approval-id"
        }]
      }}
    ];
    vi.mocked(api.streamChat).mockImplementationOnce(async (_question, _id, receive) => {
      receive({event: "done", data: {conversation_id: "c1", citations: [], trace_id: eventId}});
    });
    const input = screen.getByRole("textbox", {name: "输入消息"}) as HTMLTextAreaElement;
    fireEvent.change(input, {target: {value: "本窗口提问"}});
    await vi.mocked(api.getChatWindow).withImplementation(
      async () => ({items, total: items.length, offset: 0, earlier_tools: [], matches: []}),
      async () => {
        await act(async () => {fireEvent.click(screen.getByRole("button", {name: "发送消息"}));});
        await screen.findByText("另一窗口提问");
      }
    );
    expect(document.querySelectorAll('[data-approval="other-approval-id"]')).toHaveLength(1);
    const own = screen.getByText("本窗口回答").closest("article");
    expect(!!own?.querySelector(".execution-trace")).toBe(!!eventId && eventId === storedId);
    expect(api.streamConfirmedTool).not.toHaveBeenCalled();
    fireEvent.change(input, {target: {value: "未发送的新提问"}});
    await act(async () => {fireEvent.click(screen.getByRole("button", {name: "确认执行"}));});
    expect(api.streamChat).toHaveBeenCalledOnce();
    expect(api.streamConfirmedTool).toHaveBeenCalledOnce();
    expect(vi.mocked(api.streamConfirmedTool).mock.calls[0][0]).toMatchObject({
      approvalId: "other-approval-id", message: "另一窗口提问", arguments: {query: "只搜索这条"}
    });
    expect(input.value).toBe("未发送的新提问");
  });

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

describe("unsent drafts stay in the current window", () => {
  const button = (name: string | RegExp) => screen.getByRole("button", {name});
  const composer = () => screen.getByRole("textbox", {name: "输入消息"}) as HTMLTextAreaElement;
  const type = (value: string) => fireEvent.change(composer(), {target: {value}});

  it("lets a bound chat turn off graph retrieval without changing scopes or starting a new thread", async () => {
    await openWorkspace();
    const toggle = () => screen.getByRole<HTMLInputElement>("checkbox", { name: "关联检索" });
    fireEvent.click(button("记忆范围，通用"));
    expect(toggle().checked).toBe(true);
    fireEvent.click(toggle());
    fireEvent.click(screen.getByLabelText("查阅资料初版"));
    expect(screen.queryByLabelText("关联检索")).toBeNull();
    fireEvent.click(screen.getByLabelText("查阅资料初版"));
    expect(toggle().checked).toBe(false);
    fireEvent.click(button(/^仅本对话/));
    expect(screen.queryByLabelText("关联检索")).toBeNull();
    fireEvent.click(button(/^无记忆/));
    expect(screen.queryByLabelText("关联检索")).toBeNull();
    fireEvent.click(button(/^通用/));
    fireEvent.click(button("应用范围"));
    vi.mocked(api.streamChat).mockImplementationOnce(async (_text, _chat, receive) => {
      receive({event: "done", data: {conversation_id: "c1", citations: []}});
    });
    type("只用直接检索");
    fireEvent.click(button("发送消息"));
    await waitFor(() => expect(api.streamChat).toHaveBeenCalledOnce());
    const [, chat, , , options] = vi.mocked(api.streamChat).mock.calls[0];
    expect(chat).toBe("c1");
    expect(options?.graph_recall).toBe(false);
    expect(options?.scope.mode).toBe("universal");
  });

  it("restores a saved graph choice with the local excerpt model and discards an unapplied change", async () => {
    vi.mocked(api.getConversations).mockResolvedValueOnce([{
      id:"c1", title:"First chat", created_at:"", updated_at:"",
      last_workspace: { ...freshOptions(), model_ids: ["local"], graph_recall: false },
    }]);
    await openWorkspace();
    fireEvent.click(button("记忆范围，通用"));
    const toggle = screen.getByRole<HTMLInputElement>("checkbox", {name:"关联检索"});
    expect(toggle.checked).toBe(false);
    fireEvent.click(toggle);
    fireEvent.click(button("关闭"));
    fireEvent.click(button("记忆范围，通用"));
    expect(screen.getByRole<HTMLInputElement>("checkbox", {name:"关联检索"}).checked).toBe(false);
    expect(api.streamChat).not.toHaveBeenCalled();
  });

  async function openSchedule(fresh = false) {
    await openWorkspace();
    if (fresh) fireEvent.click(button("新对话"));
    type("待确认的计划");
    fireEvent.click(button("添加与操作"));
    fireEvent.click(button("定时执行"));
  }

  it("leaves Enter on schedule controls to the browser without submitting the draft", async () => {
    await openSchedule(true);
    const close = button("关闭计划设置");
    const frequency = screen.getByLabelText("频率");
    const timezone = screen.getByLabelText("时区");
    // jsdom dispatches keydown without synthesizing the native button click.
    const nativeClose = fireEvent.keyDown(close, {key: "Enter"});
    expect(api.createConversation).not.toHaveBeenCalled();
    expect(nativeClose).toBe(true);
    expect(fireEvent.keyDown(frequency, {key: "Enter"})).toBe(true);
    expect(fireEvent.keyDown(timezone, {key: "Enter", isComposing: true})).toBe(true);
    expect(fireEvent.keyDown(timezone, {key: "Enter", keyCode: 229})).toBe(true);
    fireEvent.click(close);
    expect(screen.queryByText("定时执行这条任务")).toBeNull();
    expect(composer().value).toBe("待确认的计划");
    expect(api.createConversation).not.toHaveBeenCalled();
    expect(api.createTaskSchedule).not.toHaveBeenCalled();
    expect(api.streamChat).not.toHaveBeenCalled();
  });

  it("submits one schedule instead of the outer chat form on Enter in a schedule input", async () => {
    await openSchedule();
    expect(fireEvent.keyDown(screen.getByLabelText("时区"), {key: "Enter"})).toBe(false);
    await waitFor(() => expect(composer().value).toBe(""));
    expect(api.createTaskSchedule).toHaveBeenCalledOnce();
    expect(api.createTaskSchedule).toHaveBeenCalledWith(expect.objectContaining({
      prompt: "待确认的计划", conversation_id: "c1"
    }));
    expect(api.streamChat).not.toHaveBeenCalled();
  });

  async function deleteFromHistory() {
    let finish!: () => void;
    vi.mocked(api.deleteConversation).mockImplementationOnce(() => new Promise(done => {finish = done;}));
    fireEvent.click(button("对话历史"));
    fireEvent.click(await screen.findByRole("button", {name: "删除对话"}));
    fireEvent.click(button("确认删除"));
    expect(api.deleteConversation).toHaveBeenCalledWith("c1");
    return () => act(async () => finish());
  }

  it("keeps a new chat selection and draft when a history deletion completes late", async () => {
    await openWorkspace();
    const finish = await deleteFromHistory();
    fireEvent.click(button("Second chat"));
    await screen.findByText("Second saved answer");
    type("只属于第二个对话");
    await finish();
    expect(composer().value).toBe("只属于第二个对话");
    expect(screen.getByRole("heading", {name: "Second chat"})).toBeTruthy();
    expect(screen.queryByRole("button", {name: "First chat"})).toBeNull();
    expect(api.streamChat).not.toHaveBeenCalled();
  });

  it("unlinks an already deleted chat without erasing edits made after reopening it", async () => {
    await openWorkspace();
    const finish = await deleteFromHistory();
    fireEvent.click(button("First chat"));
    type("删除请求期间的新内容");
    await finish();
    expect(composer().value).toBe("删除请求期间的新内容");
    expect(screen.getByRole("heading", {name: "新对话"})).toBeTruthy();
    expect(screen.queryByRole("button", {name: "First chat"})).toBeNull();
    expect(api.streamChat).not.toHaveBeenCalled();
  });

  async function switchAccounts() {
    fireEvent.click(button("退出登录"));
    await screen.findByText("登录工作区");
    fireEvent.change(screen.getByLabelText("用户名"), {target:{value:"other"}});
    fireEvent.change(screen.getByLabelText("密码"), {target:{value:"placeholder"}});
    fireEvent.click(button("进入工作区"));
    await screen.findByText("First saved answer");
  }

  it("ignores an old history deletion after a change of account", async () => {
    await openWorkspace();
    const finish = await deleteFromHistory();
    await switchAccounts();
    type("新账号里的内容");
    await finish();
    expect(composer().value).toBe("新账号里的内容");
    expect(button("First chat")).toBeTruthy();
    expect(screen.queryByText("对话已删除")).toBeNull();
    expect(api.streamChat).not.toHaveBeenCalled();
  });

  it("does not reset a saved chat's local-only model to the default service after switching chats", async () => {
    await openWorkspace();
    fireEvent.click(button("选择模型，Test"));
    fireEvent.click(button(/^离线查找/));
    fireEvent.click(button("关闭"));
    type("只在本机找原文");
    fireEvent.click(button("Second chat"));
    await screen.findByText("Second saved answer");
    fireEvent.click(button("First chat"));
    await screen.findByText("First saved answer");
    expect(composer().value).toBe("只在本机找原文");
    expect(button("选择模型，离线查找")).toBeTruthy();
    expect(api.streamChat).not.toHaveBeenCalled();
  });

  it("does not attach a new draft to an old conversation when the initial history arrives late", async () => {
    let resolve!: (items: Awaited<ReturnType<typeof api.getConversations>>) => void;
    vi.mocked(api.getConversations).mockImplementationOnce(() => new Promise(done => {resolve = done;}));
    render(<App />);
    await screen.findByRole("textbox", {name: "输入消息"});
    type("这是一个新问题");
    await act(async () => resolve([{id: "c1", title: "First chat", created_at: "", updated_at: ""}]));
    await screen.findByRole("button", {name: "First chat"});
    expect(composer().value).toBe("这是一个新问题");
    expect(screen.getByRole("heading", {name: "新对话"})).toBeTruthy();
    expect(api.getChatWindow).not.toHaveBeenCalled();
  });

  it("keeps an explicit model choice even before the first keystroke when history is slow", async () => {
    let resolve!: (items: Awaited<ReturnType<typeof api.getConversations>>) => void;
    vi.mocked(api.getConversations).mockImplementationOnce(() => new Promise(done => {resolve = done;}));
    render(<App />);
    fireEvent.click(await screen.findByRole("button", {name: "选择模型，Test"}));
    fireEvent.click(button(/^离线查找/));
    fireEvent.click(button("关闭"));
    await act(async () => resolve([{id: "c1", title: "First chat", created_at: "", updated_at: ""}]));
    await screen.findByRole("button", {name: "First chat"});
    expect(button("选择模型，离线查找")).toBeTruthy();
    expect(api.getChatWindow).not.toHaveBeenCalled();
  });

  it("moves a question to an explicitly chosen scope and never revives a sent draft", async () => {
    vi.mocked(api.streamChat).mockImplementationOnce(async (_text, _chat, receive) => {
      receive({event: "done", data: {conversation_id: "c3", citations: []}});
    });
    await openWorkspace();
    type("独立提问");
    fireEvent.click(button("记忆范围，通用"));
    fireEvent.click(button(/^无记忆/));
    fireEvent.click(button("以此范围开启新对话"));
    expect(composer().value).toBe("独立提问");
    fireEvent.click(button("First chat"));
    await screen.findByText("First saved answer");
    expect(composer().value).toBe("");
    fireEvent.click(button("继续草稿 1"));
    fireEvent.click(button("发送消息"));
    await waitFor(() => expect(screen.queryByRole("button", {name:"停止生成"})).toBeNull());
    expect(api.streamChat).toHaveBeenCalledOnce();
    const [question, chat, , , options] = vi.mocked(api.streamChat).mock.calls[0];
    expect(question).toBe("独立提问");
    expect(chat).toBeNull();
    expect(options?.scope.mode).toBe("none");
    fireEvent.click(button("新对话"));
    expect(composer().value).toBe("");
    expect(screen.queryByRole("button", {name:/继续草稿/})).toBeNull();
  });

  function beginFork(chat = "c1") {
    let finish!: () => void;
    vi.mocked(api.workspaceApi).mockReturnValueOnce(new Promise(resolve => {
      finish = () => resolve({id: "c3", title: "Fork"});
    }));
    fireEvent.click(button("从这里续聊"));
    expect(vi.mocked(api.workspaceApi).mock.calls.at(-1)?.[0]).toBe(`history/${chat}/continue`);
    return () => act(async () => finish());
  }

  it("does not let a delayed fork replace an edit made after the request", async () => {
    await openWorkspace();
    type("早先的草稿");
    const finish = beginFork();
    type("仍在编辑的草稿");
    await finish();
    expect(button("Fork")).toBeTruthy();
    expect(screen.getByRole("heading", {name: "First chat"})).toBeTruthy();
    expect(composer().value).toBe("仍在编辑的草稿");
    fireEvent.click(button("Fork"));
    expect(composer().value).toBe("");
    fireEvent.click(button("First chat"));
    expect(composer().value).toBe("仍在编辑的草稿");
  });

  it("lists a late fork without stealing a new selection or the new chat's text", async () => {
    await openWorkspace();
    const finish = beginFork();
    fireEvent.click(button("Second chat"));
    await screen.findByText("Second saved answer");
    type("另一个对话的草稿");
    await finish();
    expect(button("Fork")).toBeTruthy();
    expect(screen.getByRole("heading", {name: "Second chat"})).toBeTruthy();
    expect(composer().value).toBe("另一个对话的草稿");
  });

  it("opens a fork immediately when the requesting view is still current", async () => {
    await openWorkspace();
    type("只属于原对话");
    const finish = beginFork();
    await finish();
    expect(screen.getByRole("heading", {name: "Fork"})).toBeTruthy();
    expect(composer().value).toBe("");
    fireEvent.click(button("First chat"));
    expect(composer().value).toBe("只属于原对话");
  });

  it("restores a fresh multiline question with its own scope, and a saved chat with its own model", async () => {
    await openWorkspace();
    fireEvent.click(button("新对话"));
    fireEvent.click(button("记忆范围，通用"));
    fireEvent.click(button(/^无记忆/));
    fireEvent.click(button("应用范围"));
    const question = "  未发送的独立问题\n请核对时间  ";
    type(question);
    fireEvent.click(button("First chat"));
    await screen.findByText("First saved answer");
    expect(composer().value).toBe("");
    expect(button("记忆范围，通用")).toBeTruthy();
    expect(document.querySelector(".sidebar")?.textContent).not.toContain("未发送的独立问题");
    expect(JSON.stringify([localStorage, sessionStorage])).not.toContain("未发送的独立问题");

    fireEvent.click(button("选择模型，Test"));
    fireEvent.click(button(/^离线查找/));
    fireEvent.click(button("关闭"));
    type("只在本机找原文");
    fireEvent.click(button("继续草稿 1"));
    expect(composer().value).toBe(question);
    expect(button("记忆范围，无记忆")).toBeTruthy();
    expect(button("选择模型，Test")).toBeTruthy();
    expect(screen.queryByText("First saved answer")).toBeNull();

    fireEvent.click(button("First chat"));
    await screen.findByText("First saved answer");
    expect(composer().value).toBe("只在本机找原文");
    expect(button("记忆范围，通用")).toBeTruthy();
    expect(button("选择模型，离线查找")).toBeTruthy();
    expect(button("继续草稿 1")).toBeTruthy();
    expect(api.streamChat).not.toHaveBeenCalled();
  });

  it("keeps separate new drafts and only discards a selected draft after confirmation", async () => {
    await openWorkspace();
    fireEvent.click(button("新对话"));
    type(" \n ");
    fireEvent.click(button("新对话"));
    expect(screen.queryByRole("button", {name:/继续草稿/})).toBeNull();
    type("第一份");
    fireEvent.click(button("新对话"));
    expect(composer().value).toBe("");
    type("第二份");
    fireEvent.click(button("继续草稿 1"));
    expect(composer().value).toBe("第一份");
    fireEvent.click(button("丢弃草稿 2"));
    expect(document.activeElement).toBe(button("保留草稿 2"));
    fireEvent.keyDown(button("保留草稿 2"), {key: "Escape"});
    fireEvent.click(button("丢弃草稿 2"));
    fireEvent.click(button("保留草稿 2"));
    fireEvent.click(button("丢弃草稿 2"));
    fireEvent.click(button("确认丢弃草稿 2"));
    expect(document.activeElement).toBe(button("新对话"));
    expect(composer().value).toBe("第一份");
    expect(screen.queryByRole("button", {name:/继续草稿/})).toBeNull();
    expect(api.deleteConversation).not.toHaveBeenCalled();
    expect(api.streamChat).not.toHaveBeenCalled();
  });

  it("clears both fresh and saved drafts when changing accounts", async () => {
    await openWorkspace();
    type("原账号已保存的对话内文字");
    fireEvent.click(button("新对话"));
    type("原账号新写的问题");
    fireEvent.click(button("Second chat"));
    await screen.findByText("Second saved answer");
    expect(button("继续草稿 1")).toBeTruthy();
    const finish = beginFork("c2");
    await switchAccounts();
    await finish();
    expect(screen.queryByRole("button", {name:"Fork"})).toBeNull();
    expect(screen.queryByRole("button", {name:/继续草稿/})).toBeNull();
    fireEvent.click(button("Second chat"));
    fireEvent.click(button("First chat"));
    expect(composer().value).toBe("");
  });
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
