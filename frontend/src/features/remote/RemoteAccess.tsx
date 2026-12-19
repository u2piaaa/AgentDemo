import { Check, ChevronDown, Copy, Eye, EyeOff, Globe2, LoaderCircle, RefreshCw, Square } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { onDevice } from "../workspace/LocalAccess";
import { useWorkspace } from "../workspace/Workspace";
import { ForwardTarget, ModelDestination, RemoteSetup, sshServices, transportLabels } from "./RemoteSetup";
import { isSshMode, sshModes, validInstallId, type RemoteAccessState, type RemoteCommand, type RemoteMode } from "./remoteAccessApi";
import { hasExpired, useRemoteAccess } from "./useRemoteAccess";
import "./remoteAccess.css";

const labels = {
  off: "已关闭", installing: "正在下载并校验连接器…", starting: "正在建立连接…",
  active: "已开启", error: "连接异常",
};

function time(value: string) {
  return new Date(value).toLocaleString("zh-CN", {
    month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false,
  });
}

function size(bytes: number) {
  if (bytes < 1000) return bytes + " B";
  const [scale, unit] = bytes >= 1_000_000 ? [1_000_000, " MB"] as const : [1000, " KB"] as const;
  return Number((bytes / scale).toFixed(1)) + unit;
}

function ConnectorProgress({download, unverified, cancelling, cancel}: {
  download: RemoteAccessState["download"];
  unverified: boolean;
  cancelling: boolean;
  cancel?: () => void;
}) {
  // Preparation and verification have no byte counts. Keep cancellation
  // available in both phases without displaying a made-up percentage.
  const progress = !unverified && download && Number.isSafeInteger(download.total) && download.total > 0 &&
    Number.isSafeInteger(download.received) && download.received >= 0 && download.received <= download.total
    ? download : null;
  const detail = progress
    ? size(progress.received) + " / " + size(progress.total) + " · " +
      Math.floor(progress.received / progress.total * 100) + "%"
    : unverified ? "正在重新检查下载状态…" : "正在准备或校验文件…";
  return <div className="remote-download">
    <div>
      <strong>{detail}</strong>
      <progress aria-label="连接器下载进度" aria-valuetext={detail} value={progress?.received} max={progress?.total}/>
      <small>下载有进展时会延长等待，最长 60 分钟。可随时取消，完成后请手动开启访问。</small>
    </div>
    <button className="secondary-action" type="button" onClick={cancel} disabled={cancelling || !cancel}>
      <Square size={14} aria-hidden="true"/>{cancelling ? "正在取消…" : "取消下载"}
    </button>
  </div>;
}

