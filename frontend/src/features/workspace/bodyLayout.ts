import { cloudLayout, graphLayout, type Box } from "./mapLayout";

export type BodyEvidence = {
  item_id: string;
  title: string;
  version: number;
  excerpt: string;
  start: number;
  end: number;
  tags: string[];
};
export type BodyNode = {
  id: string;
  label: string;
  kind: "person" | "house" | "place" | "region" | "event" | "culture" | "object" | "group" | "topic";
  mentions: number;
  matched?: boolean;
  exact?: boolean;
  documents: number;
  score: number;
  evidence: BodyEvidence[];
};
export type BodyEdge = {
  left: string;
  right: string;
  predicate: string;
  inferred: boolean;
  documents: number;
  evidence: BodyEvidence[];
};
export type BodyProjection = { nodes: BodyNode[]; edges: BodyEdge[] };

export const relation = (edge: BodyEdge) => edge.inferred ? "同段出现" : edge.predicate;

// Qualify the extracted predicate, not date-like words from adjacent sentences.
export function officeNote(predicate: string) {
  if (predicate === "时任族长" || predicate === "当时任职于") {
    return "仅说明原文所述时期的职务，任期起止及此后情况需另查。";
  }
  if (predicate === "曾任族长" || predicate === "曾任职于") {
    return "原文说明曾任此职，不能据此判断目前是否在任。";
  }
}

const houseTies = new Set(["分支", "联姻", "结盟", "效忠", "封臣", "联合", "敌对", "宣战"]);
const housePlaces = new Set(["封地", "封地所在", "驻地", "昔日驻地", "来自", "地域关联", "统治", "曾统治"]);

// Group the actual edges in the current projection. Filtering by predicate
// alone would also include e.g. a person's allegiance to the selected house.
export function relationChoices({ nodes, edges }: BodyProjection) {
  const exact = new Set(edges.map(relation));
  const groups = new Map<string, { note: string; edges: BodyEdge[] }>();
  const kinds = new Map(nodes.map(n => [n.id, n.kind]));
  const house = (id: string) => kinds.get(id) === "house";
  const place = (id: string) => kinds.get(id) === "place" || kinds.get(id) === "region";
  function add(name: string, note: string, matches: (edge: BodyEdge) => boolean) {
    if (exact.has(name)) return; // A future literal predicate takes precedence.
    const statements = edges.filter(e => !e.inferred && matches(e));
    if (new Set(statements.map(e => e.predicate)).size > 1) groups.set(name, { note, edges: statements });
  }
  add("历史与期间任职", "", e => !!officeNote(e.predicate));
  add("家族往来", "仅列家族之间的明确关系。",
    e => houseTies.has(e.predicate) && house(e.left) && house(e.right));
  add("家族与地点", "地点关联不代表领有，请核对原词。",
    e => housePlaces.has(e.predicate) && ((house(e.left) && place(e.right)) || (place(e.left) && house(e.right))));
  return { names: [...groups.keys(), ...exact], groups };
}

export function filterProjection(
  data: BodyProjection,
  focus: string,
  kind: string,
  predicate: string,
  explicit: boolean,
): BodyProjection {
  const center = data.nodes.find(n => n.id === focus);
  const others = data.nodes.filter(n => n !== center && (!kind || n.kind === kind));
  const nodes = center ? [center, ...others] : others;
  const ids = new Set(nodes.map(n => n.id));
  const edges = data.edges
    .filter(e => e.left !== e.right && ids.has(e.left) && ids.has(e.right) &&
      (!center || e.left === focus || e.right === focus) &&
      (!explicit || !e.inferred) && (!predicate || relation(e) === predicate))
    .sort((a, b) => Number(a.inferred) - Number(b.inferred));
  // An isolated entity is still useful. Only constrain the node set when
  // specifically visiting neighbours or asking for a particular relation.
  if (!center && !predicate && !explicit) return { nodes, edges };
  const endpoints = new Set(edges.flatMap(e => [e.left, e.right]));
  return { nodes: nodes.filter(n => n === center || endpoints.has(n.id)), edges };
}

// Share the comparator with the inspector. A rare exact match must stay above
// a frequently mentioned longer name containing it.
export const rankNames = (a: BodyNode, b: BodyNode) =>
  Number(!!b.exact) - Number(!!a.exact) || b.score - a.score || b.mentions - a.mentions;

