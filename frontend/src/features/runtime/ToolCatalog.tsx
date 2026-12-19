import { useEffect, useMemo, useState } from "react";
import { Cable, Check, Hammer, RefreshCw, Search, ShieldCheck } from "lucide-react";
import { getMcpPrompts, getMcpResources, getMcpServers, getTools, refreshMcpServers } from "../../api";
import type { McpServer, ToolManifest } from "../../types";
import { CopyButton } from "../chat/MessageContent";
import { displayLabel } from "./display";
import "./toolCatalog.css";

function status(server: McpServer) {
  if (server.checking) return "正在连接";
  if (server.status === "mock") return "模拟服务";
  if (server.status === "configured") return server.discovered ? "静态目录" : "尚未连接";
  if (server.status === "error") return "连接失败";
  return displayLabel(server.status);
}

type Entry = { title: string; reference: string; needsArgs?: boolean };
function References({ name, refreshing }: { name: string; refreshing: boolean }) {
  const [kind, setKind] = useState<"resource" | "prompt" | null>(null);
  const [items, setItems] = useState<Entry[]>([]);
  const [limit, setLimit] = useState(5);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  async function browse(next: "resource" | "prompt") {
    setError("");
    setItems([]);
    setLimit(5);
    if (kind === next) { setKind(null); return; }
    setKind(next);
    setLoading(true);
    try {
      const entries = next === "resource"
        ? (await getMcpResources(name)).map(r => ({
            title: r.name || r.uri, reference: "@resource(" + name + ") <" + r.uri + ">",
          }))
        : (await getMcpPrompts(name)).map(p => ({
            title: p.name, reference: "@prompt(" + name + ") <" + p.name + ">",
            needsArgs: p.arguments?.some(arg => arg.required),
          }));
      setItems(entries);
    } catch (err) {
      setError(err instanceof Error ? err.message : "读取目录失败，请检查该服务。");
    } finally { setLoading(false); }
  }
  return <>
    <div className="catalog-actions">
      <button type="button" aria-pressed={kind === "resource"} disabled={refreshing || loading}
        onClick={() => void browse("resource")}>资源目录</button>
      <button type="button" aria-pressed={kind === "prompt"} disabled={refreshing || loading}
        onClick={() => void browse("prompt")}>提示词目录</button>
    </div>
    {kind && <div className="catalog-references">
      {error ? <span role="alert">{error}</span>
        : loading ? <span role="status">正在读取目录…</span>
        : items.length === 0 ? <span>这个目录暂时为空。</span>
        : <>
          <span>{items.length} 项 · 复制引用到启用工具的对话中使用</span>
          {items.slice(0, limit).map(item => <div className="catalog-reference" key={item.reference}>
            <span><strong>{item.title}</strong>
              {item.needsArgs ? <small>需要额外参数，暂不支持直接引用</small> : <code>{item.reference}</code>}
            </span>
            {!item.needsArgs && <CopyButton text={item.reference} label={"复制引用 " + item.title}/>}
          </div>)}
          {items.length > limit && <button type="button" onClick={() => setLimit(limit + 10)}>显示更多</button>}
        </>}
    </div>}
  </>;
}

type ToolSetter = (tools: ToolManifest[]) => void;

