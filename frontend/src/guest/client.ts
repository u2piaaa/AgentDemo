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
  expires_at: string;
  local: boolean;
  external: boolean;
  turns: Turn[];
  revision: number;
  text?: string;
  text_unchanged?: true;
};
export type Fact = {
  phrase: string;
  kind: string;
  links: {label: string; kind: string}[];
};

export class VisitError extends Error {
  constructor(public status: number, message: string, public code?: "text_changed") { super(message); }
}

const invalid = () => new VisitError(0, "无法核对访问状态，请检查当前地址。");
const validSerial = (value: unknown): value is number =>
  typeof value === "number" && Number.isInteger(value) && value > 0 && value < 1e12;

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

// This entry deliberately has no dependency on the desktop API or its browser storage.
export async function visit<T = Snapshot>(
  action: "state" | "join" | "ask" | "stop" | "text" | "map" | "clear" | "leave",
  body: Record<string, string> = {},
  viewer?: string,
  revision?: number,
  shown?: Snapshot | null,
): Promise<T> {
  // The host accepts at most twelve decimal digits as a synchronized version.
  const usesSource = action === "ask" || action === "map" || action === "text" || action === "clear";
  const checked = viewer && revision !== undefined && Number.isInteger(revision)
    && revision >= 0 && revision < 1e12 ? revision : undefined;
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
  const transfer = action === "text" || (action === "state" && !viewer);
  const signal = AbortSignal.timeout(transfer ? 36000 : 9000);
  const response = await fetch(`/visit/${action}`, {
    method: "POST",
    body: JSON.stringify(body),
    credentials: "same-origin",
    cache: "no-store",
    redirect: "error",
    headers: {"Content-Type": "application/json", "X-AgentDemo-Visitor": "1",
      ...(viewer ? {"X-AgentDemo-Viewer": viewer} : {}),
      ...(known.size ? {"X-AgentDemo-Known-Turns": [...known.keys()].join(",")} : {}),
      ...(version !== undefined ? {"X-AgentDemo-Revision": String(version)} : {}),
      ...(compact ? {"X-AgentDemo-Compact": "1"} : {})},
    signal,
  });
  if (response.status === 204 && (action === "leave" || since !== undefined)) return undefined as T;
  if (action === "leave" && response.ok) throw new VisitError(0, "未能确认服务端退出。");
  if (!response.headers.get("content-type")?.startsWith("application/json")) {
    throw new VisitError(0, "连接暂时中断，请确认邀请人的客户端和隧道仍在运行。");
  }
  const result = await response.json().catch(error => {
    // Body consumption may only throw AbortError after the response headers arrived.
    throw signal.aborted ? signal.reason : error;
  });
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
