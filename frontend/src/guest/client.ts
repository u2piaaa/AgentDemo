export type Turn = {
  id: string;
  serial?: number;
  question: string;
  sources: string[];
  answer: string;
  state: "working" | "done" | "error" | "stopped";
};
export type Snapshot = {
  viewer?: string;
  upload_encoding?: "gzip" | null;
  expires_at: string;
  local: boolean;
  external: boolean;
  turns: Turn[];
  revision: number;
  text?: string;
  text_unchanged?: true;
};
export type SessionCheck = {
  check: true;
  viewer: string;
  revision: number;
  text_revision: number;
  expires_at: string;
};
type Recovery = {signal: AbortSignal; progress: (received: number, total?: number) => void};
type Transfer = {signal: AbortSignal; limit: number; progress?: Recovery["progress"]};
export type Fact = {
  phrase: string;
  kind: string;
  links: {label: string; kind: string}[];
};

export class VisitError extends Error {
  constructor(public status: number, message: string, public code?: "text_changed") { super(message); }
}

const invalid = () => new VisitError(0, "无法核对访问状态，请检查当前地址。");
const interrupted = () => new VisitError(0, "连接暂时中断，请确认邀请人的客户端和隧道仍在运行。");
const uploadTimeout = () => new VisitError(408, "上传超时，请核对保存状态，必要时缩短资料再试。");
// State and upload replies can both contain the full document and twelve long answers.
const snapshotLimit = 2 * 1024 * 1024;
// The host accepts at most twelve decimal digits as a synchronized version.
const validRevision = (value: unknown): value is number =>
  typeof value === "number" && Number.isInteger(value) && value >= 0 && value < 1e12;
const validSerial = (value: unknown): value is number =>
  validRevision(value) && value > 0;

function completeTurn(row: Partial<Turn>): row is Turn {
  return typeof row?.id === "string" && typeof row.question === "string" && typeof row.answer === "string"
    && Array.isArray(row.sources) && row.sources.every(source => typeof source === "string")
    && typeof row.state === "string" && ["done", "error", "stopped", "working"].includes(row.state);
}

function restoreTurns(turns: Partial<Turn>[], known?: ReadonlyMap<number, Turn>): Turn[] {
  if (turns.length > 12) throw invalid();
  const seen = new Set<number>();
  // The host controls both the order and which turns have fallen out of the window.
  return turns.map(row => {
    const serial = row?.serial;
    if (serial !== undefined) {
      if (!validSerial(serial) || seen.has(serial)) throw invalid();
      seen.add(serial);
      if (Object.keys(row).length === 1) {
        const original = known?.get(serial);
        if (!original) throw invalid();
        return original;
      }
    }
    if (!completeTurn(row)) throw invalid();
    return row;
  });
}

function contentLength(headers: Headers) {
  // Fetch exposes decoded bytes. The wire length of a compressed body is not its decoded size.
  const encoding = headers.get("content-encoding");
  const raw = headers.get("content-length");
  if (headers.has("transfer-encoding") || (encoding && encoding.toLowerCase() !== "identity")
    || !raw || !/^[1-9]\d*$/.test(raw)) return;
  const total = Number(raw);
  return Number.isSafeInteger(total) ? total : undefined;
}

function jsonResponse(response: Response) {
  return response.headers.get("content-type")?.split(";")[0].trim().toLowerCase() === "application/json";
}

async function readTransfer(response: Response, reader: ReadableStreamDefaultReader<Uint8Array>,
  guard: () => void, {limit, progress}: Transfer, checkEmptyTimeout: boolean) {
  const json = jsonResponse(response);
  if (!json && !checkEmptyTimeout) throw interrupted();
  const total = contentLength(response.headers);
  if (total !== undefined && total > limit) throw invalid();
  const decoder = new TextDecoder("utf-8", {fatal: true});
  let received = 0, text = "";
  while (true) {
    const {value, done} = await reader.read();
    guard();
    if (done) break;
    if (!value.byteLength) continue;
    if (!json) throw interrupted();
    received += value.byteLength;
    if (received > limit || (total !== undefined && received > total)) throw invalid();
    text += decoder.decode(value, {stream: true});
    if (response.ok) progress?.(received, total);
  }
  if (!received && checkEmptyTimeout) throw uploadTimeout();
  if (total !== undefined && received !== total) throw invalid();
  try { return JSON.parse(text + decoder.decode()); }
  catch { throw invalid(); }
}

async function gzipText(json: string, signal: AbortSignal) {
  try {
    if (typeof CompressionStream !== "function") return;
    const plain = new Blob([json]);
    if (plain.size < 4096 || plain.size > 65536) return;
    const stream = plain.stream().pipeThrough(new CompressionStream("gzip"), {signal});
    const packed = await new Response(stream).blob();
    if (packed.size > 0 && packed.size <= plain.size * 0.9) return packed;
  } catch {
    // Only preparation may fall back to plain JSON. Never replay an upload after fetch.
  }
}