export function McpServices({ onTools }: { onTools?: ToolSetter }) {
  const [servers, setServers] = useState<McpServer[]>([]);
  const [refreshing, setRefreshing] = useState<Set<string>>(new Set());
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let timer: number | undefined;
    let active = true;
    const poll = async () => {
      try {
        const entries = await getMcpServers();
        if (!active) return;
        setServers(entries);
        if (entries.some(server => server.checking)) {
          timer = window.setTimeout(() => void poll(), 1200);
        }
        if (onTools) {
          const tools = await getTools();
          if (active) onTools(tools);
        }
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "无法载入 MCP 服务");
      } finally { if (active) setLoading(false); }
    };
    void poll();
    return () => { active = false; window.clearTimeout(timer); };
  }, [onTools, revision]);

  async function refresh(name?: string) {
    const key = name ?? "*";
    setError("");
    setRefreshing(prev => new Set([...prev, key]));
    try {
      await refreshMcpServers(name);
      setRevision(prev => prev + 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : "无法刷新 MCP 服务");
    } finally {
      setRefreshing(prev => { const next = new Set(prev); next.delete(key); return next; });
    }
  }

  return <div className="mcp-catalog">
    <div className="section-title">
      <Cable size={17} aria-hidden="true" />
      <h3>MCP 服务</h3>
      {(servers.length > 1 || error) && <button type="button" className="icon-button text-button mcp-refresh"
        onClick={() => void refresh()} disabled={refreshing.size > 0}>刷新全部</button>}
    </div>
    {error && <p role="alert" className="inline-error">{error}</p>}
    {loading ? <p role="status" className="muted">正在读取连接状态…</p>
      : !servers.length && !error ? <p className="muted">当前没有配置 MCP 服务。</p>
      : servers.map(server => {
        const requested = refreshing.has(server.name) || refreshing.has("*");
        const busy = requested || server.checking;
        const disabled = server.status === "disabled";
        const count = server.registered_tool_count ?? server.tool_count;
        return <article className="catalog-connection" key={server.name} aria-label={server.name}>
          <div className="catalog-connection-title">
            <strong>{server.name}</strong>
            <span className={"catalog-status " + server.status} role="status">
              {busy ? "检查中" : status(server)}
            </span>
            {!disabled && <button type="button" className="icon-button" aria-label={"刷新服务 " + server.name}
              title="重新发现此服务的工具" disabled={busy} onClick={() => void refresh(server.name)}>
              <RefreshCw size={15} className={busy ? "spin" : ""} />
            </button>}
          </div>
          <div className="catalog-meta">
            <span>{server.transport}</span>
            <span>{count} 个工具</span>
            {server.discovery_ms != null && <span>发现耗时 {server.discovery_ms} ms</span>}
            {server.protocol_version && <span>协议 {server.protocol_version}</span>}
            {server.discovery_mode === "on-demand" && <span>按需连接</span>}
          </div>
          {server.error && <p className="inline-error">{server.error}</p>}
          {/* Only an explicit refresh invalidates these catalogs. Discovery timestamps can arrive
              after the user has already opened a new directory, or change during unrelated polling. */}
          {!disabled && <References key={requested ? "refreshing" : "available"}
            name={server.name} refreshing={requested}/>}
        </article>;
      })}
  </div>;
}

export function ToolCatalog({ tools, onTools, server }: { tools: ToolManifest[]; onTools: ToolSetter; server?: boolean }) {
  const [query, setQuery] = useState("");
  const [approvalOnly, setApprovalOnly] = useState(false);
  const [limit, setLimit] = useState(12);
  const filtered = useMemo(() => tools.filter(tool =>
    (!approvalOnly || tool.requires_confirmation) &&
    [tool.name, tool.server_name, tool.description, displayLabel(tool.description)].join(" ")
      .toLowerCase().includes(query.trim().toLowerCase())
  ), [tools, query, approvalOnly]);
  return <>
    {!server && <section><McpServices onTools={onTools}/></section>}
    <section className="catalog-tools">
      <div className="section-title">
        <Hammer size={17} aria-hidden="true" /><h3>工具</h3>
        <span role="status">{filtered.length} / {tools.length}</span>
      </div>
      <label className="catalog-search">
        <Search size={16} aria-hidden="true" />
        <input type="search" placeholder="按名称、服务或用途查找" aria-label="查找工具"
          value={query} onChange={e => { setQuery(e.target.value); setLimit(12); }} />
      </label>
      <button type="button" className="catalog-filter" aria-pressed={approvalOnly}
        onClick={() => { setApprovalOnly(!approvalOnly); setLimit(12); }}>
        {approvalOnly ? <Check size={14}/> : <ShieldCheck size={14}/>} 只看需确认的工具
      </button>
      <div className="stack-list">
        {filtered.length === 0 && <p className="muted">没有符合条件的工具。</p>}
        {filtered.slice(0, limit).map(tool => <div className="mini-card" key={tool.name}>
          <div className="history-card-title">
            <strong>{tool.name}</strong>
            <span className="provider-pill">{tool.server_name ? "MCP" : server ? "服务器" : "本机"}</span>
          </div>
          <span>{displayLabel(tool.permission)}{!tool.enabled ? " · 已停用" :
            tool.requires_confirmation ? " · 需确认" : " · 已启用"}</span>
          <p>{displayLabel(tool.description)}</p>
        </div>)}
        {filtered.length > limit && <button type="button" className="secondary-action"
          onClick={() => setLimit(limit + 12)}>显示更多工具</button>}
      </div>
    </section>
  </>;
}
