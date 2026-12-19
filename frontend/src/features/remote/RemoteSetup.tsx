import { Cable, Download, Globe2, LoaderCircle, Network } from "lucide-react";
import { useId, useMemo, useState } from "react";
import type { Model } from "../workspace/types";
import {
  blockedPublicPort, durations, isSshMode, publicOrigin, sshModes, validPort, type Duration, type QuickTransport,
  type RemoteAccessState, type RemoteCommand, type RemoteMode, type SshMode,
} from "./remoteAccessApi";

export const transportLabels: Record<QuickTransport, string> = {auto: "自动", http2: "仅 TCP（HTTP/2）"};
export const sshServices: Record<SshMode, {name: string; notice: string}> = {
  localhost_run: {
    name: "localhost.run",
    notice: "localhost.run 可读取安全码、会话 Cookie 和提交内容，并可能保留日志。此线路共享带宽。",
  },
  tunnl_gg: {
    name: "tunnl.gg",
    notice: "tunnl.gg 经 Cloudflare 转发，两者均可读取安全码、会话 Cookie 与提交内容。首次打开会显示警告页，核对域名和邀请来源后再继续。",
  },
};

export function ModelDestination({ model, local }: { model?: Model; local: boolean }) {
  if (local) return <p>本地摘录从访客自己的文字中查找原文，不调用对话模型。</p>;
  if (!model) return <p className="remote-warning">在当前配置中找不到所选模型，请核对服务设置。</p>;
  return <p className="remote-warning">
    访客的问题和相关文字会发送给 {model.name}（{model.host}），可能消耗该服务的使用额度。
  </p>;
}

export function ForwardTarget({ port }: { port: string }) {
  return <div className="remote-target">
    {validPort(port) && <div>隧道转发到 <code dir="ltr">{"http://127.0.0.1:" + Number(port)}</code></div>}
    <p>保留公开域名的 <code>Host</code>，设置 <code>X-Forwarded-Proto: https</code>。切勿转发工作区或数据库端口（5173、5432、8000）。</p>
  </div>;
}

type SetupProps = {
  connector: RemoteAccessState["connector"];
  openssh?: RemoteAccessState["openssh"];
  initialMode: RemoteMode;
  models: Model[];
  busy: boolean;
  pending: RemoteCommand["action"] | null;
  submit: (command: RemoteCommand) => void;
};

function Connector({connector, submit}: Pick<SetupProps, "connector" | "submit">) {
  if (connector === "ready") return null;
  const problem = {
    missing: "首次使用需要下载连接器。",
    unverified: "连接器未通过校验，应用不会覆盖已有文件。请核对版本和存放位置。",
    unsupported: "自动连接仅支持 Windows x64。可改用自管隧道。",
    storage: "无法写入连接器目录，请检查文件夹权限或改用自管隧道。",
  }[connector];
  return <div className="remote-connector">
    <p>{problem}</p>
    {connector === "missing" && <>
      <p>点击后从 GitHub 下载 Cloudflare 官方 Windows x64 文件并校验。下载完成后仍需手动开启。</p>
      <button type="button" className="secondary-action" onClick={() => submit({action: "install", confirmed: true})}>
        <Download size={16} aria-hidden="true" />下载并校验 cloudflared
      </button>
    </>}
    {(connector === "missing" || connector === "unverified") &&
      <details>
        <summary>手动放置连接器</summary>
        <p>从 GitHub 的 Cloudflare 官方发行页获取 Windows amd64 文件，按随附文档核对版本与校验值。重命名后放到工作区的 <code>.local/desktop/connectors/cloudflared.exe</code>。放置完成后点「刷新状态」重新校验。</p>
      </details>}
  </div>;
}

function OpenSSH({openssh, mode, id}: Pick<SetupProps, "openssh"> & {mode: SshMode; id: string}) {
  const problem = openssh ? {
    ready: "",
    missing: "请在 Windows「可选功能」中安装「OpenSSH 客户端」。安装后点「刷新状态」重新检查。",
    unverified: "Windows OpenSSH 未通过校验，请检查系统组件。",
    unsupported: "当前系统不支持使用 Windows OpenSSH 连接。",
  }[openssh] : "未能确认 Windows OpenSSH 状态，请刷新状态或更新客户端。";
  return <>
    <p id={id}>使用 Windows 自带的 OpenSSH，仅转发本次独立访客入口。{sshServices[mode].notice}
      临时地址可能轮换，不保证速度或持续可用。停止分享或退出客户端会自动断开。</p>
    {problem && <p className="remote-warning" role="status">{problem}</p>}
  </>;
}