// A delayed leave response can clear a newer tab's cookie. Serialize cookie
// changes across this origin, never queue an invitation behind another page.
async function changeSession<T>(send: () => Promise<T>): Promise<T> {
  if (!globalThis.isSecureContext || globalThis.location?.protocol !== "https:") return send();
  let entered = false;
  try {
    const locks = navigator.locks;
    if (typeof locks?.request === "function") {
      return await locks.request("agentdemo-visitor-session", {mode: "exclusive", ifAvailable: true}, lock => {
        entered = true;
        if (!lock) throw new VisitError(423, "另一页正在进入或退出，请稍后再试。");
        return send();
      });
    }
  } catch (error) {
    // Only an unavailable lock API can fall back. Never retry a rejected
    // callback: it either saw a busy lock or already made the single POST.
    if (entered || !(error instanceof DOMException) ||
        !["SecurityError", "NotAllowedError", "NotSupportedError"].includes(error.name)) throw error;
  }
  return send();
}

// This entry deliberately has no dependency on the desktop API or its browser storage.
async function exchange(action: string, body: Record<string, string>, viewer: string | undefined,
  headers: Record<string, string>, ms: number, transfer?: Transfer, compress = false) {
  const started = Date.now();
  const timer = AbortSignal.timeout(ms);
  const signal = transfer ? AbortSignal.any([transfer.signal, timer]) : timer;
  function guard() {
    signal.throwIfAborted();
    // Active-time timers may pause with the page. A late success cannot renew authentication.
    const elapsed = Date.now() - started;
    if (elapsed < 0 || elapsed >= ms) throw new DOMException("请求超时", "TimeoutError");
  }
  const json = JSON.stringify(body);
  let reader: ReadableStreamDefaultReader<Uint8Array> | undefined;
  async function run() {
    guard();
    const packed = compress ? await gzipText(json, signal) : undefined;
    if (compress) guard();
    const response = await fetch("/visit/" + action, {
      method: "POST", body: packed ?? json, credentials: "same-origin", cache: "no-store", redirect: "error",
      headers: {"Content-Type": "application/json", "X-AgentDemo-Visitor": "1",
        ...(packed ? {"Content-Encoding": "gzip"} : {}),
        ...(viewer ? {"X-AgentDemo-Viewer": viewer} : {}), ...headers},
      signal,
    });
    guard();
    if (response.status === 204) return {response, result: undefined};
    if (action === "leave" && response.ok) throw new VisitError(0, "未能确认服务端退出。");
    const checkEmptyTimeout = action === "text" && response.status === 408;
    const reading = transfer ?? (checkEmptyTimeout ? {signal, limit: snapshotLimit} : undefined);
    if (reading) {
      reader = response.body?.getReader();
      if (!reader && checkEmptyTimeout) throw uploadTimeout();
      if (!reader) throw jsonResponse(response) ? invalid() : interrupted();
      const result = await readTransfer(response, reader, guard, reading, checkEmptyTimeout);
      guard();
      return {response, result};
    }
    if (!jsonResponse(response)) throw interrupted();
    const result = await response.json();
    guard();
    return {response, result};
  }
  let abort: (() => void) | undefined;
  try {
    if (action === "join" || action === "leave") return await changeSession(run);
    if (!transfer && !compress) return await run();
    // A suspended fetch or detached response stream may never settle on its own.
    const cancelled = new Promise<never>((_, reject) => {
      abort = () => reject(signal.reason);
      signal.addEventListener("abort", abort, {once: true});
    });
    const reply = await Promise.race([run(), cancelled]);
    guard();
    return reply;
  } catch (error) {
    if (reader) void reader.cancel().catch(() => {});
    // Body consumption may only throw AbortError after the response headers arrived.
    throw signal.aborted ? signal.reason : error;
  } finally {
    if (abort) signal.removeEventListener("abort", abort);
    reader?.releaseLock();
  }
}

function proofExpiry(value: unknown) {
  if (typeof value !== "string" || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)$/.test(value)) {
    throw invalid();
  }
  const expires = Date.parse(value);
  // Date.parse can silently roll impossible days into the next month.
  if (!Number.isFinite(expires) || new Date(expires).toISOString().slice(0, 19) !== value.slice(0, 19)) throw invalid();
  return expires;
}

export async function checkSession(viewer: string | undefined, signal: AbortSignal): Promise<SessionCheck> {
  const {response, result} = await exchange("state", {}, viewer, {"X-AgentDemo-Check": "1"}, 9000, {signal, limit: 4096});
  if (!response.ok && typeof result?.detail === "string") throw new VisitError(response.status, result.detail);
  // A proxy may strip the check header and return a whole snapshot or a 204.
  if (response.status !== 200 || result?.check !== true || Object.keys(result).length !== 5
    || typeof result.viewer !== "string" || !/^[0-9a-f]{32}$/.test(result.viewer)
    || !validRevision(result.revision) || !validRevision(result.text_revision)
    || result.text_revision > result.revision) throw invalid();
  const expires = proofExpiry(result.expires_at);
  if (viewer && result.viewer !== viewer) throw new VisitError(401, "访客身份已变化，请重新打开页面。");
  if (expires <= Date.now()) throw new VisitError(410, "本次访问已结束。");
  return result;
}

