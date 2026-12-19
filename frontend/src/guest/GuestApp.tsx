import { useEffect, useRef, useState } from "react";
import { ArrowUp, BookOpen, Check, Clock3, Copy, FileText, LogOut, MessageSquare, Square, Trash2 } from "lucide-react";
import { Brand, ExitNotice, Gate, SyncProgress } from "./Gate";
import { Source, starter } from "./Source";
import { disconnectLimit, locked, readState, type Progress } from "./recovery";
import { needsReadback, uploadText, type UploadPhase } from "./upload";
import { describe, sessionError, visit, VisitError, type Fact, type Snapshot, type Turn } from "./client";
import "../base.css";
import "./guest.css";

const ended = "本次访问已结束，请向邀请人索取新的访客地址和安全码。";
const unresolved = "未能确认上次退出。请让邀请人关闭上次分享，再用新地址和安全码进入。";

function joinFailure(error: unknown, code: string | undefined, blocked: boolean) {
  // The host may have consumed the code and set a cookie before the reply was lost.
  if (!(error instanceof VisitError) || !error.status || error.status === 408 || error.status >= 500) {
    return blocked ? unresolved : "未能确认是否已进入。请先点「重新检查连接」核对访问状态，无需重复提交安全码。";
  }
  if (blocked && error.status === 409) return unresolved;
  return code && error.message.includes(code) ? "请向邀请人核对安全码。" : error.message;
}

function Answer({turn}: {turn: Turn}) {
  const [copied, setCopied] = useState("");
  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(""), 2500);
    return () => clearTimeout(timer);
  }, [copied]);
  return <article>
    <p className="guest-question">{turn.question}</p>
    <div className="guest-answer">
      <img alt="" src="/mark.svg" width="26" height="26"/>
      <div>
        {turn.answer && <p>{turn.answer}</p>}
        {turn.state === "working" && <span role="status" className="guest-generating">正在生成…</span>}
        {turn.state === "stopped" && <span role="status">已停止生成</span>}
        {!!turn.sources.length && <details>
          <summary>{turn.sources.length} 处引文</summary>
          {turn.sources.map((source,i) => <blockquote key={i}>{source}</blockquote>)}
        </details>}
        {turn.answer && turn.state !== "working" && turn.state !== "error" &&
          <button className="guest-copy" aria-label="复制回答" onClick={async () => {
            try { await navigator.clipboard.writeText(turn.answer); setCopied("已复制"); }
            catch { setCopied("请选中文字手动复制"); }
          }}>{copied === "已复制" ? <Check size={15}/> : <Copy size={15}/>} {copied || "复制"}</button>}
      </div>
    </div>
  </article>;
}

