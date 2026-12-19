import { useEffect, useRef, useState } from "react";
import type { Progress } from "./recovery";
import { ArrowRight, Eye, EyeOff, KeyRound, LockKeyhole, RefreshCw, ShieldCheck } from "lucide-react";

export function Brand() {
  return <div className="guest-brand">
    <img alt="" src="/mark.svg" width="32" height="32" />
    <strong>AgentDemo</strong>
    <span>访客空间</span>
  </div>;
}

type Props = {
  checking: boolean;
  progress?: Progress | null;
  cancel?: () => void;
  message: string;
  busy: boolean;
  retry?: () => void;
  enter: (code: string) => void;
};

export function ExitNotice({busy, retry}: {busy: boolean; retry: () => void}) {
  return <main className="guest-gate">
    <header><Brand /></header>
    <section className="guest-welcome" aria-labelledby="exit-title">
      <h1 id="exit-title">本页内容已隐藏</h1>
      {busy ? <p role="status">正在退出访客空间…</p> : <>
        <p role="alert">未能确认服务端退出，浏览器可能仍保留访问权限。请在恢复连接后重试，或请邀请人关闭分享。</p>
        <button type="button" className="guest-action" onClick={retry}><RefreshCw size={16}/>重试退出</button>
      </>}
    </section>
  </main>;
}

export function SyncProgress({value}: {value: Progress}) {
  const {received, total, verifying} = value;
  const bytes = (amount: number) => Math.max(1, Math.ceil(amount / 1024));
  return <div className="guest-sync">
    <span role="status">{verifying ? "正在核对访问权限和资料版本" :
      received ? "正在接收资料和对话" : "正在连接邀请人的工作区…"}</span>
    {!verifying && received > 0 && <>
      <span>{total ? `${bytes(received)} / ${bytes(total)} KiB` : `已接收 ${bytes(received)} KiB`}</span>
      {total && <progress max={total} value={received} aria-label="接收进度" />}
    </>}
  </div>;
}

export function Gate({ checking, message, retry, enter, busy, progress, cancel }: Props) {
  const [shown, setShown] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const [code, setCode] = useState("");
  useEffect(() => {
    function conceal() { if (document.hidden) setShown(false); }
    document.addEventListener("visibilitychange", conceal);
    return () => document.removeEventListener("visibilitychange", conceal);
  }, []);
  return <main className="guest-gate">
    <header><Brand /></header>
    <section className="guest-welcome" aria-labelledby="gate-title">
      <div className="guest-invite-symbol"><KeyRound size={28} /></div>
      <h1 id="gate-title">{checking ? progress?.received ? "正在恢复访客空间" : "正在确认访问状态" : "进入访客空间"}</h1>
      {checking ? <>
        <SyncProgress value={progress ?? {received: 0}}/>
        {progress && cancel && <button type="button" className="guest-retry" onClick={cancel}>取消恢复</button>}
      </> : <>
        {busy ? <p role="status">正在核对安全码，网络较慢时请稍候。请留在本页，无需重复提交。</p> :
          <p>向邀请人索取一次性安全码。每个安全码可在一个浏览器中使用，10 分钟内有效。</p>}
        <form onSubmit={event => {
          event.preventDefault();
          if (!busy && code.trim()) {
            enter(code.trim());
            setShown(false);
            setCode("");
            input.current?.focus();
          }
        }}>
          <label htmlFor="guest-code">安全码</label>
          <div className="guest-code">
            <input id="guest-code" ref={input} value={code} autoComplete="off" placeholder="粘贴或输入安全码"
              aria-describedby="guest-privacy"
              readOnly={busy} type={shown ? "text" : "password"} maxLength={64} spellCheck={false}
              onChange={e => setCode(e.currentTarget.value)} />
            <button type="button" aria-label={shown ? "隐藏安全码" : "显示安全码"} disabled={busy}
                onClick={() => setShown(!shown)}>
              {shown ? <EyeOff size={18}/> : <Eye size={18}/>}
            </button>
          </div>
          {message && <p className="guest-error" role="alert">{message}</p>}
          <button type="submit" className="guest-action" disabled={busy || !code.trim()}>
            {busy ? "正在进入…" : "进入访客空间"}<ArrowRight size={18} />
          </button>
          {message && retry && <button type="button" className="guest-retry" onClick={retry} disabled={busy}>
            <RefreshCw size={16} />重新检查连接</button>}
        </form>
        <div className="guest-notice">
          <ShieldCheck size={18} />
          <p id="guest-privacy">这里只能使用自己的临时对话和资料。邀请人的主机会处理内容。隧道服务商可读取安全码、会话 Cookie 和提交内容，并可能保留日志。请勿输入敏感信息。</p>
        </div>
      </>}
    </section>
    <footer><LockKeyhole size={15} /> 连接经隧道服务转发，请先核对邀请人和网址。</footer>
  </main>;
}
