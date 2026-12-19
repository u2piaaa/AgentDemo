// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ApiError, clearAuthToken, manageRemoteAccess, setAuthToken } from "../../api";
import { WorkspaceContext, type Workspace } from "../workspace/Workspace";
import { RemoteAccess } from "./RemoteAccess";
import type { RemoteAccessState } from "./remoteAccessApi";

vi.mock("../../api", async original => ({
  ...await original<typeof import("../../api")>(),
  manageRemoteAccess: vi.fn(),
}));
const api = vi.mocked(manageRemoteAccess);
const writeText = vi.fn();
const off: RemoteAccessState = {
  state: "off", connector: "ready", mode: null, url: null, port: null, expires_at: null,
  share_id: null, model_id: null, guests: 0, invite_expires_at: null, message: null,
};
const active: RemoteAccessState = {
  ...off, state: "active", share_id: "share-one", mode: "quick", model_id: "local",
  url: "https://demo.example.org/guest/", expires_at: "2031-01-01T10:15:00Z",
  invite_expires_at: "2031-01-01T10:10:00Z",
};
const installId = "ab".repeat(16);
const installing: RemoteAccessState = {
  ...off, connector: "missing", state: "installing", install_id: installId,
  download: {received: 1_500_000, total: 6_000_000},
};
const code = "fixture-49XF";
const workspace = {
  identity: {username: "owner", linked: false, protected: true, busy: false},
  catalog: {models: [
    {id: "local", name: "本地摘录", host: "", provider: "local"},
    {id: "main", name: "Orchid", host: "model.example.org", provider: "openai"},
  ], default_id: "main"},
} as Workspace;