export function bodyCloud(nodes: BodyNode[], focus: string, width: number, height: number) {
  const ordered = [...nodes].sort(rankNames);
  const selected = ordered.find(n => n.id === focus);
  if (selected) ordered.unshift(...ordered.splice(ordered.indexOf(selected), 1));
  const largest = Math.max(1, ...nodes.map(n => n.score));
  const byId = new Map(nodes.map(n => [n.id, n]));
  const words = ordered.map(n => ({
    id: n.id, label: n.label, kind: "word" as const,
    score: Math.sqrt(n === selected || n.exact ? largest : n.score), connections: new Map(),
  }));
  const keep = Math.min(16, Math.max(7, Math.floor(width * height / 18000)));
  const layout = cloudLayout(words, width, height, keep);
  const maxFont = ordered[0]?.exact && layout[0] ? layout[0].font : Infinity;
  return layout.map(({ topic, ...word }) => ({
    ...word, font: Math.min(word.font, maxFont), node: byId.get(topic.id)!,
  }));
}

type Dot = Box & { node: BodyNode; radius: number };
type Line = {
  edge: BodyEdge;
  from: Dot;
  to: Dot;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  badge?: Box;
};

function intersects(a: Box, b: Box, gap: number) {
  return Math.abs(a.x - b.x) < (a.w + b.w) / 2 + gap &&
    Math.abs(a.y - b.y) < (a.h + b.h) / 2 + gap;
}

// Fit an ellipse to the *container*, testing the actual label boxes. Pin
// the selected item at the centre, including on the last page of neighbours.
function orbit(w: number, h: number, count: number) {
  const width = Math.min(117, Math.floor(w / 3));
  const center = { x: w / 2, y: h / 2, w: Math.min(w - 16, width + 14), h: 80 };
  for (let size = Math.min(12, count); size > 0; size--) {
    for (const offset of [0, 0.5]) {
      const slots = [center];
      for (let i = 0; i < size; i++) {
        const theta = ((i + offset) * 2 * Math.PI) / size - Math.PI / 2;
        const box = {
          x: center.x + (w / 2 - width / 2 - 12) * Math.cos(theta),
          y: center.y + (h / 2 - 46) * Math.sin(theta),
          w: width, h: 64,
        };
        if (slots.some(slot => intersects(slot, box, 9))) break;
        slots.push(box);
      }
      if (slots.length > size) return slots;
    }
  }
  return [center];
}

function connectors(dots: Dot[], edges: BodyEdge[], width: number, height: number, selected?: BodyEdge) {
  const byId = new Map(dots.map(d => [d.node.id, d]));
  const lines: Line[] = [];
  const occupied: Box[] = [...dots];
  // Several predicates can describe the same pair. Keep all of them in
  // the inspector, drawing just the selected or strongest one at a time.
  const pairs = new Set<string>();
  const covered = new Set<string>();
  const first: BodyEdge[] = [], extra: BodyEdge[] = [];
  for (const edge of selected ? [selected, ...edges] : edges) {
    if (!byId.has(edge.left) || !byId.has(edge.right)) continue;
    const key = JSON.stringify([edge.left, edge.right].sort());
    if (pairs.has(key)) continue;
    pairs.add(key);
    if (covered.has(edge.left) && covered.has(edge.right)) extra.push(edge);
    else first.push(edge);
    covered.add(edge.left).add(edge.right);
  }
  // Give each endpoint a line before spending space on additional links.
  for (const edge of first.concat(extra).slice(0, Math.floor(dots.length * 1.25))) {
    const from = byId.get(edge.left)!;
    const to = byId.get(edge.right)!;
    const dx = to.x - from.x, dy = to.y - from.y;
    const distance = Math.hypot(dx, dy);
    if (!distance) continue;
    const up = -dy / distance;
    // Clear the 10px focus/hover ring and the SVG tip. An arrow arriving
    // from below must also clear the bottom or side of the one-line label.
    const halo = to.radius + 17;
    const label = up > 0 && (halo + 8) * up + 4 > to.radius
      ? Math.min((to.radius + 26) / up, (to.w / 2 + 6) * distance / Math.abs(dx))
      : 0;
    // Keep room for the 8px marker on the source side of very short links.
    const gap = edge.inferred ? to.radius + 5 + 18 * Math.max(0, up)
      : Math.min(Math.max(halo, label), Math.max(0, distance - from.radius - 12));
    const line: Line = {
      edge, from, to, x1: from.x, y1: from.y - 10,
      x2: to.x - dx * gap / distance, y2: to.y - 10 - dy * gap / distance,
    };
    lines.push(line);
    if (!edge.inferred) occupied.push({ x: line.x2, y: line.y2, w: 12, h: 12 });
  }
  // Reserve every arrowhead before placing any relationship badge.
  for (const line of lines) {
    const { from, to, edge } = line;
    const dx = to.x - from.x, dy = to.y - from.y;
    const w = Math.min(108, 18 + Array.from(relation(edge)).length * 13);
    for (const t of [0.5, 0.38, 0.62]) {
      const badge = { x: from.x + dx * t, y: from.y + dy * t - 10, w, h: 27 };
      if (badge.x < w / 2 + 4 || badge.x > width - w / 2 - 4 ||
        badge.y < 18 || badge.y > height - 18) continue;
      if (!occupied.some(other => intersects(badge, other, 4))) {
        line.badge = badge;
        occupied.push(badge);
        break;
      }
    }
  }
  return lines;
}