function ShareDetails({status, busy, submit}: {
  status: RemoteAccessState;
  busy: boolean;
  submit: (command: RemoteCommand) => void;
}) {
  const {catalog} = useWorkspace();
  const [visible, setVisible] = useState(false);
  const [notice, setNotice] = useState("");
  const {url, code, invite_expires_at: invitation} = status;
  const expires = invitation && status.expires_at && Date.parse(invitation) > Date.parse(status.expires_at)
    ? status.expires_at : invitation;
  useEffect(() => {
    function conceal() {
      if (document.hidden) setVisible(false);
    }
    document.addEventListener("visibilitychange", conceal);
    return () => document.removeEventListener("visibilitychange", conceal);
  }, []);
  async function copy(kind: "访客地址" | "安全码", value: string) {
    if (hasExpired(status.expires_at) || (kind === "安全码" && hasExpired(expires))) return;
    try {
      await navigator.clipboard.writeText(value);
      setNotice("已复制" + kind);
    } catch {
      setNotice(kind === "安全码" && !visible
        ? "复制未完成。请在周围安全时显示安全码，再手动复制。"
        : "复制未完成，请选中" + kind + "手动复制。");
    }
  }
  return <div className="remote-sharing">
    {status.mode === "custom" ? <>
      <p>本机访客入口已监听，请检查公网连通性。临时域名变更后，请关闭本次分享，填入新网址并重新开启。</p>
      {status.port && <ForwardTarget port={String(status.port)} />}
      <p>分享结束时，请另行停止外部转发。</p>
    </> : <p>{isSshMode(status.mode) ? sshServices[status.mode].notice : "访客数据会经过 Cloudflare。"}
      临时地址可能需要几分钟才生效。请先发地址，等访客核对网址并看到「进入访客空间」后再发安全码。安全码过期时，点「换一个安全码」即可。</p>}
    <ModelDestination model={catalog?.models.find(model => model.id === status.model_id)} local={status.model_id === "local"} />
    {url && <div className="remote-item">
      <strong>访客地址</strong>
      <code dir="ltr">{url}</code>
      <button type="button" className="secondary-action" onClick={() => void copy("访客地址", url)}>
        <Copy size={15} aria-hidden="true" />复制访客地址
      </button>
    </div>}
    <div className="remote-item">
      <strong>安全码</strong>
      {code ? <>
        <code dir="ltr">{visible ? code : "•••• ••••"}</code>
        <div className="remote-actions">
          <button type="button" className="secondary-action" onClick={() => setVisible(!visible)}>
            {visible ? <EyeOff size={15} aria-hidden="true"/> : <Eye size={15} aria-hidden="true"/>}
            {visible ? "隐藏安全码" : "显示安全码"}
          </button>
          <button type="button" className="secondary-action" onClick={() => void copy("安全码", code)}>
            <Copy size={15} aria-hidden="true"/>复制安全码
          </button>
        </div>
      </> : <span>{status.guests >= 5 ? "已达到 5 位访客上限。" : "本窗口没有可用的安全码，可换一个新码。"}</span>}
    </div>
    <div className="remote-copy-feedback" role="status">{notice}</div>
    {code && expires && <p>请将地址和安全码分开发给访客。每个码限一台浏览器使用，10 分钟内有效，最晚于
      <time dateTime={expires}> {time(expires)} </time>失效。离开设置后不再显示原码，已发出的码在有效期内仍可使用。</p>}
    <div className="remote-invite">
      <button type="button" className="secondary-action" disabled={busy || status.guests >= 5}
        onClick={() => status.share_id && submit({action: "invite", share_id: status.share_id})}>
        <RefreshCw size={15} aria-hidden="true" />换一个安全码
      </button>
      <small>换码使未使用的旧码失效，已连接的访客不受影响。</small>
    </div>
  </div>;
}