const button = (name: string) => screen.getByRole("button", {name}) as HTMLButtonElement;
const click = (name: string) => act(async () => {fireEvent.click(button(name));});
const tick = (ms = 5100) => act(() => vi.advanceTimersByTimeAsync(ms));
const panel = (context: Workspace = workspace) =>
  <WorkspaceContext.Provider value={context}><RemoteAccess /></WorkspaceContext.Provider>;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2031-01-01T10:00:00Z"));
  setAuthToken("local.fixture");
  api.mockReset().mockResolvedValue(off);
  writeText.mockReset().mockResolvedValue(undefined);
  vi.stubGlobal("navigator", {...navigator, clipboard: {writeText}});
});
afterEach(() => {
  cleanup();
  clearAuthToken();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

async function openSettings() {
  render(panel());
  await tick(0);
  await click("设置远程访问");
}
function consent() {
  fireEvent.click(screen.getByRole("checkbox", {name: "我已了解访问范围和数据去向"}));
}

it("requires a local identity, even on a page served from loopback", async () => {
  render(panel({...workspace, identity: undefined}));
  await tick();
  expect(screen.queryByRole("region", {name: "远程访问"})).toBeNull();
  expect(api).not.toHaveBeenCalled();
});

it("does not present management controls at a public origin", async () => {
  vi.stubGlobal("location", {protocol: "https:", hostname: "guest.example.org"});
  render(panel());
  await tick();
  expect(screen.queryByRole("region", {name: "远程访问"})).toBeNull();
  expect(api).not.toHaveBeenCalled();
});

it("does not download a connector or select the owner's default external service implicitly", async () => {
  api.mockResolvedValue({...off, connector: "missing"});
  await openSettings();
  expect(document.querySelector(".remote-transport")).toBeNull();
  expect((screen.getByLabelText("访客模型") as HTMLSelectElement).value).toBe("local");
  expect((screen.getByLabelText("访问时长") as HTMLSelectElement).value).toBe("15");
  expect(api.mock.calls.every(([request]) => request.action === "status")).toBe(true);
  api.mockResolvedValueOnce({...installing, download: null});
  await click("下载并校验 cloudflared");
  expect(api.mock.calls.at(-1)?.[0]).toEqual({action: "install", confirmed: true});
  expect(screen.getByText(/正在下载/)).toBeTruthy();
  api.mockResolvedValue(off);
  await tick();
  expect(button("开启远程访问").disabled).toBe(true);
  expect(api.mock.calls.some(([request]) => request.action === "start")).toBe(false);
});

it("lets a manual recheck supersede a pending cached status without starting a provider", async () => {
  api.mockResolvedValue({...off, connector: "missing"});
  await openSettings();
  let finish!: (next: RemoteAccessState) => void;
  api.mockReturnValueOnce(new Promise(resolve => {finish = resolve;})).mockResolvedValue(off);
  await tick();
  const pending = api.mock.calls.at(-1)!;
  expect(pending[0]).toEqual({action: "status"});
  await click("刷新状态");
  expect(pending[1]?.aborted).toBe(true);
  expect(api.mock.calls.at(-1)?.[0]).toEqual({action: "status", refresh: true});
  await act(async () => finish({...off, connector: "missing"}));
  expect(screen.queryByRole("button", {name: "下载并校验 cloudflared"})).toBeNull();
  expect(api.mock.calls.every(([cmd]) => cmd.action === "status")).toBe(true);
});

it("shows preparation, live download size and progress, then cancels without starting access", async () => {
  api.mockResolvedValue({...off, connector: "missing"});
  await openSettings();
  api.mockResolvedValueOnce({...installing, download: null}).mockResolvedValue(installing);
  await click("下载并校验 cloudflared");
  const progress = () => screen.getByRole("progressbar", {name: "连接器下载进度"});
  expect(progress().hasAttribute("value")).toBe(false);
  expect(screen.getByText(/下载有进展.*最长 60 分钟.*随时取消.*手动开启/)).toBeTruthy();
  expect(button("取消下载").disabled).toBe(false);
  await tick(3100);
  expect(progress().getAttribute("value")).toBe("1500000");
  expect(progress().getAttribute("max")).toBe("6000000");
  expect(screen.getByText(/1.5 MB.*6 MB.*25%/)).toBeTruthy();
  api.mockResolvedValue({...off, connector: "missing", message: "下载已取消。"});
  await click("取消下载");
  expect(api.mock.calls.at(-1)?.[0]).toEqual({action: "cancel-install", install_id: installId});
  expect(screen.queryByRole("progressbar")).toBeNull();
  expect(screen.getByText("下载已取消。")).toBeTruthy();
  expect(button("下载并校验 cloudflared").disabled).toBe(false);
  expect(api.mock.calls.some(([command]) => command.action === "start")).toBe(false);
});

it("allows cancelling the same download after leaving settings for longer than ten minutes", async () => {
  api.mockResolvedValue(installing);
  const first = render(panel());
  await tick(0);
  first.unmount();
  await tick(12 * 60 * 1000);
  expect(api).toHaveBeenCalledTimes(1);
  api.mockResolvedValue({...installing, download: {received: 4_500_000, total: 6_000_000}});
  render(panel());
  await tick(0);
  expect(screen.getByText(/4.5 MB.*75%/)).toBeTruthy();
  expect(document.body.textContent).not.toContain(installId);
  api.mockResolvedValue(off);
  await click("取消下载");
  expect(api.mock.calls.map(([command]) => command)).toEqual([
    {action: "status"}, {action: "status"}, {action: "cancel-install", install_id: installId},
  ]);
});

it("keeps the newer download running when a stale cancellation supersedes an in-flight status check", async () => {
  const next = {...installing, install_id: "cd".repeat(16), download: {received: 600_000, total: 6_000_000}};
  api.mockResolvedValue(installing);
  render(panel());
  await tick(0);
  let finish!: (value: RemoteAccessState) => void;
  api.mockReturnValueOnce(new Promise(resolve => {finish = resolve;})).mockResolvedValue(next);
  await tick(3100);
  const stale = api.mock.calls.at(-1)!;
  await click("取消下载");
  expect(stale[1]?.aborted).toBe(true);
  expect(api.mock.calls.at(-1)?.[0]).toEqual({action: "cancel-install", install_id: installId});
  await act(async () => finish(installing));
  await tick(3100);
  expect(screen.getByText("上一轮下载已结束，当前下载仍在继续。").getAttribute("role")).toBe("status");
  expect(screen.getByText(/600 KB.*10%/)).toBeTruthy();
  expect(screen.queryByText(/已取消/)).toBeNull();
  expect(button("取消下载").disabled).toBe(false);
  expect(api.mock.calls.filter(([command]) => command.action === "cancel-install")).toHaveLength(1);
  api.mockResolvedValue({...off, message: "已取消下载。"});
  await click("取消下载");
  expect(api.mock.calls.at(-1)?.[0]).toEqual({action: "cancel-install", install_id: next.install_id});
  expect(screen.queryByText(/上一轮下载/)).toBeNull();
  expect(screen.getByText("已取消下载。")).toBeTruthy();
});

it("does not redirect a press on the old cancel button to a replacement that arrived mid-click", async () => {
  api.mockResolvedValue(installing);
  render(panel());
  await tick(0);
  const old = button("取消下载");
  fireEvent.mouseDown(old);
  const next = {...installing, install_id: "cf".repeat(16)};
  api.mockResolvedValue(next);
  await tick(3100);
  await act(async () => {fireEvent.mouseUp(old); fireEvent.click(old);});
  expect(api.mock.calls.every(([command]) => command.action === "status")).toBe(true);
  api.mockResolvedValue(off);
  await click("取消下载");
  expect(api.mock.calls.at(-1)?.[0]).toEqual({action: "cancel-install", install_id: next.install_id});
});

it("keeps an unverified download distinct from a live share and cancels only its last confirmed id", async () => {
  api.mockResolvedValue(installing);
  render(panel());
  await tick(0);
  api.mockRejectedValueOnce(new TypeError("offline"));
  await tick(3100);
  expect(screen.getByRole("alert").textContent).toContain("暂时无法确认下载进度");
  expect(screen.queryByText(/已开启的访问|正在准备或校验文件|25%/)).toBeNull();
  expect(button("取消下载").disabled).toBe(false);
  api.mockResolvedValue(off);
  await click("取消下载");
  expect(api.mock.calls.at(-1)?.[0]).toEqual({action: "cancel-install", install_id: installId});
  expect(screen.queryByRole("alert")).toBeNull();
});

it("distinguishes a missing initial status from a lost confirmation of an explicit start", async () => {
  api.mockRejectedValueOnce(new TypeError("unreachable"));
  render(panel());
  await tick(0);
  expect(screen.getByRole("alert").textContent).toContain("暂时无法确认远程访问状态");
  expect(screen.queryByText(/已开启的访问|下载进度/)).toBeNull();
  await tick(3100);
  await click("设置远程访问");
  consent();
  api.mockRejectedValueOnce(new TypeError("lost start response"));
  await click("开启远程访问");
  expect(screen.getByRole("alert").textContent).toContain("已开启的访问可能仍在继续");
  expect(api.mock.calls.filter(([command]) => command.action === "start")).toHaveLength(1);
});

it("recovers a lost install response without inferring that a tunnel was started", async () => {
  api.mockResolvedValue({...off, connector: "missing"});
  await openSettings();
  api.mockRejectedValueOnce(new TypeError("lost install response"))
    .mockRejectedValueOnce(new TypeError("offline")).mockResolvedValue(installing);
  await click("下载并校验 cloudflared");
  await tick(3100);
  expect(screen.getByRole("alert").textContent).toContain("暂时无法确认下载进度");
  expect(screen.queryByText(/已开启的访问/)).toBeNull();
  expect(screen.queryByRole("button", {name: "取消下载"})).toBeNull();
  await tick(3100);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(button("取消下载").disabled).toBe(false);
  expect(api.mock.calls.filter(([command]) => command.action !== "status").map(([command]) => command))
    .toEqual([{action: "install", confirmed: true}]);
});

it.each([null, undefined, "wrong"])("refuses to issue an unbound cancellation for %s", async install_id => {
  api.mockResolvedValue({...installing, install_id});
  render(panel());
  await tick(0);
  expect(button("取消下载").disabled).toBe(true);
  await click("取消下载");
  expect(api.mock.calls.every(([command]) => command.action === "status")).toBe(true);
});

it("follows cancellation in another window and does not repeat installation", async () => {
  api.mockResolvedValue(installing);
  render(panel());
  await tick(0);
  expect(button("取消下载")).toBeTruthy();
  api.mockResolvedValue({...off, connector: "missing", message: "下载已取消。"});
  await tick(3100);
  expect(screen.queryByRole("progressbar")).toBeNull();
  expect(screen.queryByRole("button", {name: "取消下载"})).toBeNull();
  expect(screen.getByText("下载已取消。")).toBeTruthy();
  expect(api.mock.calls.every(([command]) => command.action === "status")).toBe(true);
});

it("respects a completed download if the cancel request arrived too late", async () => {
  api.mockResolvedValue(installing);
  render(panel());
  await tick(0);
  api.mockResolvedValue({...off, message: "连接器已安装并通过校验。"});
  await click("取消下载");
  expect(screen.getByText("连接器已安装并通过校验。")).toBeTruthy();
  expect(screen.queryByText(/已取消/)).toBeNull();
  await click("设置远程访问");
  expect(screen.queryByRole("button", {name: "下载并校验 cloudflared"})).toBeNull();
  expect(button("开启远程访问").disabled).toBe(true);
  expect(api.mock.calls.filter(([command]) => command.action === "cancel-install")).toHaveLength(1);
});

it("identifies a public port that browsers will block before accepting a self-managed address", async () => {
  await openSettings();
  fireEvent.click(screen.getByRole("radio", {name: "自管隧道"}));
  const origin = screen.getByLabelText("公开网址");
  fireEvent.change(origin, {target: {value: "https://guest.example.org:10080/"}});
  expect(screen.getByText(/浏览器禁止访问此公开端口/)).toBeTruthy();
  consent();
  expect(button("开启远程访问").disabled).toBe(true);
  fireEvent.change(origin, {target: {value: "https://guest.example.org/"}});
  expect(screen.queryByText(/浏览器禁止访问此公开端口/)).toBeNull();
  expect(button("开启远程访问").disabled).toBe(true);
  consent();
  expect(button("开启远程访问").disabled).toBe(false);
});

it("protects explicit custom routing and revokes consent on a model change", async () => {
  await openSettings();
  fireEvent.click(screen.getByRole("radio", {name: "自管隧道"}));
  const origin = screen.getByLabelText("公开网址");
  const port = screen.getByLabelText("本机转发端口");
  fireEvent.change(origin, {target: {value: "https://guest.example.org/?secret"}});
  fireEvent.change(port, {target: {value: "5173"}});
  expect(button("开启远程访问").disabled).toBe(true);
  fireEvent.change(origin, {target: {value: "https://guest.example.org/"}});
  fireEvent.change(port, {target: {value: "18777"}});
  fireEvent.change(screen.getByLabelText("访问时长"), {target: {value: "60"}});
  expect(screen.getByText("http://127.0.0.1:18777")).toBeTruthy();
  consent();
  expect(button("开启远程访问").disabled).toBe(false);
  fireEvent.change(screen.getByLabelText("访客模型"), {target: {value: "main"}});
  expect(button("开启远程访问").disabled).toBe(true);
  expect(screen.getByText(/额度/).textContent).toContain("model.example.org");
  consent();
  api.mockResolvedValue({...active, mode: "custom", model_id: "main", url: "https://guest.example.org/", port: 18777, code});
  await click("开启远程访问");
  expect(api.mock.calls.at(-1)?.[0]).toEqual({
    action: "start", mode: "custom", origin: "https://guest.example.org", port: 18777,
    minutes: 60, confirmed: true, model_id: "main",
  });
  expect(screen.getByText("http://127.0.0.1:18777")).toBeTruthy();
  expect(screen.getByText(/公共域名|公网连通性/)).toBeTruthy();
  expect(screen.getByText(/临时域名.*重新开启/)).toBeTruthy();
  expect(screen.getByText(/另行停止外部转发/)).toBeTruthy();
  expect(screen.queryByText(/Cloudflare/)).toBeNull();
});

it("requires a new decision if a service changes model under the same ID or settings are reverted", async () => {
  const view = render(panel());
  await tick(0);
  await click("设置远程访问");
  fireEvent.change(screen.getByLabelText("访客模型"), {target: {value: "main"}});
  consent();
  expect(button("开启远程访问").disabled).toBe(false);
  const catalog = workspace.catalog!;
  const changed = catalog.models.map(m => m.id === "main" ? {...m, name: "Cedar"} : m);
  view.rerender(panel({...workspace, catalog: {...catalog, models: changed}}));
  expect(button("开启远程访问").disabled).toBe(true);
  view.rerender(panel());
  expect(button("开启远程访问").disabled).toBe(true);
  consent();
  fireEvent.change(screen.getByLabelText("访问时长"), {target: {value: "480"}});
  fireEvent.change(screen.getByLabelText("访问时长"), {target: {value: "15"}});
  expect(button("开启远程访问").disabled).toBe(true);
});

it.each(["auto", "http2"] as const)("drops the unused invitation after rate limiting in %s mode without retrying", async transport => {
  await openSettings();
  if (transport === "http2") fireEvent.change(transportControl(), {target: {value: transport}});
  consent();
  api.mockResolvedValueOnce({...active, state: "starting", transport, url: null, code})
    .mockResolvedValue({...off, state: "error", message: "Cloudflare 暂时限制申请临时地址（429）。"});
  await click("开启远程访问");
  await tick();
  expect(screen.getByRole("alert").textContent).toContain("429");
  expect(screen.queryByRole("button", {name: "复制安全码"})).toBeNull();
  expect(screen.queryByRole("button", {name: "关闭远程访问"})).toBeNull();
  expect(document.body.textContent).not.toContain(code);
  await tick(60000);
  expect(api.mock.calls.filter(([c]) => c.action === "start")).toHaveLength(1);
  await click("设置远程访问");
  expect(transportControl().value).toBe("auto");
  expect(button("开启远程访问").disabled).toBe(true);
  fireEvent.click(screen.getByRole("radio", {name: "自管隧道"}));
  fireEvent.change(screen.getByLabelText("公开网址"), {target: {value: "https://guest.example.org"}});
  expect(button("开启远程访问").disabled).toBe(true);
  consent();
  expect(button("开启远程访问").disabled).toBe(false);
});

it("shows a rejected configuration without misreporting a connection outage", async () => {
  await openSettings();
  consent();
  api.mockRejectedValueOnce(new ApiError(400, "选择的模型已不可用，请刷新设置。"));
  await click("开启远程访问");
  expect(screen.getByText(/选择的模型已不可用/)).toBeTruthy();
  expect(screen.queryByText(/可能仍在继续/)).toBeNull();
  expect(button("开启远程访问").disabled).toBe(false);
  await click("刷新状态");
  expect(api.mock.calls.at(-1)?.[0]).toEqual({action: "status", refresh: true});
  expect(screen.queryByRole("alert")).toBeNull();
});

it.each(["unverified", "unsupported", "storage"] as const)(
  "avoids offering automatic replacement when the connector status is %s", async connector => {
    api.mockResolvedValue({...off, connector});
    await openSettings();
    expect(screen.queryByRole("button", {name: "下载并校验 cloudflared"})).toBeNull();
    expect(button("开启远程访问").disabled).toBe(true);
    fireEvent.click(screen.getByRole("radio", {name: "自管隧道"}));
    fireEvent.change(screen.getByLabelText("公开网址"), {target: {value: "https://guest.example.org"}});
    consent();
    expect(button("开启远程访问").disabled).toBe(false);
    expect(api.mock.calls.every(([request]) => request.action === "status")).toBe(true);
  }
);

it("retains an invite through startup, copies code and address separately, and removes redeemed codes", async () => {
  await openSettings();
  consent();
  api.mockResolvedValueOnce({...active, state: "starting", url: null, code}).mockResolvedValue(active);
  await click("开启远程访问");
  expect(api.mock.calls.at(-1)?.[0]).toEqual({
    action: "start", mode: "quick", minutes: 15, confirmed: true, model_id: "local",
  });
  expect(button("关闭远程访问").disabled).toBe(false);
  await tick();
  expect(document.body.textContent).not.toContain(code);
  expect(screen.getByText(/临时地址.*几分钟/)).toBeTruthy();
  expect(screen.getByText(/看到「进入访客空间」后再.*安全码/)).toBeTruthy();
  expect(screen.getByText(/安全码过期.*换一个安全码/)).toBeTruthy();
  expect(screen.queryByText(/另行停止外部转发/)).toBeNull();
  await click("复制访客地址");
  await click("复制安全码");
  expect(writeText.mock.calls).toEqual([[active.url], [code]]);
  expect(JSON.stringify([location.href, sessionStorage, localStorage])).not.toContain(code);
  await click("显示安全码");
  expect(screen.getByText(code)).toBeTruthy();
  api.mockResolvedValue({...active, guests: 1, invite_expires_at: null});
  await tick();
  expect(document.body.textContent).not.toContain(code);
  expect(screen.queryByRole("button", {name: "复制安全码"})).toBeNull();
  api.mockResolvedValueOnce({...active, guests: 1, code: "new-code"});
  await click("换一个安全码");
  expect(api.mock.calls.at(-1)?.[0]).toEqual({action: "invite", share_id: active.share_id});
  await click("复制安全码");
  expect(writeText).toHaveBeenLastCalledWith("new-code");
  api.mockResolvedValue(off);
  await click("关闭远程访问");
  expect(api.mock.calls.at(-1)?.[0]).toEqual({action: "stop", share_id: active.share_id});
  expect(screen.queryByRole("button", {name: "复制安全码"})).toBeNull();
  expect(document.body.textContent).not.toContain(active.url);
});

async function start() {
  await openSettings();
  consent();
  api.mockResolvedValueOnce({...active, code}).mockResolvedValue(active);
  await click("开启远程访问");
}

it("forgets a code if another window rotates it, stops, or replaces the share", async () => {
  await start();
  await click("显示安全码");
  api.mockResolvedValue({...active, invite_expires_at: "2031-01-01T10:11:00Z"});
  await tick();
  expect(document.body.textContent).not.toContain(code);
  expect(screen.queryByRole("button", {name: "复制安全码"})).toBeNull();
  api.mockResolvedValueOnce({...active, code: "second-code"});
  await click("换一个安全码");
  await click("显示安全码");
  api.mockResolvedValue({...active, share_id: "different", guests: 5});
  await tick();
  expect(document.body.textContent).not.toContain("second-code");
  expect(button("换一个安全码").disabled).toBe(true);
  api.mockResolvedValue(off);
  await tick();
  expect(screen.queryByRole("button", {name: "关闭远程访问"})).toBeNull();
});

it("hides expired secrets and the public address even before the next poll", async () => {
  await openSettings();
  consent();
  const soon = {...active, invite_expires_at: "2031-01-01T10:00:00.350Z", expires_at: "2031-01-01T10:00:01.500Z"};
  api.mockResolvedValueOnce({...soon, code}).mockResolvedValue(soon);
  await click("开启远程访问");
  await click("显示安全码");
  await tick(400);
  expect(document.body.textContent).not.toContain(code);
  expect(screen.queryByRole("button", {name: "复制安全码"})).toBeNull();
  expect(button("换一个安全码").disabled).toBe(false);
  await tick(1110);
  expect(document.body.textContent).not.toContain(active.url);
  expect(screen.queryByRole("button", {name: "换一个安全码"})).toBeNull();
  expect(screen.getByText(/已到期/)).toBeTruthy();
});

it("keeps stop available during a late poll and ignores the stale response", async () => {
  await start();
  let finish!: (value: RemoteAccessState) => void;
  api.mockImplementationOnce(() => new Promise(resolve => {finish = resolve;})).mockResolvedValue(off);
  await tick(3100);
  const [, signal] = api.mock.calls.at(-1)!;
  await click("关闭远程访问");
  expect(signal?.aborted).toBe(true);
  await act(async () => finish(active));
  expect(screen.queryByRole("button", {name: "关闭远程访问"})).toBeNull();
  expect(document.body.textContent).not.toContain(active.url);
});

it("can stop during a slow invitation change and never reveals its late result", async () => {
  await start();
  let finish!: (value: RemoteAccessState) => void;
  api.mockImplementationOnce(() => new Promise(resolve => {finish = resolve;})).mockResolvedValue(off);
  await click("换一个安全码");
  expect(screen.queryByRole("button", {name: "复制安全码"})).toBeNull();
  expect(button("关闭远程访问").disabled).toBe(false);
  await click("关闭远程访问");
  await act(async () => finish({...active, code: "late-code"}));
  expect(screen.queryByRole("button", {name: "复制安全码"})).toBeNull();
  expect(api.mock.calls.at(-1)?.[0]).toEqual({action: "stop", share_id: active.share_id});
});

it("does not claim a failed stop succeeded and reconciles a different share without replaying stop", async () => {
  await start();
  api.mockRejectedValueOnce(new ApiError(409, "访客入口已变更，请刷新。"))
    .mockResolvedValue({...active, share_id: "next"});
  await click("关闭远程访问");
  expect(screen.getByText(/访客入口已变更/)).toBeTruthy();
  expect(screen.queryByRole("button", {name: "复制安全码"})).toBeNull();
  await click("刷新状态");
  expect(screen.queryByText(/访客入口已变更/)).toBeNull();
  expect(api.mock.calls.filter(([command]) => command.action === "stop")).toHaveLength(1);
  await click("关闭远程访问");
  expect(api.mock.calls.at(-1)?.[0]).toEqual({action: "stop", share_id: "next"});
});

it("conceals credentials on disconnect and clears the warning on recovery", async () => {
  await start();
  api.mockRejectedValueOnce(new TypeError("no connection"));
  await click("刷新状态");
  expect(screen.getByText(/可能仍在继续/)).toBeTruthy();
  expect(document.body.textContent).not.toContain(active.url);
  expect(button("关闭远程访问").disabled).toBe(false);
  await tick();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(button("复制安全码")).toBeTruthy();
});

it("reports the local status failure and recovers automatically without exposing old credentials", async () => {
  await start();
  api.mockRejectedValueOnce(new ApiError(429, "请求过于频繁，请稍后重试。"));
  await tick(3100);
  expect(screen.getByRole("alert").textContent).toContain("请求过于频繁");
  expect(document.body.textContent).not.toContain(active.url);
  api.mockResolvedValue({...off, state: "error", message: "隧道已断开，本次访问已结束。"});
  await tick(3100);
  expect(screen.queryByText(/请求过于频繁/)).toBeNull();
  expect(screen.getByText(/隧道已断开/)).toBeTruthy();
  expect(screen.queryByRole("button", {name: "复制安全码"})).toBeNull();
  expect(button("设置远程访问")).toBeTruthy();
});

it("keeps a hidden code private when clipboard access is unavailable", async () => {
  await start();
  writeText.mockRejectedValueOnce(new Error("denied"));
  await click("复制安全码");
  expect(screen.getByText(/复制未完成/)).toBeTruthy();
  expect(document.body.textContent).not.toContain(code);
  await click("显示安全码");
  expect(screen.getByText(code)).toBeTruthy();
});

it("clears local credentials when the viewer leaves or reopens settings", async () => {
  await start();
  await click("显示安全码");
  cleanup();
  const view = render(panel());
  await tick(0);
  expect(document.body.textContent).not.toContain(code);
  expect(screen.queryByRole("button", {name: "复制安全码"})).toBeNull();
  expect(button("换一个安全码")).toBeTruthy();
  view.rerender(panel({...workspace, identity: undefined}));
  const count = api.mock.calls.length;
  await tick(20000);
  expect(api).toHaveBeenCalledTimes(count);
});

it("forgets a rotated invite even if both expire when the visit ends", async () => {
  const lastMinutes = {...active, invite_expires_at: active.expires_at, invite_id: "old"};
  await openSettings();
  consent();
  api.mockResolvedValueOnce({...lastMinutes, code}).mockResolvedValue(lastMinutes);
  await click("开启远程访问");
  await click("显示安全码");
  await tick();
  expect(screen.getByText(code)).toBeTruthy();
  api.mockResolvedValue({...lastMinutes, invite_id: "replacement"});
  await tick();
  expect(document.body.textContent).not.toContain(code);
  expect(screen.queryByRole("button", {name: "复制安全码"})).toBeNull();
});

it("recovers the stop button when an idle status check predates a start in another window", async () => {
  let finish!: (state: RemoteAccessState) => void;
  api.mockReturnValueOnce(new Promise(resolve => {finish = resolve;})).mockResolvedValue(active);
  const remote = {activity: "off", report: vi.fn(), focus: false, setFocus: vi.fn()} as const;
  const identity = {...workspace.identity!, remote};
  const view = render(panel({...workspace, identity}));
  view.rerender(panel({...workspace, identity: {...identity, remote: {...remote, activity: "active"}}}));
  await act(async () => {finish(off);});
  await tick(3100);
  expect(screen.queryByRole("button", {name: "关闭远程访问"})).toBeTruthy();
  expect(api.mock.calls.every(([cmd]) => cmd.action === "status")).toBe(true);
});

function transportControl() {
  const details = document.querySelector<HTMLDetailsElement>(".remote-transport");
  expect(details).toBeTruthy();
  expect(details!.open).toBe(false);
  expect(details!.querySelector("summary")?.textContent).toContain("自动");
  fireEvent.click(details!.querySelector("summary")!);
  return screen.getByRole("combobox", {name: "连接方式"}) as HTMLSelectElement;
}

it("makes TCP an explicit temporary choice and shows the confirmed method during startup and sharing", async () => {
  await openSettings();
  const transport = transportControl();
  expect(transport.value).toBe("auto");
  expect(screen.getByText(/UDP.*TCP.*7844/).textContent).toContain("429");
  consent();
  fireEvent.change(transport, {target: {value: "http2"}});
  expect(screen.getByRole<HTMLInputElement>("checkbox").checked).toBe(false);
  expect(button("开启远程访问").disabled).toBe(true);
  expect(api.mock.calls.every(([cmd]) => cmd.action === "status")).toBe(true);
  consent();
  const tcp = {...active, transport: "http2"} as const;
  api.mockResolvedValueOnce({...tcp, state: "starting", url: null, code}).mockResolvedValue(tcp);
  await click("开启远程访问");
  expect(api.mock.calls.at(-1)?.[0]).toStrictEqual({
    action: "start", mode: "quick", minutes: 15, confirmed: true, model_id: "local", transport: "http2",
  });
  expect(screen.getByText("连接方式 · 仅 TCP（HTTP/2）")).toBeTruthy();
  await tick();
  expect(screen.getByText("已开启")).toBeTruthy();
  expect(screen.getByText("连接方式 · 仅 TCP（HTTP/2）")).toBeTruthy();
  expect(JSON.stringify([location.href, localStorage, sessionStorage])).not.toContain("http2");
  api.mockResolvedValue(off);
  await click("关闭远程访问");
  await click("设置远程访问");
  expect(transportControl().value).toBe("auto");
  expect(button("开启远程访问").disabled).toBe(true);
  expect(api.mock.calls.filter(([cmd]) => cmd.action === "start")).toHaveLength(1);
});

it("revokes consent again when switching back to automatic and omits the option for older connectors", async () => {
  await openSettings();
  const transport = transportControl();
  fireEvent.change(transport, {target: {value: "http2"}});
  consent();
  fireEvent.change(transport, {target: {value: "auto"}});
  expect(button("开启远程访问").disabled).toBe(true);
  consent();
  api.mockResolvedValue(active);
  await click("开启远程访问");
  expect(api.mock.calls.at(-1)?.[0]).not.toHaveProperty("transport");
  expect(screen.getByText("连接方式 · 自动")).toBeTruthy();
});

it("never sends a quick tunnel transport when switching to a custom origin", async () => {
  await openSettings();
  fireEvent.change(transportControl(), {target: {value: "http2"}});
  consent();
  fireEvent.click(screen.getByRole("radio", {name: "自管隧道"}));
  expect(screen.queryByLabelText("连接方式")).toBeNull();
  fireEvent.change(screen.getByLabelText("公开网址"), {target: {value: "https://visit.example.test"}});
  expect(button("开启远程访问").disabled).toBe(true);
  consent();
  api.mockResolvedValue({...active, mode: "custom", port: 17837, url: "https://visit.example.test"});
  await click("开启远程访问");
  expect(api.mock.calls.at(-1)?.[0]).toStrictEqual({
    action: "start", mode: "custom", minutes: 15, confirmed: true, model_id: "local",
    origin: "https://visit.example.test", port: 17837,
  });
  expect(screen.queryByText(/连接方式/)).toBeNull();
});

const alternative = () => screen.getByRole<HTMLInputElement>("radio", {name: "localhost.run 临时地址"});
const tunnl = () => screen.getByRole<HTMLInputElement>("radio", {name: "tunnl.gg 临时地址"});
const cloudflare = () => screen.getByRole<HTMLInputElement>("radio", {name: "Cloudflare 临时地址"});
const readySSH = {...off, openssh: "ready"} as const;

it("offers localhost.run after Cloudflare 429 only on request and with fresh consent", async () => {
  api.mockResolvedValue(readySSH);
  await openSettings();
  expect(cloudflare().checked).toBe(true);
  expect(alternative().checked).toBe(false);
  consent();
  api.mockResolvedValue({...readySSH, state: "error", message: "Cloudflare 暂时限制申请临时地址（429）。"});
  await click("开启远程访问");
  await tick(60000);
  expect(screen.queryByRole("radio")).toBeNull();
  expect(button("改用 tunnl.gg")).toBeTruthy();
  await click("改用 localhost.run");
  expect(alternative().checked).toBe(true);
  expect(document.activeElement).toBe(alternative());
  expect(screen.getByRole<HTMLInputElement>("checkbox").checked).toBe(false);
  expect(button("开启远程访问").disabled).toBe(true);
  expect(screen.getByText(/Windows.*OpenSSH.*独立访客入口/)).toBeTruthy();
  expect(screen.getByText(/localhost\.run.*安全码.*会话 Cookie.*提交内容.*保留日志/)).toBeTruthy();
  expect(screen.queryByRole("link")).toBeNull();
  await tick();
  expect(api.mock.calls.filter(([command]) => command.action !== "status")).toHaveLength(1);
  consent();
  const ssh = {...active, mode: "localhost_run", openssh: "ready", url: "https://generated.example.test"} as const;
  api.mockResolvedValueOnce({...ssh, state: "starting", url: null, code}).mockResolvedValue(ssh);
  await click("开启远程访问");
  expect(api.mock.calls.at(-1)?.[0]).toStrictEqual({
    action: "start", mode: "localhost_run", minutes: 15, model_id: "local", confirmed: true,
  });
  expect(screen.getByText("连接方式 · localhost.run（OpenSSH）")).toBeTruthy();
  expect(screen.queryByRole("button", {name: "复制安全码"})).toBeNull();
  await tick();
  expect(screen.getByText("连接方式 · localhost.run（OpenSSH）")).toBeTruthy();
  expect(screen.getByText(ssh.url)).toBeTruthy();
  expect(screen.getByText(/localhost\.run.*安全码.*会话 Cookie.*提交内容.*保留日志/)).toBeTruthy();
  expect(screen.queryByText(/Cloudflare|另行停止外部转发/)).toBeNull();
  await click("复制安全码");
  expect(writeText).toHaveBeenLastCalledWith(code);
  api.mockResolvedValue(readySSH);
  await click("关闭远程访问");
  await click("设置远程访问");
  expect(cloudflare().checked).toBe(true);
  expect(button("开启远程访问").disabled).toBe(true);
  expect(JSON.stringify([location.href, localStorage, sessionStorage])).not.toContain("localhost_run");
});

it("offers tunnl.gg by issue code, discloses both relays and never transfers consent between SSH services", async () => {
  api.mockResolvedValue({...readySSH, state: "error", issue: "quick_rate_limit", message: "当前线路限制新申请。"});
  render(panel());
  await tick(0);
  expect(button("改用 localhost.run")).toBeTruthy();
  await click("改用 tunnl.gg");
  expect(document.activeElement).toBe(tunnl());
  expect(tunnl().checked).toBe(true);
  expect(button("开启远程访问").disabled).toBe(true);
  const disclosure = /tunnl\.gg.*Cloudflare.*安全码.*会话 Cookie.*提交内容.*警告页.*域名.*邀请来源/;
  expect(screen.getByRole("checkbox", {description: disclosure})).toBeTruthy();
  expect(screen.queryByRole("link")).toBeNull();
  consent();
  fireEvent.click(alternative());
  expect(screen.getByRole<HTMLInputElement>("checkbox").checked).toBe(false);
  expect(screen.queryByText(disclosure)).toBeNull();
  consent();
  fireEvent.click(tunnl());
  expect(screen.getByRole<HTMLInputElement>("checkbox").checked).toBe(false);
  expect(button("开启远程访问").disabled).toBe(true);
  expect(api.mock.calls.every(([command]) => command.action === "status")).toBe(true);
  const share = {...active, mode: "tunnl_gg", openssh: "ready", transport: null, url: "https://shared.example.test"} as const;
  api.mockResolvedValueOnce({...share, state: "starting", url: null, code}).mockResolvedValue(share);
  consent();
  await click("开启远程访问");
  expect(api.mock.calls.at(-1)?.[0]).toStrictEqual({
    action: "start", mode: "tunnl_gg", minutes: 15, confirmed: true, model_id: "local",
  });
  expect(screen.getByText("连接方式 · tunnl.gg（OpenSSH）")).toBeTruthy();
  expect(screen.queryByText("已开启")).toBeNull();
  expect(screen.queryByRole("button", {name: "复制安全码"})).toBeNull();
  await tick();
  expect(screen.getByText("已开启")).toBeTruthy();
  expect(screen.getByText(disclosure)).toBeTruthy();
  expect(screen.getByText(share.url)).toBeTruthy();
  expect(screen.queryByText(/localhost\.run|另行停止外部转发/)).toBeNull();
  await click("复制安全码");
  expect(writeText).toHaveBeenLastCalledWith(code);
  api.mockResolvedValue(readySSH);
  await click("关闭远程访问");
  await click("设置远程访问");
  expect(cloudflare().checked).toBe(true);
  expect(button("开启远程访问").disabled).toBe(true);
  expect(JSON.stringify([location.href, localStorage, sessionStorage])).not.toContain("tunnl_gg");
});

it.each([null, "ssh_timeout"])("does not confuse a different issue (%s) with a quick rate limit", async issue => {
  api.mockResolvedValue({...readySSH, state: "error", issue, message: "另一条线路经 Cloudflare 转发时出现 429。"});
  render(panel());
  await tick();
  expect(screen.queryByRole("button", {name: /改用/})).toBeNull();
  expect(api.mock.calls.every(([command]) => command.action === "status")).toBe(true);
});

it.each([
  [undefined, /未能确认.*OpenSSH/],
  ["missing", /可选功能.*OpenSSH 客户端/],
  ["unsupported", /不支持.*OpenSSH/],
  ["unverified", /OpenSSH.*未通过校验/],
] as const)("blocks the alternative when OpenSSH is %s without downloading a connector", async (openssh, reason) => {
  api.mockResolvedValue({...off, connector: "missing", openssh});
  await openSettings();
  for (const select of [alternative, tunnl]) {
    fireEvent.click(select());
    expect(screen.getByText(reason)).toBeTruthy();
    expect(screen.queryByRole("button", {name: "下载并校验 cloudflared"})).toBeNull();
    expect(screen.getByRole<HTMLInputElement>("checkbox").disabled).toBe(true);
    expect(button("开启远程访问").disabled).toBe(true);
  }
  api.mockResolvedValue({...readySSH, connector: "missing"});
  await tick();
  expect(button("开启远程访问").disabled).toBe(true);
  consent();
  expect(button("开启远程访问").disabled).toBe(false);
  expect(api.mock.calls.every(([command]) => command.action === "status")).toBe(true);
});

const sshChoices = [["localhost_run", alternative], ["tunnl_gg", tunnl]] as const;

it.each(sshChoices)("never passes a port, domain, TCP setting or previous consent to %s", async (mode, select) => {
  api.mockResolvedValue(readySSH);
  await openSettings();
  fireEvent.change(transportControl(), {target: {value: "http2"}});
  consent();
  fireEvent.click(select());
  expect(button("开启远程访问").disabled).toBe(true);
  consent();
  fireEvent.click(screen.getByRole("radio", {name: "自管隧道"}));
  fireEvent.change(screen.getByLabelText("公开网址"), {target: {value: "https://visit.example.test"}});
  fireEvent.change(screen.getByLabelText("访问时长"), {target: {value: "60"}});
  consent();
  fireEvent.click(select());
  expect(screen.queryByLabelText("连接方式")).toBeNull();
  expect(screen.queryByLabelText("公开网址")).toBeNull();
  expect(button("开启远程访问").disabled).toBe(true);
  consent();
  api.mockResolvedValue({...readySSH, openssh: "unverified"});
  await tick();
  api.mockResolvedValue(readySSH);
  await tick();
  expect(button("开启远程访问").disabled).toBe(true);
  consent();
  api.mockRejectedValueOnce(new ApiError(400, "请刷新后重试。"));
  await click("开启远程访问");
  expect(api.mock.calls.at(-1)?.[0]).toStrictEqual({
    action: "start", mode, minutes: 60, model_id: "local", confirmed: true,
  });
  expect(button("开启远程访问").disabled).toBe(true);
  await tick(30000);
  expect(api.mock.calls.filter(([command]) => command.action !== "status")).toHaveLength(1);
});

it.each(sshChoices)("drops a disconnected %s invitation without reopening it or switching providers", async (mode, select) => {
  api.mockResolvedValue({...readySSH, connector: "missing"});
  await openSettings();
  fireEvent.click(select());
  consent();
  api.mockResolvedValueOnce({...active, mode, connector: "missing", openssh: "ready", code})
    .mockResolvedValue({...readySSH, connector: "missing", state: "error", message: "隧道已断开，本次访问已结束。"});
  await click("开启远程访问");
  await click("显示安全码");
  expect(screen.getByText(code)).toBeTruthy();
  await tick();
  expect(screen.getByRole("alert").textContent).toContain("隧道已断开");
  expect(document.body.textContent).not.toContain(code);
  expect(screen.queryByRole("button", {name: "改用 localhost.run"})).toBeNull();
  expect(screen.queryByRole("button", {name: "改用 tunnl.gg"})).toBeNull();
  expect(screen.queryByText("已开启")).toBeNull();
  expect(screen.queryByRole("button", {name: "复制安全码"})).toBeNull();
  await tick(60000);
  await click("设置远程访问");
  expect(cloudflare().checked).toBe(true);
  fireEvent.click(select());
  expect(button("开启远程访问").disabled).toBe(true);
  expect(api.mock.calls.filter(([command]) => command.action !== "status")).toHaveLength(1);
});
