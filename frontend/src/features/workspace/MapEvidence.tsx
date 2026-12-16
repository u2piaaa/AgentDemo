import { useState } from "react";
import { ArrowUpRight, BookOpen, ChevronRight, MessageSquarePlus, Network, X } from "lucide-react";
import { useWorkspace } from "./Workspace";
import { SearchBox } from "./Shared";
import type { Connection } from "./mapConnections";
import { names, related, sourceId, sourcePoint, type TopicIndex, type MapSource } from "./mapData";
import { dateLabel, selectionOptions } from "./types";

export function Evidence({
  index,
  focus,
  choose,
  space,
  similar,
  view,
  routes,
  path,
  connect,
  draft,
}: {
  draft: boolean;
  routes: Map<string, Connection>;
  path?: Connection;
  connect: (key: string) => void;
  index: TopicIndex;
  focus: string;
  choose: (id: string) => void;
  space: string;
  similar: boolean;
  view: string;
}) {
  const { navigate, open, options, compose, focusHistory } = useWorkspace();
  const [needle, setNeedle] = useState("");
  const [more, show] = useState(10);
  const current = index.nodes.get(focus);
  const source = index.bySource.get(sourceId(focus));
  const matches = path?.evidence ?? related(index, focus, similar);
  const filtered = needle.trim()
    ? matches.filter((s) => (s.title + " " + s.preview).toLowerCase().includes(needle.toLowerCase().trim()))
    : matches;
  const title = current?.label ?? source?.title;
  const anchor = source ?? (matches.length === 1 ? matches[0] : undefined);
  const place = anchor?.links.filter((l) => l.space_id && !l.inferred);
  const contextSpace = [current, path?.via, path?.end].find((t) => t?.kind === "space");
  const selectedSpace = contextSpace
    ? contextSpace.id.slice(2)
    : space || (place?.length === 1 ? place[0].space_id : "");
  const subject =
    source?.kind === "memory"
      ? (source.links.find((t) => t.kind === "project" || (t.kind === "space" && !t.inferred))?.label ?? "") +
        source.title
      : title;
  function ask() {
    if (draft) return;
    if (source && source.kind !== "memory") {
      compose(selectionOptions(options, [source.id]), `请根据《${source.title}》梳理要点并标明来源。`);
      return;
    }
    let question = subject
      ? source
        ? `${subject}的具体记录是什么？请列出依据。`
        : `关于「${subject}」，有哪些已确认的信息？请列出依据。`
      : "";
    if (path && current) {
      const endpoints = [current, path.end];
      const ownerIndex = endpoints.findIndex((t) => t.kind === "person");
      const other = ownerIndex === 0 ? 1 : 0;
      if (
        path.via &&
        ownerIndex >= 0 &&
        path.evidence.every((s) => s.kind === "memory") &&
        path.evidence[ownerIndex].title === "负责人" &&
        ["amount", "date", "entity"].includes(endpoints[other].kind)
      ) {
        question = `${endpoints[ownerIndex].label}负责的项目${path.evidence[other].title}是什么？请列出两条依据。`;
      } else if (path.evidence.every((s) => s.kind !== "memory")) {
        compose(
          selectionOptions(
            options,
            path.evidence.map((s) => s.id),
          ),
          `「${current.label}」和「${path.end.label}」有什么联系？请列出原文。`,
        );
        return;
      } else {
        question = `关于「${path.via?.label ?? current.label}」，${current.label}和${path.end.label}有什么联系？请列出原文。`;
      }
    }
    compose(
      {
        ...options,
        remember: false,
        semantic: false,
        scope: selectedSpace
          ? { mode: "spaces", space_ids: [selectedSpace], edition: "current" }
          : { mode: "universal", space_ids: [], edition: "current" },
      },
      question,
    );
  }
  function inspect(item: MapSource) {
    if (draft) return choose(sourcePoint(item.id));
    if (item.kind === "memory") navigate("memories", item.id);
    else open({ type: "detail", id: item.id, version: item.revision, query: needle || current?.label });
  }
  function reason(row: MapSource) {
    if (path) {
      const i = path.evidence.indexOf(row);
      return `依据 ${i + 1} · ${path.points[i * 2].label} 与 ${path.points[i * 2 + 2].label}`;
    }
    if (current) return current.connections.get(row.id)?.relation;
    if (!source || source.id === row.id) return;
    const link = index.perSource.get(source.id)?.find((t) => t.kind !== "space" && t.connections.has(row.id));
    if (link) return "共同提及 " + link.label;
    const edge = index.data.similar.find(
      (s) => (s.left === source.id && s.right === row.id) || (s.right === source.id && s.left === row.id),
    );
    return edge && similar ? "语义相似 " + Math.round(edge.score * 100) + "%" : undefined;
  }
  return (
    <section className="map-inspector" aria-label="关联依据">
      <header>
        <div aria-live="polite">
          <span>{current ? names[current.kind] : source ? names[source.kind] : "探索"}</span>
          <h3>{title ?? (draft ? "试画结果" : "近期来源")}</h3>
        </div>
        {focus && (
          <button
            className="icon-button"
            title="取消筛选"
            aria-label="取消主题筛选"
            onClick={() => choose("")}
          >
            <X size={17} />
          </button>
        )}
      </header>
      {focus ? (
        <>
          {!draft && (
            <div className="map-ask">
              <button className="text-link" onClick={ask}>
                <MessageSquarePlus size={15} />
                {path
                  ? "根据路径提问"
                  : source && source.kind !== "memory"
                    ? "用这份资料提问"
                    : selectedSpace
                      ? "在该空间提问"
                      : "在通用中提问"}
              </button>
              {selectedSpace && current?.kind === "space" && (
                <button className="text-link" onClick={() => navigate("spaces", selectedSpace)}>
                  打开空间
                  <ArrowUpRight size={14} />
                </button>
              )}
            </div>
          )}
          {current && routes.size > 0 && (
            <label className="map-connect">
              查找关联
              <select
                aria-label="选择关联终点"
                value={path?.end.id ?? ""}
                onChange={(e) => connect(e.target.value)}
              >
                <option value="">选择关联终点</option>
                {index.all
                  .filter((t) => routes.has(t.id))
                  .map((t) => (
                    <option key={t.id} value={t.id}>
                      {names[t.kind]} · {t.label}
                    </option>
                  ))}
              </select>
            </label>
          )}
          {path ? (
            <div className="map-route" role="status">
              <strong>
                {path.points
                  .filter((_, i) => i % 2 === 0)
                  .map((p) => p.label)
                  .join(" → ")}
              </strong>
              <p>{path.via ? `两条来源都关联到“${path.via.label}”` : "同一条来源同时提及两者"}</p>
              <button className="text-link" onClick={() => connect("")}>
                退出路径
              </button>
            </div>
          ) : (
            <SearchBox label="在关联来源中搜索" value={needle} change={setNeedle} />
          )}
        </>
      ) : (
        <p className="muted">
          点击{view === "graph" ? "节点" : "主题"}查看依据，
          {draft ? "只显示本次试画的内容。" : "选择来源可定位到原文。"}
        </p>
      )}
      <p className="map-count" role="status">
        {focus ? "相关来源" : "全部来源"} · {filtered.length}
      </p>
      <div className="map-source-list">
        {filtered.slice(0, more).map((s) => {
          const why = reason(s);
          const pinned = source?.id === s.id;
          const topics = index.perSource.get(s.id) ?? [];
          return (
            <article key={s.id} data-pinned={pinned}>
              <button
                className="map-evidence"
                onClick={() => inspect(s)}
                aria-label={
                  draft ? `查看试画关联 ${s.title} ${s.preview}` : `打开${names[s.kind]} ${s.title}`
                }
              >
                <span>
                  {draft ? `试画 · ${s.title}` : `${names[s.kind]} · ${dateLabel(s.updated_at)}`}
                  <ChevronRight size={14} />
                </span>
                <strong>{s.kind === "memory" ? s.preview : s.title}</strong>
                {s.preview && s.kind !== "memory" && <small>{s.preview}</small>}
              </button>
              {why && <p className="muted">{why}</p>}
              {pinned && (
                <div className="map-link-list">
                  {topics.map((t) => (
                    <button key={t.id} onClick={() => choose(t.id)}>
                      <small>{t.connections.get(s.id)?.relation}</small> {t.label}
                    </button>
                  ))}
                </div>
              )}
              {!draft && (
                <div className="row-actions">
                  {!pinned && (
                    <button className="text-link" onClick={() => choose(sourcePoint(s.id))}>
                      <Network size={14} />
                      查看关联
                    </button>
                  )}
                  {s.conversation_id && s.message_id && (
                    <button
                      className="text-link"
                      onClick={() => {
                        focusHistory({
                          id: s.conversation_id!,
                          first: s.message_id,
                          last: s.message_id,
                          query: "",
                        });
                        navigate("history");
                      }}
                    >
                      <BookOpen size={14} />
                      对话原文
                    </button>
                  )}
                  {s.kind === "memory" && (
                    <button className="text-link" onClick={() => inspect(s)}>
                      查看记忆
                    </button>
                  )}
                </div>
              )}
            </article>
          );
        })}
        {filtered.length > more && (
          <button className="text-link" onClick={() => show(more + 15)}>
            显示更多来源
          </button>
        )}
        {!filtered.length && <p className="muted">未找到匹配的来源。</p>}
      </div>
    </section>
  );
}