export async function visit<T = Snapshot>(
  action: "state" | "join" | "ask" | "stop" | "text" | "map" | "clear" | "leave",
  body: Record<string, string> = {},
  viewer?: string,
  revision?: number,
  shown?: Snapshot | null,
  recovery?: Recovery,
  uploadSignal?: AbortSignal,
): Promise<T> {
  const usesSource = action === "ask" || action === "map" || action === "text" || action === "clear";
  const checked = viewer && validRevision(revision) ? revision : undefined;
  const since = action === "state" ? checked : undefined;
  // Retain only the completed records declared by this request, never a later UI snapshot.
  const known = new Map<number, Turn>();
  const shownRevision = shown?.revision;
  if (checked !== undefined && shown && shown.viewer === viewer && ["state", "ask", "text", "stop"].includes(action)) {
    for (const turn of shown.turns.slice(-12)) {
      if (validSerial(turn.serial) && completeTurn(turn) && turn.state !== "working") {
        known.set(turn.serial, {...turn, sources: [...turn.sources]});
      }
    }
  }
  const version = action === "state" || usesSource || known.size > 0 ? checked : undefined;
  // Capture the submitted string before the request can outlive its editor.
  const submitted = action === "text" && viewer ? body.text : undefined;
  const compact = since !== undefined || submitted !== undefined;
  const gzip = !!viewer && /^[0-9a-f]{32}$/.test(viewer) && shown?.viewer === viewer &&
    shown.upload_encoding === "gzip" && Date.parse(shown.expires_at) > Date.now();
  const compress = gzip && typeof submitted === "string" && Object.hasOwn(body, "text") && Object.keys(body).length === 1;
  const recovering = action === "state" && recovery;
  const transfer = recovering ? {...recovering, limit: snapshotLimit} :
    action === "text" && uploadSignal ? {signal: uploadSignal, limit: snapshotLimit} : undefined;
  const entering = !viewer && (action === "state" || action === "join");
  const timeout = recovering ? 180000 : action === "text" || entering ? 36000 : 9000;
  const {response, result} = await exchange(action, compress ? {text: submitted} : body, viewer, {
    ...(known.size ? {"X-AgentDemo-Known-Turns": [...known.keys()].join(",")} : {}),
    ...(version !== undefined ? {"X-AgentDemo-Revision": String(version)} : {}),
    ...(compact ? {"X-AgentDemo-Compact": "1"} : {}),
  }, timeout, transfer, compress);
  if (response.status === 204) {
    if (action === "leave" || since !== undefined) return undefined as T;
    throw invalid();
  }
  if (!response.ok) {
    const changed = usesSource && response.status === 409 && result?.code === "text_changed";
    throw new VisitError(response.status, typeof result?.detail === "string"
      ? result.detail : "操作未完成，请稍后再试。", changed ? "text_changed" : undefined);
  }
  if (action === "map") return result;
  if (!Array.isArray(result?.turns) || !Number.isSafeInteger(result.revision) || result.revision < 0
    || !Number.isFinite(Date.parse(result.expires_at)) ||
    (result.text !== undefined && typeof result.text !== "string")) throw invalid();
  if (viewer && result.viewer !== undefined && result.viewer !== viewer) {
    throw new VisitError(401, "访客身份已变化，请重新打开页面。");
  }
  const sameView = result.viewer === viewer && shownRevision !== undefined && result.revision >= shownRevision;
  result.turns = restoreTurns(result.turns, sameView ? known : undefined);
  // Compact replies may omit capabilities. Keep them only with the displayed viewer.
  if (sameView && action !== "join" && gzip && result.upload_encoding === undefined) result.upload_encoding = "gzip";
  // Full text always wins, including normalization by an older host. Missing text
  // needs a matching acknowledgement of this particular opt-in request.
  if (result.text === undefined && (compact || result.text_accepted || result.text_unchanged)) {
    if (!compact || result.viewer !== viewer) throw invalid();
    if (submitted !== undefined && result.text_accepted === true && !result.text_unchanged) {
      return {...result, text: submitted};
    }
    if (since === undefined || result.revision <= since || result.text_unchanged !== true || result.text_accepted) {
      throw invalid();
    }
  }
  return result;
}

export const describe = (error: unknown) => error instanceof VisitError
  ? error.message : "暂时无法连接，邀请人可能已结束访问。";

export function sessionError(error: unknown): error is VisitError & {status: 401 | 410} {
  return error instanceof VisitError && (error.status === 401 || error.status === 410);
}

export async function readDocument(file: File) {
  if (!/\.(txt|md)$/i.test(file.name) || file.size > 48000) {
    throw new Error("请选用不超过 48 KB、12,000 字的 TXT 或 Markdown 文件。");
  }
  let text: string;
  try {
    text = new TextDecoder("utf-8", {fatal: true}).decode(await file.arrayBuffer());
  } catch {
    throw new Error("无法读取，请确认是 UTF-8 编码的文本文件。");
  }
  if (text.includes("\0") || !text.trim()) throw new Error("文件里没有可读的文字。");
  if (Array.from(text).length > 12000) throw new Error("文字超过 12,000 字，请先选取一段再导入。");
  return text;
}