export function RemoteSetup({connector, openssh, initialMode, models, busy, pending, submit}: SetupProps) {
  const id = useId();
  const [mode, setMode] = useState<RemoteMode>(initialMode);
  const [transport, setTransport] = useState<QuickTransport>("auto");
  const [minutes, setMinutes] = useState<Duration>(15);
  const [modelId, setModelId] = useState("local");
  const [address, setAddress] = useState("");
  const [port, setPort] = useState("17837");
  const [consent, setConsent] = useState<symbol>();
  const model = models.find(m => m.id === modelId);
  const origin = publicOrigin(address);
  const usingSSH = isSshMode(mode);
  const sshReady = usingSSH && openssh === "ready";
  // A catalog refresh may change the host or model behind the same ID.
  // Any change, including switching back, requires a fresh acknowledgement.
  const scope = useMemo(() => Symbol(), [
    mode, transport, sshReady, minutes, modelId, model?.name, model?.host, model?.provider, origin, port,
  ]);
  const confirmed = consent === scope;
  const canConnect = mode === "quick" ? connector === "ready" : usingSSH ? sshReady : !!origin && validPort(port);
  const ready = canConnect && (modelId === "local" || !!model?.host);
  const launch = () => {
    if (!confirmed || !ready || busy) return;
    const common = {action: "start", minutes, model_id: modelId, confirmed: true} as const;
    if (mode === "quick") submit(transport === "auto" ? {...common, mode} : {...common, mode, transport});
    else if (usingSSH) {
      setConsent(undefined);
      submit({...common, mode});
    } else if (origin) submit({...common, mode, origin, port: Number(port)});
  };
  return <fieldset className="remote-setup" disabled={busy}>
    <legend className="sr-only">访客入口设置</legend>
    <div className="remote-modes">
      <label>
        <input type="radio" name={id} checked={mode === "quick"} onChange={() => setMode("quick")}/>
        <Globe2 size={16} aria-hidden="true"/>Cloudflare 临时地址
      </label>
      {sshModes.map(provider => <label key={provider}>
        <input type="radio" name={id} checked={mode === provider} autoFocus={initialMode === provider}
          onChange={() => {
            setMode(provider);
            setTransport("auto");
          }}/>
        <Cable size={16} aria-hidden="true"/>{sshServices[provider].name} 临时地址
      </label>)}
      <label>
        <input type="radio" name={id} checked={mode === "custom"} onChange={() => {
          setMode("custom");
          setTransport("auto");
        }}/>
        <Network size={16} aria-hidden="true"/>自管隧道
      </label>
    </div>
    {mode === "quick" ? <>
      <p>Cloudflare 会中转访客的安全码、会话和内容。临时地址每次开启都会变化，仅供临时使用，不保证持续可用。</p>
      <Connector connector={connector} submit={submit} />
      {connector === "ready" && <details className="remote-transport">
        <summary>连接方式 <strong>{transportLabels[transport]}</strong></summary>
        <select aria-label="连接方式" aria-describedby={id + "-transport"} value={transport}
          onChange={e => setTransport(e.currentTarget.value === "http2" ? "http2" : "auto")}>
          <option value="auto">{transportLabels.auto}</option>
          <option value="http2">{transportLabels.http2}</option>
        </select>
        <small id={id + "-transport"}>
          通常保持自动。若 UDP 受限且允许向 Cloudflare 发起 TCP 7844 出站连接，可选「仅 TCP」。收到 429 请稍后再试，切换协议无法解除限流。
        </small>
      </details>}
    </> : usingSSH ? <OpenSSH openssh={openssh} mode={mode} id={id + "-ssh"} /> : <>
      <p>使用你的 HTTPS 域名和隧道服务。访客数据会经过你配置的转发服务，应用只启动本机访客入口。</p>
      <div className="remote-fields">
        <label>公开网址
          <input type="url" inputMode="url" autoComplete="off" spellCheck={false} dir="ltr"
            aria-describedby={id + "-origin"} aria-invalid={!!address && !origin}
            placeholder="https://guest.example.org" value={address} onChange={e => setAddress(e.target.value)} />
        </label>
        <label>本机转发端口
          <input inputMode="numeric" autoComplete="off" spellCheck={false} dir="ltr"
            aria-describedby={id + "-port"} aria-invalid={!validPort(port)}
            value={port} onChange={e => setPort(e.target.value)} />
        </label>
      </div>
      <small id={id + "-origin"} className={address && !origin ? "remote-invalid" : ""}>
        {blockedPublicPort(address)
          ? "浏览器禁止访问此公开端口，请改用标准 HTTPS 地址或其他允许的端口。"
          : "只填以 https:// 开头的公开域名，请勿包含路径、参数或凭据。"}
      </small>
      <small id={id + "-port"} className={validPort(port) ? "" : "remote-invalid"}>
        请选择 1024 到 65535 之间的空闲端口，避开 5173、5432 和 8000。
      </small>
      <ForwardTarget port={port} />
    </>}
    <div className="remote-fields">
      <label>访问时长
        <select value={minutes} onChange={e => setMinutes(Number(e.target.value) as Duration)}>
          {durations.map(value => <option value={value} key={value}>{value === 15 ? "15 分钟" : value / 60 + " 小时"}</option>)}
        </select>
      </label>
      <label>访客模型
        <select value={modelId} onChange={e => setModelId(e.target.value)}>
          <option value="local">本地摘录</option>
          {models.filter(m => m.id !== "local").map(m =>
            <option value={m.id} key={m.id}>{m.name} · {m.host}</option>)}
          {modelId !== "local" && !model && <option disabled value={modelId}>模型不可用</option>}
        </select>
      </label>
    </div>
    <ModelDestination local={modelId === "local"} model={model} />
    <p>仅邀请信任的人，最多同时接入 5 位。关窗到托盘或刷新网页会保留分享。锁定工作区、切换账号、退出应用或到期时会自动关闭。</p>
    <label className="remote-consent">
      <input type="checkbox" checked={confirmed} disabled={usingSSH && !sshReady}
        aria-describedby={usingSSH ? id + "-ssh" : undefined}
        onChange={e => setConsent(e.target.checked ? scope : undefined)}/>
      我已了解访问范围和数据去向
    </label>
    <button type="button" className="primary-action" onClick={launch} disabled={!ready || !confirmed || busy}>
      {pending === "start" && <LoaderCircle size={16} className="spin" aria-hidden="true"/>}
      {pending === "start" ? "正在开启…" : "开启远程访问"}
    </button>
  </fieldset>;
}