function Manager() {
  const {identity, catalog} = useWorkspace();
  const remote = identity?.remote;
  const [continuedDownload, setContinuedDownload] = useState<string>();
  const [setupMode, setSetupMode] = useState<RemoteMode | null>(null);
  const expanded = setupMode !== null;
  const sharing = remote?.activity === "active" || remote?.activity === "starting";
  const {status, now, run, pending, checkError, error} = useRemoteAccess(expanded || sharing, remote?.report);
  const unverified = !!checkError;
  const title = useRef<HTMLHeadingElement>(null);
  const id = useId();
  const state = status?.state;
  const installId = status?.install_id;
  const downloading = state === "installing" || checkError?.action === "install" || checkError?.action === "cancel-install";
  const checkWarning = sharing || status?.share_id || checkError?.action === "start"
    ? "暂时无法确认入口状态，已开启的访问可能仍在继续。"
    : downloading ? "暂时无法确认下载进度。" : "暂时无法确认远程访问状态。";
  const observed = useRef(remote?.activity);
  useEffect(() => {
    if (status?.share_id) setSetupMode(null);
  }, [status?.share_id]);
  useEffect(() => {
    if (!remote?.focus) return;
    title.current?.focus({preventScroll: true});
    title.current?.closest("section")?.scrollIntoView?.({block: "start"});
    remote.setFocus(false);
  }, [remote?.focus]);
  useEffect(() => {
    // A different window can start sharing while this settings panel is idle.
    const activity = remote?.activity;
    if (activity !== observed.current && activity !== state) void run({action: "status"}, true);
    observed.current = activity;
  }, [remote?.activity, state, run]);
  const expires = status?.expires_at;
  const expired = !!status?.share_id && hasExpired(expires ?? null, now);
  const managing = pending !== null && pending !== "status";
  const busy = managing || !!identity?.busy;
  const processing = state === "installing" || state === "starting" || managing || !status;
  const summary = unverified ? "状态待核对" : expired ? "已到期，正在核对" :
    state ? labels[state] : "正在读取状态…";
  const canConfigure = status && !status.share_id && (state === "off" || state === "error");
  const rateLimited = status?.state === "error" && (status.issue === undefined
    ? status.message?.includes("429") && status.message.includes("Cloudflare")
    : status.issue === "quick_rate_limit");
  function showSetup(mode: RemoteMode | null) {
    setSetupMode(mode);
    if (mode) void run({action: "status"}, true);
  }
  async function submit(command: RemoteCommand) {
    const response = await run(command);
    if (response && command.action !== "status") {
      if (command.action === "cancel-install" && response.state === "installing" &&
          response.install_id !== command.install_id && validInstallId(response.install_id)) {
        setContinuedDownload(response.install_id);
      }
      if (command.action === "start" || command.action === "stop") setSetupMode(null);
      if (document.activeElement === document.body) title.current?.focus();
    }
  }
  return <section className="remote-access" aria-labelledby={id}>
    <div className="remote-header">
      <h3 id={id} ref={title} tabIndex={-1}><Globe2 size={18} aria-hidden="true" />远程访问</h3>
      <span role="status" className="remote-state" data-active={state === "active" && !unverified && !expired}>
        {processing && !unverified ? <LoaderCircle size={15} className="spin" aria-hidden="true" /> :
          state === "active" && !unverified && !expired ? <Check size={15} aria-hidden="true"/> : null}
        {summary}
      </span>
      {status?.share_id && <button type="button" className="danger-action" disabled={identity?.busy || pending === "stop"}
        onClick={() => void submit({action: "stop", share_id: status.share_id!})}>
        <Square size={14} aria-hidden="true" />{pending === "stop" ? "正在关闭…" : "关闭远程访问"}
      </button>}
      <button type="button" className="text-link" onClick={() => void submit({action: "status", refresh: true})}
        disabled={busy || pending === "status"}>
        <RefreshCw size={14} aria-hidden="true" />刷新状态
      </button>
    </div>
    <p>让其他设备通过独立入口临时对话、粘贴或导入文字、查看摘录和图谱。访客无法访问本机工作区的资料、账号、工具和配置。</p>
    {checkError && <p className="remote-warning" role="alert">{checkWarning}{checkError.message}</p>}
    {error && <div className="inline-error" role="alert">{error}</div>}
    {status?.message && !unverified && <p className={state === "error" ? "remote-warning" : ""}
      role={state === "error" ? "alert" : "status"}>{status.message}</p>}
    {status?.state === "installing" && <>
      {!unverified && continuedDownload && continuedDownload === installId &&
        <p role="status">上一轮下载已结束，当前下载仍在继续。</p>}
      {/* A press begun on an older download must not activate the new cancel button. */}
      <ConnectorProgress key={installId} download={status.download} unverified={unverified}
        cancelling={pending === "cancel-install"}
        cancel={validInstallId(installId) ? () => void submit({action: "cancel-install", install_id: installId}) : undefined} />
    </>}
    {status?.share_id && !unverified && !expired && <>
      <div className="remote-until">
        <strong>已连接 {status.guests} / 5 位访客</strong>
        {status.mode === "quick" && <span>连接方式 · {transportLabels[status.transport ?? "auto"]}</span>}
        {isSshMode(status.mode) && <span>连接方式 · {sshServices[status.mode].name}（OpenSSH）</span>}
        {expires && <span><time dateTime={expires}>{time(expires)}</time> 自动关闭</span>}
      </div>
      {pending === "invite" && <p role="status">正在更换安全码…</p>}
      {state === "active" && !busy &&
        <ShareDetails key={[status.share_id, status.invite_id, status.invite_expires_at].join(":")}
          status={status} busy={busy} submit={submit} />}
      <p>关闭后所有访客会断开。锁定工作区、切换账号或从托盘退出应用也会停止访问。</p>
    </>}
    {canConfigure && <>
      <div className="remote-actions">
        <button type="button" className="secondary-action" aria-expanded={expanded} disabled={busy}
          onClick={() => showSetup(expanded ? null : "quick")}>
          <ChevronDown size={16} aria-hidden="true"/>{expanded ? "收起设置" : "设置远程访问"}
        </button>
        {!expanded && !unverified && rateLimited && sshModes.map(provider =>
          <button key={provider} type="button" className="secondary-action" disabled={busy}
            onClick={() => showSetup(provider)}>改用 {sshServices[provider].name}</button>)}
      </div>
      {setupMode && <RemoteSetup initialMode={setupMode} connector={status.connector}
        openssh={status.openssh} models={catalog?.models ?? []}
        busy={busy || unverified} pending={pending} submit={submit} />}
    </>}
  </section>;
}

export function RemoteAccess() {
  const {identity} = useWorkspace();
  if (!identity || !onDevice()) return null;
  return <Manager key={identity.username}/>;
}
