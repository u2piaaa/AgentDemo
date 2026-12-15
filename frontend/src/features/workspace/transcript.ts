/** Read only the allowlisted text events, never response items or arbitrary nested strings. */
export type VisibleMessage = { role: "user" | "assistant"; content: string };
export type Transcript = {
  platform: "Codex" | "Claude Code";
  created_at?: string;
  messages: VisibleMessage[];
};
type Data = Record<string, unknown>;
function object(x: unknown): Data {
  return x !== null && typeof x === "object" && !Array.isArray(x) ? (x as Data) : {};
}
function field(x: unknown) {
  return typeof x === "string" ? x : "";
}
function blocks(value: unknown, type = "text") {
  if (typeof value === "string") return value.trim();
  if (!Array.isArray(value)) return "";
  return value
    .map(object)
    .filter((b) => b.type === type)
    .map((b) => field(b.text))
    .filter(Boolean)
    .join("\n")
    .trim();
}
function visible(role: VisibleMessage["role"], content: string): VisibleMessage | undefined {
  if (!content || !content.trim()) return;
  if (content.length > 1_000_000 || content.includes("\0"))
    throw new Error("消息过长或包含无效字符，请检查文件。");
  if (
    role === "assistant" &&
    /<\s*\/?\s*(?:[|｜]*DSML[|｜]*)?(?:tool_calls?|invoke|function_call|parameter)\b/i.test(content)
  )
    return;
  if (
    role === "user" &&
    /^\s*<(?:system-reminder|local-command-|command-name|task-notification|permissions instructions|environment_context|turn_aborted|subagent_notification)/i.test(
      content,
    )
  )
    return;
  return { role, content: content.trim() };
}
function codexMessage(event: Data) {
  const modern = event.type === "item_completed";
  const body = modern ? object(event.item) : event;
  const user = body.type === (modern ? "UserMessage" : "user_message");
  if (!user && body.type !== (modern ? "AgentMessage" : "agent_message")) return;
  if (!user && (body.moderation != null || (body.phase != null && body.phase !== "final_answer"))) return;
  const text = modern ? blocks(body.content, user ? "text" : "Text") : field(body.message);
  return visible(user ? "user" : "assistant", text);
}
function claudeMessage(row: Data) {
  if (row.isSidechain || row.isMeta || row.isCompactSummary || row.isSynthetic || row.isApiErrorMessage)
    return;
  if (row.type !== "user" && row.type !== "assistant") return;
  const message = object(row.message);
  if (message.role !== row.type) return;
  if (
    Array.isArray(message.content) &&
    row.type === "user" &&
    message.content.some((b) => object(b).type === "tool_result")
  )
    return;
  return visible(row.type, blocks(message.content));
}
function invalid(): never {
  throw new Error("无法确定单条会话的可见分支，请选择完整的单会话文件。");
}

type Node = { parent: string; message?: VisibleMessage };
export function readTranscript(raw: string): Transcript {
  const codex: VisibleMessage[] = [];
  const nodes = new Map<string, Node>();
  const flat: VisibleMessage[] = [];
  const sessions = new Set<string>();
  let trail = "";
  let previousEvent = "";
  let created_at: string | undefined;
  let codexFile = false;
  let claudeFile = false;
  for (const line of raw.split(/\r?\n/)) {
    if (!line.trim()) continue;
    let row: Data;
    try {
      row = object(JSON.parse(line));
    } catch {
      throw new Error("JSONL 记录不完整，无法安全解析。");
    }
    if (
      !created_at &&
      typeof row.timestamp === "string" &&
      /^\d{4}-\d{2}-\d{2}T/.test(row.timestamp) &&
      Number.isFinite(Date.parse(row.timestamp))
    )
      created_at = new Date(row.timestamp).toISOString();
    if (row.type === "session_meta" || row.type === "event_msg") {
      codexFile = true;
      const payload = object(row.payload);
      if (row.type === "session_meta") {
        if (payload.id) sessions.add(field(payload.id));
        if (sessions.size > 1 || claudeFile) invalid();
        continue;
      }
      if (payload.thread_id) sessions.add(field(payload.thread_id));
      if (sessions.size > 1 || claudeFile) invalid();
      if (payload.type === "thread_rolled_back") {
        let n = payload.num_turns;
        if (typeof n !== "number" || !Number.isSafeInteger(n) || n < 0) invalid();
        while (n > 0 && codex.length) if (codex.pop()?.role === "user") n--;
        if (n) invalid();
        previousEvent = "";
        continue;
      }
      const message = codexMessage(payload);
      if (message) {
        const last = codex.at(-1);
        // Some exports write both the old and new rendering of one event.
        if (!(
          last &&
          last.role === message.role &&
          last.content === message.content &&
          (previousEvent === "item_completed") !== (payload.type === "item_completed")
        ))
          codex.push(message);
        previousEvent = field(payload.type);
      }
    } else if (!row.isSidechain && (row.type === "user" || row.type === "assistant" || row.uuid)) {
      const message = claudeMessage(row);
      if (message) claudeFile = true;
      if (row.sessionId) sessions.add(field(row.sessionId));
      const id = field(row.uuid);
      if (id) {
        if (nodes.has(id)) invalid();
        nodes.set(id, { parent: field(row.parentUuid), message });
        if (message) trail = id;
      } else if (message) flat.push(message);
    }
    if (sessions.size > 1 || (codexFile && claudeFile)) invalid();
  }
  const messages = codexFile ? codex : flat;
  if (trail) {
    if (codexFile || flat.length) invalid();
    const seen = new Set<string>();
    while (trail) {
      const node = nodes.get(trail);
      if (!node || seen.has(trail)) invalid();
      seen.add(trail);
      if (node.message) messages.push(node.message);
      trail = node.parent;
    }
    messages.reverse();
    if (messages[0]?.role !== "user") invalid();
  }
  if (!messages.length)
    throw new Error("未识别到支持的可见问答。请使用 Codex 事件或 Claude Code 的会话 JSONL。");
  if (messages.length > 50000) throw new Error("请分批导入，每次最多 5 万条消息。");
  return { platform: codexFile ? "Codex" : "Claude Code", created_at, messages };
}
