export type Turn = {
  id: string;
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
};
export type Fact = {
  phrase: string;
  kind: string;
  links: {label: string; kind: string}[];
};

export class VisitError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

// This entry deliberately has no dependency on the desktop API or its browser storage.
export async function visit<T = Snapshot>(
  action: "state" | "join" | "ask" | "stop" | "text" | "map" | "clear" | "leave",
  body: Record<string, string> = {},
  viewer?: string,
  revision?: number,
): Promise<T> {
  const response = await fetch(`/visit/${action}`, {
    method: "POST",
    body: JSON.stringify(body),
    credentials: "same-origin",
    cache: "no-store",
    redirect: "error",
    headers: {"Content-Type": "application/json", "X-AgentDemo-Visitor": "1",
      ...(viewer ? {"X-AgentDemo-Viewer": viewer} : {}),
      ...(viewer && action === "state" && revision !== undefined && revision >= 0
        ? {"X-AgentDemo-Revision": String(revision)} : {})},
    signal: AbortSignal.timeout(9000),
  });
  if (response.status === 204 && (action === "leave" || (action === "state" && viewer
    && revision !== undefined && revision >= 0))) return undefined as T;
  if (action === "leave" && response.ok) throw new VisitError(0, "未能确认服务端退出。");
  if (!response.headers.get("content-type")?.startsWith("application/json")) {
    throw new VisitError(0, "连接暂时中断，请确认邀请人的客户端和隧道仍在运行。");
  }
  const result = await response.json();
  if (!response.ok) {
    throw new VisitError(response.status, typeof result?.detail === "string"
      ? result.detail : "操作未完成，请稍后再试。");
  }
  if (action !== "map" && (!Array.isArray(result.turns) || !Number.isFinite(result.revision)
    || !Number.isFinite(Date.parse(result.expires_at)))) {
    throw new VisitError(0, "无法核对访问状态，请检查当前地址。");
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