export function GuestApp() {
  const [info, setInfo] = useState<(Snapshot & {sourceRevision: number}) | null>(null);
  const [saved, setSaved] = useState("");
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [leaving, setLeaving] = useState<string | null>(null);
  const preventRestore = useRef(false);
  const [checking, setChecking] = useState(true);
  const [progress, setProgress] = useState<Progress | null>(null);
  const transfer = useRef<AbortController | null>(null);
  const [uploadPhase, setUploadPhase] = useState<UploadPhase | null>(null);
  const upload = useRef<AbortController | null>(null);
  const pendingText = useRef<{text: string; revision: number} | null>(null);
  const retryAfter = useRef(0);
  const [error, setError] = useState("");
  const [conflict, setConflict] = useState("");
  const [network, setNetwork] = useState("");
  const [pane, setPane] = useState<"chat" | "source">("chat");
  const [generation, setGeneration] = useState(0);
  const epoch = useRef(0);
  const latest = useRef(-1);
  const fullRevision = useRef(-1);
  const viewer = useRef<string | undefined>(undefined);
  const shown = useRef<Snapshot | null>(null);
  const retryTurn = useRef<{id: string; question: string; text: string} | null>(null);
  const lastConnection = useRef(Date.now());
  const textarea = useRef<HTMLTextAreaElement>(null);
  const transcript = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const working = info?.turns.at(-1)?.state === "working";

  useEffect(() => { shown.current = info; }, [info]);

  function cancelTransfer() {
    transfer.current?.abort();
    transfer.current = null;
    setProgress(null);
  }

  function clearSession(message: string) {
    epoch.current++;
    cancelTransfer();
    upload.current?.abort();
    upload.current = null;
    pendingText.current = null;
    setUploadPhase(null);
    retryAfter.current = 0;
    latest.current = -1;
    fullRevision.current = -1;
    viewer.current = undefined;
    shown.current = null;
    retryTurn.current = null;
    setGeneration(n => n + 1);
    setInfo(null);
    setSaved("");
    setPane("chat");
    setBusy(false);
    setChecking(false);
    setQuestion("");
    setError(message);
    setConflict("");
    setNetwork("");
  }

  function disconnected(err: unknown) {
    if (sessionError(err)) clearSession(err.status === 410 ? ended : describe(err));
  }

  function markExit(pending: boolean) {
    if (preventRestore.current === pending) return;
    preventRestore.current = pending;
    // Only a boolean survives reload. Never persist a viewer id, cookie, invitation or draft.
    try { history.replaceState(pending ? {guestExitPending: true} : null, ""); }
    catch { /* The current page stays locked if history writes are unavailable. */ }
  }

  async function leave(target = viewer.current) {
    if (busy && !transfer.current && !upload.current) return;
    markExit(true);
    clearSession(unresolved);
    if (!target) return;
    const task = epoch.current;
    setLeaving(target);
    setBusy(true);
    try {
      await visit("leave", {}, target);
      if (task !== epoch.current) return;
      markExit(false);
      setLeaving(null);
      clearSession("你已退出，临时资料和对话已清空。");
    } catch (err) {
      if (task !== epoch.current) return;
      if (sessionError(err)) {
        setLeaving(null);
        clearSession(err.status === 410 ? ended : "原访客身份已失效或更换。本页内容已隐藏。");
      }
      // Other failures leave only the original viewer id available for an explicit retry.
    } finally {
      if (task === epoch.current) setBusy(false);
    }
  }

  function applySnapshot(result: Snapshot) {
    if (latest.current > result.revision) return;
    latest.current = result.revision;
    viewer.current = result.viewer;
    // An answer-only reply is complete only when the host confirmed that
    // our last synchronized source still applies to this revision.
    if (result.text !== undefined || result.text_unchanged === true) fullRevision.current = result.revision;
    // User actions refer to the rendered document, even if a newer poll is pending.
    setInfo({...result, sourceRevision: fullRevision.current});
    if (result.text !== undefined) setSaved(result.text);
    const edit = pendingText.current;
    if (edit && result.revision > edit.revision && result.text === edit.text) {
      pendingText.current = null;
      setError("");
    }
    const pending = retryTurn.current;
    if (pending && result.turns.some(turn => turn.id === pending.id)) {
      setQuestion(value => value.trim() === pending.question ? "" : value);
      retryTurn.current = null;
      setError("");
    } else if (pending && result.text !== undefined && pending.text !== result.text) {
      retryTurn.current = null;
    }
    lastConnection.current = Date.now();
    setNetwork("");
  }

  async function sync(source: "open" | "retry" | "background" = "background") {
    const initial = source !== "background";
    cancelTransfer();
    if (initial) setChecking(true);
    const request = new AbortController();
    transfer.current = request;
    const task = epoch.current;
    const current = () => task === epoch.current && request === transfer.current;
    try {
      const result = await readState({
        controller: request,
        viewer: viewer.current,
        revision: fullRevision.current,
        shown: shown.current,
        lastContact: initial ? Date.now() : lastConnection.current,
        progress: value => { if (current()) setProgress(value); },
        confirmed: time => { if (current()) lastConnection.current = time; },
      });
      if (!current()) return;
      if (result) applySnapshot(result);
      else {
        lastConnection.current = Date.now();
        setNetwork("");
      }
      if (initial) setError("");
      return result;
    } catch (err) {
      if (!current()) return;
      if (sessionError(err)) clearSession(err.status === 410 ? ended : err.message === locked ? locked :
        source === "retry" ? "当前浏览器尚未进入，请向邀请人索取新的安全码。" :
        initial ? "" : "访问已结束，请向邀请人索取新的安全码。");
      else if (initial) clearSession(err instanceof DOMException && err.name === "TimeoutError"
        ? "恢复超时。请检查网络后重新检查连接。" : describe(err));
      else if (err instanceof VisitError && err.status === 429) {
        retryAfter.current = Date.now() + 6000;
        setNetwork("请求较多，6 秒后重试。可关闭不用的访客标签页。");
      } else if (err instanceof DOMException && err.name === "TimeoutError") {
        setNetwork("同步超时，正在重试。请先复制未发送的草稿，若仍超时可刷新当前页面恢复已保存的资料。");
      } else setNetwork("连接中断，正在重试…");
    } finally {
      if (current()) {
        transfer.current = null;
        setProgress(null);
        setChecking(false);
      }
    }
  }

  useEffect(() => {
    preventRestore.current = history.state?.guestExitPending === true;
    if (preventRestore.current) clearSession(unresolved);
    else void sync("open");
    function hide() { clearSession(preventRestore.current ? unresolved : ""); }
    function resume(event: PageTransitionEvent) {
      if (event.persisted && !preventRestore.current) void sync("open");
    }
    window.addEventListener("pagehide", hide);
    window.addEventListener("pageshow", resume);
    return () => {
      epoch.current++;
      transfer.current?.abort();
      transfer.current = null;
      upload.current?.abort();
      upload.current = null;
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("pageshow", resume);
    };
  }, []);

  useEffect(() => {
    if (!info || busy) return;
    let current = true;
    let timer = 0;
    function schedule(delay: number) {
      timer = window.setTimeout(refresh, Math.max(delay, retryAfter.current - Date.now()));
    }
    async function refresh() {
      await sync();
      if (current) schedule(working ? 650 : 5500);
    }
    schedule(working ? 450 : 5500);
    return () => { current = false; clearTimeout(timer); };
  }, [!!info, working, busy]);

  useEffect(() => {
    if (!info) return;
    // Failed commands can keep postponing the first poll. Only a successful
    // snapshot, authenticated 204 or recent check extends this privacy timeout.
    let timer = 0;
    function checkContact() {
      const remaining = lastConnection.current + disconnectLimit - Date.now();
      if (remaining <= 0) clearSession(locked);
      else timer = window.setTimeout(checkContact, remaining);
    }
    checkContact();
    return () => clearTimeout(timer);
  }, [!!info]);

  useEffect(() => {
    if (!info) return;
    const remaining = Date.parse(info.expires_at) - Date.now();
    const timer = window.setTimeout(() => clearSession("本次访问已到期。"), Math.max(0, remaining));
    return () => clearTimeout(timer);
  }, [info?.expires_at]);

  useEffect(() => {
    if (transcript.current && follow.current) {
      transcript.current.scrollTop = transcript.current.scrollHeight;
    }
  }, [info?.revision, pane]);

  async function refreshChangedSource(err: VisitError) {
    // Supersede older polls without replaying the action that was just declined.
    const task = ++epoch.current;
    setBusy(true);
    setConflict(err.message);
    await sync();
    if (task === epoch.current) setBusy(false);
  }

  // A background tab can resume with a fetch callback before its expiry timer.
  function withinSession(result?: Snapshot) {
    const now = Date.now();
    if ((result && Date.parse(result.expires_at) <= now) || (info && Date.parse(info.expires_at) <= now)) {
      clearSession("本次访问已到期。");
      return false;
    }
    if (info && (now < lastConnection.current || now - lastConnection.current >= disconnectLimit)) {
      clearSession(locked);
      return false;
    }
    return true;
  }

  async function drawMap(current: () => boolean) {
    if (!withinSession()) return null;
    const task = epoch.current;
    setConflict("");
    try {
      const data = await visit<{sources: Fact[]}>("map", {}, info?.viewer, info?.sourceRevision);
      return task === epoch.current && withinSession() ? data.sources : null;
    } catch (err) {
      if (task !== epoch.current || !current() || !withinSession()) return null;
      if (err instanceof VisitError && err.code === "text_changed") {
        await refreshChangedSource(err);
        return null;
      }
      disconnected(err);
      throw err;
    }
  }

  async function submitSource(text: string, task: number) {
    if (!info) return false;
    const controller = new AbortController();
    upload.current = controller;
    setUploadPhase("starting");
    const current = (result?: Snapshot) => task === epoch.current && withinSession(result);
    try {
      const result = await uploadText(text, {
        controller, shown: info, current, phase: setUploadPhase,
        confirmed(revision) {
          // A proof may reveal a newer edit. Never accept an older readback,
          // but keep asking for the full document from the rendered revision.
          latest.current = Math.max(latest.current, revision);
          lastConnection.current = Date.now();
        },
      });
      if (!current(result) || result.revision < latest.current) return false;
      applySnapshot(result);
      return true;
    } catch (error) {
      if (!current()) return false;
      if (!needsReadback(error)) throw error;
      setUploadPhase("checking");
      const result = await sync();
      if (!current()) return false;
      if (result && result.revision >= latest.current && result.revision > info.revision && result.text === text)
        return true;
      // A 204 can race the original write. A later poll may still confirm it.
      pendingText.current = {text, revision: info.revision};
      setError(error instanceof VisitError && error.status === 408 ? error.message :
        "未确认资料已保存，请核对已应用的内容后再决定是否重试。");
      return false;
    } finally {
      if (upload.current === controller) {
        upload.current = null;
        setUploadPhase(null);
      }
    }
  }

  async function command(
    action: "join" | "text" | "ask" | "clear" | "stop",
    payload?: Record<string,string>,
  ) {
    if (busy || !withinSession()) return false;
    const id = ++epoch.current;
    cancelTransfer();
    pendingText.current = null;
    setBusy(true);
    setError("");
    setConflict("");
    try {
      if (action === "text") return payload?.text !== undefined && await submitSource(payload.text, id);
      const result = await visit(action, payload, info?.viewer, info?.sourceRevision, info);
      if (id !== epoch.current || !withinSession(result) || result.revision < latest.current) return false;
      if (action === "join") markExit(false);
      if (action === "clear") { setQuestion(""); retryTurn.current = null; setGeneration(n => n+1); }
      applySnapshot(result);
      return true;
    } catch (err) {
      if (id !== epoch.current || !withinSession()) return false;
      if (err instanceof VisitError && err.code === "text_changed") {
        if (action === "ask") retryTurn.current = null;
        await refreshChangedSource(err);
      } else if (sessionError(err) && (action !== "join" || err.status === 410)) disconnected(err);
      else if (action === "join") setError(joinFailure(err, payload?.code, preventRestore.current));
      else setError(describe(err));
      return false;
    } finally {
      if (id === epoch.current) setBusy(false);
    }
  }

  if (leaving) return <ExitNotice busy={busy} retry={() => void leave(leaving)} />;
  if (!info) return <Gate key={generation} checking={checking} busy={busy} message={error}
    progress={progress} cancel={() => clearSession("已取消本页恢复。可重新检查连接，或使用新的安全码。")}
    enter={code => void command("join", {code})}
    retry={preventRestore.current ? undefined : () => void sync("retry")} />;

  function openQuestion(value?: string) {
    if (value && question.trim() && !window.confirm("用这个问题替换还没发送的文字？")) return;
    if (value) { retryTurn.current = null; setQuestion(value); }
    setPane("chat");
    requestAnimationFrame(() => textarea.current?.focus());
  }
  const needsSource = info.local && !saved;
  async function send() {
    if (busy || working || !question.trim() || needsSource || network) return;
    const previous = retryTurn.current;
    const id = previous && previous.question === question.trim() && previous.text === saved
      ? previous.id
      : Array.from(crypto.getRandomValues(new Uint8Array(16)), x => x.toString(16).padStart(2,"0")).join("");
    retryTurn.current = {id, question: question.trim(), text: saved};
    follow.current = true;
    if (await command("ask", {question: question.trim(), id})) {
      retryTurn.current = null;
      setQuestion(current => current === question ? "" : current);
      openQuestion();
    }
  }

  return <div className="guest-shell" data-pane={pane}>
    <header className="guest-header">
      <Brand/>
      <div className="guest-tools">
        <span><Clock3 size={16} />访问至 {new Date(info.expires_at).toLocaleTimeString("zh-CN", {hour:"2-digit",minute:"2-digit"})}</span>
        <button disabled={busy} onClick={() => {
          if (window.confirm("清空这次访问中的全部临时资料和对话？此操作无法撤销。")) void command("clear");
        }}><Trash2 size={17}/>清空</button>
        <button disabled={busy && !conflict && !uploadPhase} onClick={() => {
          if (window.confirm("退出后本页会立即隐藏内容。服务端确认退出后会清空临时资料和对话，再次进入需要新的安全码。")) void leave();
        }}><LogOut size={17}/>退出</button>
      </div>
    </header>
    <nav className="guest-switch" aria-label="访客页面">
      <button aria-pressed={pane === "chat"} onClick={() => setPane("chat")}><MessageSquare size={16}/>对话</button>
      <button aria-pressed={pane === "source"} onClick={() => setPane("source")}><BookOpen size={16}/>资料与图谱</button>
    </nav>
    {(conflict || network || error) && <p className="guest-error guest-alert" role="alert">{conflict}{network || error}</p>}
    {progress && <div className="guest-sync-bar"><SyncProgress value={progress} /></div>}
    {!progress && (uploadPhase === "sending" || uploadPhase === "checking") &&
      <div className="guest-sync-bar"><div className="guest-sync" role="status">
        {uploadPhase === "sending" ? "正在提交资料，请等待确认。" : "正在核对资料是否已保存。"}
      </div></div>}
    <main>
      <Source key={generation} text={saved} drawMap={drawMap} busy={busy || working || !!network}
        setSource={text => command("text", {text})} ask={openQuestion} dismiss={() => openQuestion()} />
      <section className="guest-chat" aria-label="访客对话">
        <div className="guest-chat-top">
          <h1>{info.local ? "本地摘录" : "临时对话"}</h1>
          <p>{info.external ? "提问、最近三轮对话和匹配的资料片段会发送到邀请人选择的外部模型服务。"
            : info.local ? "只查找你提供的文字，不调用对话模型。" : "使用邀请人的本机模型，不连接个人知识库或工具。"}</p>
        </div>
        <div className="guest-transcript" ref={transcript} tabIndex={0} aria-label="对话记录"
          role="region" onScroll={e => {
            const box = e.currentTarget;
            follow.current = box.scrollHeight - box.scrollTop - box.clientHeight < 75;
          }}>
          {!info.turns.length && <div className="guest-empty">
            <BookOpen size={32}/>
            <h2>{needsSource ? "先添加一份资料" : "想了解什么？"}</h2>
            <p>{needsSource ? "粘贴文字、导入文件，或用示例体验查找原文。" :
              saved ? "可以询问文中的人物、日期或工单编号。" : "直接提问，或先添加一份临时资料。"}</p>
            {needsSource && <button className="guest-open-source" onClick={() => setPane("source")}>
              <FileText size={18}/>添加资料</button>}
            {saved.includes("海棠项目的负责人是林夏") && <button onClick={() => openQuestion(starter)}>{starter}</button>}
          </div>}
          {info.turns.map(turn => <Answer turn={turn} key={turn.id}/>)}
        </div>
        <div className="guest-compose">
          <form onSubmit={e => { e.preventDefault(); void send(); }}>
            <textarea aria-label="输入问题" value={question} maxLength={2000} rows={2}
              ref={textarea} readOnly={busy} placeholder={needsSource ? "请先添加资料…" : "输入问题，Shift + Enter 换行"}
              onChange={e => { retryTurn.current = null; setQuestion(e.target.value); }}
              onKeyDown={e => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) {
                  e.preventDefault(); void send();
                }
              }}/>
            {working ? <button className="guest-action" type="button" key="stop" aria-label="停止生成"
              disabled={busy} onClick={() => void command("stop")}><Square size={18}/></button> :
              <button className="guest-action" key="send" type="submit" aria-label="发送问题"
                disabled={busy || needsSource || !question.trim() || !!network}><ArrowUp size={22}/></button>}
          </form>
          <small>仅保留最近 12 轮。连续 30 分钟未提交操作或访问结束后清空。</small>
        </div>
      </section>
    </main>
  </div>;
}