// A dense hub can settle against one wall. Re-centre the bounding boxes
// and spread along the available axes without shrinking any hit targets.
function fit(dots: Dot[], width: number, height: number) {
  if (!dots.length) return;
  for (const [axis, span, extent] of [["x", "w", width], ["y", "h", height]] as const) {
    const values = dots.map(d => d[axis]);
    const range = Math.max(...values) - Math.min(...values);
    const free = extent - Math.max(...dots.map(d => d[span])) - 20;
    const scale = range ? Math.max(1, Math.min(1.8, free / range)) : 1;
    const lo = Math.min(...dots.map(d => d[axis] * scale - d[span] / 2));
    const hi = Math.max(...dots.map(d => d[axis] * scale + d[span] / 2));
    for (const d of dots) d[axis] = d[axis] * scale + (extent - lo - hi) / 2;
  }
}

export function bodyGraph(
  { nodes, edges }: BodyProjection,
  focus: string,
  selected: BodyEdge | undefined,
  width: number,
  height: number,
  requested: number,
) {
  let page = 0, pages = 1;
  let dots: Dot[];
  const center = nodes.find(n => n.id === focus);
  if (center) {
    const neighbours = nodes.filter(n => n !== center);
    const slots = orbit(width, height, neighbours.length);
    const capacity = Math.max(1, slots.length - 1);
    pages = Math.max(1, Math.ceil(neighbours.length / capacity));
    const target = selected
      ? neighbours.findIndex(n => n.id === selected.left || n.id === selected.right)
      : -1;
    page = target < 0 ? Math.max(0, Math.min(pages - 1, requested)) : Math.floor(target / capacity);
    const start = page * capacity;
    const visible = [center, ...neighbours.slice(start, start + capacity)];
    dots = visible.map((node, i) => ({ node, ...slots[i], radius: i ? 18 : 26 }));
  } else {
    const byId = new Map(nodes.map(n => [n.id, n]));
    const limit = Math.max(5, Math.min(21, Math.floor(width * height / 15000)));
    const priority = new Set<string>();
    // Prefer a few prominent terms and the endpoints of strong connections.
    nodes.slice(0, Math.ceil(limit / 3)).forEach(n => priority.add(n.id));
    for (const edge of edges) priority.add(edge.left).add(edge.right);
    nodes.forEach(n => priority.add(n.id));
    const overview = [...priority].slice(0, limit);
    const visible = selected && (!overview.includes(selected.left) || !overview.includes(selected.right))
      ? [...new Set([selected.left, selected.right, ...overview])].slice(0, limit)
      : overview;
    const links = edges.filter(e => visible.includes(e.left) && visible.includes(e.right));
    const high = Math.max(1, ...nodes.map(n => n.score));
    dots = graphLayout(
      visible.map(id => {
        const node = byId.get(id)!;
        return { id, label: node.label, count: node.documents, kind: "topic", weight: Math.sqrt(Math.max(0, node.score) / high) };
      }),
      links.map(edge => ({ from: edge.left, to: edge.right, label: relation(edge), inferred: edge.inferred })),
      width, height,
    ).map(dot => ({ ...dot, node: byId.get(dot.id)! }));
    fit(dots, width, height);
  }
  return { dots, links: connectors(dots, edges, width, height, selected), page, pages };
}
