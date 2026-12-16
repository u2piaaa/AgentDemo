import { useEffect, useMemo, useRef, useState, type PointerEvent } from "react";
import {
  Bookmark,
  BrainCircuit,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Coins,
  FileText,
  Folder,
  Focus,
  Hash,
  Minus,
  Plus,
  Tag,
  UserRound,
  Waypoints,
  type LucideIcon,
} from "lucide-react";
import { hues, names, neighbourhood, type NodeKind, type TopicIndex } from "./mapData";
import { cloudLayout, graphLayout } from "./mapLayout";
import type { Connection } from "./mapConnections";

type Point = { x: number; y: number };
const initial = { x: 0, y: 0, k: 1 };
const symbols: Partial<Record<NodeKind, LucideIcon>> = {
  space: Folder,
  project: Folder,
  person: UserRound,
  amount: Coins,
  date: CalendarDays,
  entity: Tag,
  memory: BrainCircuit,
  episode: Bookmark,
  document: FileText,
  topic: Waypoints,
  tag: Hash,
};

type Props = {
  index: TopicIndex;
  focus: string;
  choose: (key: string) => void;
  view: "cloud" | "graph";
  similar: boolean;
  path?: Connection;
};

export function MapCanvas({ index, focus, choose, view, similar, path }: Props) {
  const graph = view === "graph";
  const stage = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [page, setPage] = useState(0);
  const [lens, setLens] = useState(initial);
  const [positions, position] = useState<Record<string, Point>>({});
  const [hover, highlight] = useState("");
  const pointer = useRef<{ id: number; start: Point; base: Point; dot: string } | null>(null);
  const dragged = useRef(false);
  const { width, height } = size;
  const compact = width < 620;

  useEffect(() => {
    if (!stage.current || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      setSize({ width: Math.floor(width), height: Math.floor(height) });
    });
    observer.observe(stage.current);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    setPage(0);
  }, [index, compact, graph, focus, similar, path]);
  useEffect(() => {
    setLens(initial);
    position({});
    highlight("");
  }, [index, width, height, graph, graph ? focus : "", similar, path, page]);

  const cloud = useMemo(
    () => (!graph && width && height ? cloudLayout(index.all, width, height) : []),
    [graph, index, width, height],
  );
  const model = useMemo(
    () => path ?? neighbourhood(index, focus, similar, compact, page),
    [index, focus, similar, compact, path, page],
  );
  const paging = graph && "paging" in model ? model.paging : null;
  const layout = useMemo(
    () => (graph && width && height ? graphLayout(model.points, model.lines, width, height, !!path) : []),
    [graph, model, width, height, path],
  );
  const dots = useMemo(
    () => new Map(layout.map((n) => [n.id, { ...n, ...positions[n.id] }])),
    [layout, positions],
  );
  const connected = new Set<string>([hover]);
  for (const l of model.lines) {
    if (l.from === hover || l.to === hover) {
      connected.add(l.to);
      connected.add(l.from);
    }
  }
  const clampLens = (next: typeof initial) => ({
    k: next.k,
    x: Math.max((1 - next.k) * width, Math.min(next.x, 0)),
    y: Math.max((1 - next.k) * height, Math.min(next.y, 0)),
  });
  function zoom(by: number, x = width / 2, y = height / 2) {
    setLens((old) => {
      const k = Math.max(1, Math.min(old.k * by, 3.6));
      return clampLens({ k, x: x - ((x - old.x) * k) / old.k, y: y - ((y - old.y) * k) / old.k });
    });
  }
  function down(event: PointerEvent<HTMLDivElement>) {
    if (event.button !== 0 || !event.isPrimary) return;
    dragged.current = false;
    const target = (event.target as Element).closest("button");
    const dot = target?.dataset.dot ?? "";
    const base = dots.get(dot) ?? lens;
    if (!dot && lens.k === 1) return;
    pointer.current = { id: event.pointerId, dot, base, start: { x: event.clientX, y: event.clientY } };
    (target ?? event.currentTarget).setPointerCapture(event.pointerId);
  }
  function move(event: PointerEvent<HTMLDivElement>) {
    const p = pointer.current;
    if (!p || p.id !== event.pointerId) return;
    const dx = event.clientX - p.start.x,
      dy = event.clientY - p.start.y;
    if (Math.hypot(dx, dy) < 5 && !dragged.current) return;
    dragged.current = true;
    const d = dots.get(p.dot);
    if (d) {
      const x = Math.max(d.w / 2, Math.min(p.base.x + dx / lens.k, width - d.w / 2));
      const y = Math.max(d.h / 2, Math.min(p.base.y + dy / lens.k, height - d.h / 2));
      position((old) => ({ ...old, [p.dot]: { x, y } }));
    } else {
      setLens(clampLens({ ...lens, x: p.base.x + dx, y: p.base.y + dy }));
    }
  }
  function reset() {
    setLens(initial);
    position({});
    pointer.current = null;
    dragged.current = false;
  }
  const buttonEvents = (key: string) => ({
    onClick: (event: React.MouseEvent) => {
      if (!dragged.current || event.detail === 0) choose(key);
      dragged.current = false;
    },
    onMouseEnter: () => highlight(key),
    onMouseLeave: () => highlight(""),
    onFocus: (event: React.FocusEvent) => {
      highlight(key);
      if (lens.k > 1 && event.currentTarget.matches(":focus-visible")) {
        const spot = dots.get(key) ?? cloud.find((c) => c.topic.id === key);
        if (spot)
          setLens(clampLens({ k: lens.k, x: width / 2 - spot.x * lens.k, y: height / 2 - spot.y * lens.k }));
      }
    },
    onBlur: () => highlight(""),
  });
  return (
    <div className="map-canvas">
      <div
        className="map-frame"
        ref={stage}
        role="region"
        aria-label={graph ? "知识关系图" : "主题词云"}
        data-zoomed={lens.k > 1}
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={() => {
          pointer.current = null;
        }}
        onPointerCancel={() => {
          pointer.current = null;
          dragged.current = false;
        }}
        onKeyDown={(event) => {
          if (event.key === "Escape") reset();
          if (event.key === "+" || event.key === "=") zoom(1.3);
          if (event.key === "-") zoom(1 / 1.3);
        }}
      >
        <div
          className="map-world"
          style={{ transform: `translate(${lens.x}px, ${lens.y}px) scale(${lens.k})` }}
        >
          {!graph &&
            cloud.map(({ topic: t, label, font, color, x, y, w, h }) => (
              <button
                key={t.id}
                data-hue={color}
                aria-label={`${t.label}，${t.connections.size} 条来源`}
                aria-pressed={focus === t.id}
                title={`${t.label} · ${t.connections.size} 条来源`}
                style={{ left: x, top: y, width: w, height: h, fontSize: font }}
                className="map-word"
                {...buttonEvents(t.id)}
              >
                {label}
              </button>
            ))}
          {graph && (
            <svg className="map-lines" aria-hidden="true" width={width} height={height}>
              {model.lines.map((line) => {
                const a = dots.get(line.from),
                  b = dots.get(line.to);
                if (!a || !b) return null;
                const lit = hover && [a.id, b.id].includes(hover);
                return (
                  <line
                    key={JSON.stringify([a.id, b.id])}
                    x1={a.x}
                    y1={a.y - 10}
                    x2={b.x}
                    y2={b.y - 10}
                    data-state={lit || (path && !hover) ? "lit" : hover ? "muted" : ""}
                    data-inferred={line.inferred}
                  >
                    <title>
                      {a.label} · {line.label} · {b.label}
                    </title>
                  </line>
                );
              })}
            </svg>
          )}
          {graph &&
            [...dots.values()].map((n) => {
              const Icon = symbols[n.kind];
              const primary = n.id === focus;
              return (
                <button
                  key={n.id}
                  data-dot={n.id}
                  data-hue={hues[n.kind]}
                  data-dim={!!hover && !connected.has(n.id)}
                  className="map-dot"
                  aria-pressed={primary}
                  aria-label={`${names[n.kind]} ${n.label}，${n.count} 条来源`}
                  title={`${names[n.kind]} · ${n.label} · ${n.count} 条来源`}
                  style={{ left: n.x, top: n.y, width: n.w, height: n.h }}
                  {...buttonEvents(n.id)}
                >
                  <span data-kind={n.kind} style={{ width: n.radius * 2, height: n.radius * 2 }}>
                    {Icon ? <Icon size={Math.max(15, n.radius)} /> : <Hash size={14} />}
                  </span>
                  <strong>{n.short}</strong>
                </button>
              );
            })}
        </div>
      </div>
      <div className="map-footer">
        <span className="map-legend">
          {graph ? (
            <>
              <span>
                <i />
                有据关联
              </span>
              {path ? (
                <span>关联路径</span>
              ) : (
                model.lines.some((line) => line.inferred) && (
                  <span>
                    <i className="inferred" />
                    语义推测
                  </span>
                )
              )}
              <span>
                图中 {model.shown}
                {paging && paging.total > model.shown ? ` / ${paging.total}` : ""} 个来源
              </span>
            </>
          ) : (
            <span>字号综合来源数量与主题关联度</span>
          )}
        </span>
        {paging && paging.pages > 1 && (
          <div className="map-pages" role="group" aria-label="图中来源翻页">
            <button
              type="button"
              aria-label="上一组来源"
              title="上一组来源"
              disabled={paging.current === 0}
              onClick={() => setPage(paging.current - 1)}
            >
              <ChevronLeft size={16} />
            </button>
            <span aria-live="polite">
              第 {paging.current + 1} / {paging.pages} 页
            </span>
            <button
              type="button"
              aria-label="下一组来源"
              title="下一组来源"
              disabled={paging.current + 1 === paging.pages}
              onClick={() => setPage(paging.current + 1)}
            >
              <ChevronRight size={16} />
            </button>
          </div>
        )}
        <div className="map-zoom">
          <button
            type="button"
            aria-label="缩小"
            title="缩小"
            disabled={lens.k === 1}
            onClick={() => zoom(1 / 1.3)}
          >
            <Minus size={16} />
          </button>
          <output aria-label="缩放比例">{Math.round(lens.k * 100)}%</output>
          <button
            type="button"
            aria-label="放大"
            title="放大"
            disabled={lens.k >= 3.6}
            onClick={() => zoom(1.3)}
          >
            <Plus size={16} />
          </button>
          <button type="button" aria-label="复位视图" title="复位视图" onClick={reset}>
            <Focus size={17} />
          </button>
        </div>
      </div>
    </div>
  );
}
