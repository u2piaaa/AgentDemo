import {
  sourcePoint,
  type TopicIndex,
  type MapLine,
  type MapPoint,
  type Topic,
  type MapSource,
} from "./mapData";

export type Connection = {
  end: Topic;
  via?: Topic;
  evidence: MapSource[];
  points: MapPoint[];
  lines: MapLine[];
  shown: number;
};

function route(
  start: Topic,
  end: Topic,
  source: MapSource,
  bridge?: { via: Topic; other: MapSource },
): Connection {
  const evidence = bridge ? [source, bridge.other] : [source];
  const topics = bridge ? [start, bridge.via, end] : [start, end];
  const points: MapPoint[] = [];
  const lines: MapLine[] = [];
  topics.forEach((topic, step) => {
    points.push({
      id: topic.id,
      kind: topic.kind,
      label: topic.label,
      count: topic.connections.size,
      weight: topic === bridge?.via ? 1 : 0.74,
    });
    const row = evidence[step];
    if (!row) return;
    const from = sourcePoint(row.id);
    points.push({ id: from, kind: row.kind, label: row.title, count: 1, weight: 0.44 });
    for (const t of [topic, topics[step + 1]]) {
      lines.push({ from, to: t.id, label: t.connections.get(row.id)!.relation });
    }
  });
  return { end, via: bridge?.via, evidence, points, lines, shown: evidence.length };
}

/** Shortest supported connection: a common source or two sources belonging
 * to one project. Generic words, a shared date/amount and vector proximity
 * cannot link unrelated projects. Never cross a semantic assignment. */
export function connections(index: TopicIndex, key: string) {
  const start = index.nodes.get(key);
  const result = new Map<string, Connection>();
  if (!start) return result;
  const projects = new Map<Topic, MapSource>();

  function explicit(source: MapSource) {
    return (index.perSource.get(source.id) ?? []).filter((t) => !t.connections.get(source.id)?.inferred);
  }
  for (const [id, link] of start.connections) {
    const source = index.bySource.get(id);
    if (link.inferred || !source) continue;
    for (const end of explicit(source)) {
      if (end === start || result.has(end.id)) continue;
      const kind = end.connections.get(id)!.kind;
      if (kind === "space" || kind === "project") projects.set(end, source);
      result.set(end.id, route(start, end, source));
    }
  }
  for (const [via, source] of projects) {
    for (const [id, link] of via.connections) {
      const other = index.bySource.get(id);
      if (!other || other === source || link.inferred || !["space", "project"].includes(link.kind)) continue;
      for (const end of explicit(other)) {
        if (end === start || result.has(end.id)) continue;
        result.set(end.id, route(start, end, source, { via, other }));
      }
    }
  }
  return result;
}
