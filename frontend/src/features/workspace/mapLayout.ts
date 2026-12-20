import {
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  forceX,
  forceY,
  type SimulationNodeDatum,
} from "d3-force";
import type { Topic, MapPoint, MapLine } from "./mapData";

export type Box = { x: number; y: number; w: number; h: number };
export type CloudCaption = { label: string; text: string };
export type CloudWord = Box & { topic: Topic; font: number; label: string; color: string; caption?: CloudCaption };
export type Dot = MapPoint & Box & SimulationNodeDatum & { radius: number; short: string };

const clamp = (v: number, min: number, max: number) => Math.max(min, Math.min(max, v));
const colors = ["iris", "blue", "teal", "rose", "amber", "green"];
const length = (label: string) =>
  Array.from(label).reduce((n, ch) => n + (ch.charCodeAt(0) < 128 ? 0.65 : 1.02), 0);
const shorten = (label: string, max: number) => {
  const chars = Array.from(label);
  if (length(label) <= max) return label;
  let left = max - 1;
  return chars.filter((c) => (left -= length(c)) >= 0).join("") + "…";
};

/** Deterministic centred horizontal spiral packing. Keep a clear target around
 * each label. Never place two click targets in the same rectangle. */
export function cloudLayout(
  topics: Topic[], width: number, height: number, priority = 0, captions?: ReadonlyMap<string, CloudCaption>,
): CloudWord[] {
  // A large central label can leave no horizontal opening for the next name.
  // Retry with slightly tighter typography before allowing lower ranks to fill gaps.
  const keep = Math.min(priority, topics.length);
  for (const scale of [1, 0.88, 0.76, 0.64, 0.52, 0.4]) {
    const result = tryCloud(topics, width, height, keep, scale, captions);
    if (result) return result;
  }
  return tryCloud(topics, width, height, 0, 0.4)!;
}

function tryCloud(
  topics: Topic[], width: number, height: number, keep: number, scale: number, captions?: ReadonlyMap<string, CloudCaption>,
) {
  const result: CloudWord[] = [];
  const small = width < 480;
  const columns = small ? 22 : 50;
  const large = Math.max(14, scale * Math.min(small ? 38 : 57, width * 0.12, height * 0.15));
  const max = topics[0]?.score ?? 1;
  const low = topics[Math.min(topics.length, columns) - 1]?.score ?? 0;
  const gap = small ? 4 : 6;
  const captioned: number[] = [];
  let captionEnd = columns;
  for (let i = 0; i < Math.min(topics.length, columns); i++) {
    const topic = topics[i];
    const maxUnits = scale < 0.55 ? Math.min(12, width / 34) : (small ? 11 : 16);
    const label = shorten(topic.label, maxUnits);
    const intensity = max === low ? 0.46 : Math.sqrt((topic.score - low) / (max - low));
    const font = Math.floor(
      Math.max(
        14,
        Math.min(14 + (large - 14) * (0.75 * intensity + 0.25 / (1 + i / 5)), (width - 42) / length(label)),
      ),
    );
    const caption = i < captionEnd ? captions?.get(topic.id) : undefined;
    if (caption) captioned.push(i);
    const line = caption ? Math.ceil(length(caption.label + " · " + caption.text) * 12) + 12 : 0;
    const w = Math.max(Math.ceil(length(label) * font) + 10, line);
    const h = Math.max(small ? 38 : 30, Math.ceil(font * 1.34) + (caption ? 18 : 0));
    const color = colors[(i * 7 + Math.floor(i / 4)) % colors.length];
    for (let step = 0; step < 1550; step++) {
      const angle = step * 2.399963 + i * 0.84;
      const amp = Math.sqrt(step / 1500);
      const x = Math.round(width * (0.5 + 0.57 * amp * Math.cos(angle)));
      const y = Math.round(height * (0.5 + 0.56 * amp * Math.sin(angle)));
      if (x < w / 2 + 6 || x > width - w / 2 - 6 || y < h / 2 + 4 || y > height - h / 2 - 4) continue;
      if (
        result.some((b) => Math.abs(b.x - x) < (b.w + w) / 2 + gap && Math.abs(b.y - y) < (b.h + h) / 2 + gap)
      )
        continue;
      result.push({ x, y, w, h, topic, label, font, color, caption });
      break;
    }
    if (i < keep && result.length <= i) {
      // Drop one lowest-ranked clue before shrinking any name. Priority words
      // never skip a slot, so the prefix before that clue is already packed.
      const retry = captioned.pop();
      if (retry === undefined) return null;
      captionEnd = retry;
      result.length = retry;
      i = retry - 1;
    }
  }
  return result;
}

/** Settle offline once, then separate rectangular labels. No perpetual force
 * animation or stateful random positioning when the user returns to a space. */
export function graphLayout(
  points: MapPoint[],
  lines: MapLine[],
  width: number,
  height: number,
  path = false,
): Dot[] {
  const compact = width < 520;
  const nodes: Dot[] = points.map((point, i) => {
    const radius = Math.round((compact ? 12 : 14) + point.weight * (compact ? 9 : 13));
    const short = shorten(
      point.kind === "date" && compact
        ? point.label.replace(/^(\d{4})年(\d{1,2})月(\d{1,2})日$/, "$1.$2.$3")
        : point.label,
      compact ? 6.7 : 7.7,
    );
    const angle = i * 2.399963;
    return {
      ...point,
      short,
      radius,
      w: Math.ceil(Math.max(radius * 2 + 10, length(short) * 13 + 12)),
      h: radius * 2 + 28,
      x: width / 2 + Math.cos(angle) * 0.27 * width,
      y: height / 2 + Math.sin(angle) * 0.27 * height,
    };
  });
  if (path) {
    // Read the selected path in order. On phones stagger the columns to
    // preserve enough room for both the circles and their labels.
    const wide = width >= nodes.reduce((w, n) => w + n.w + 12, 0);
    for (const [i, n] of nodes.entries()) {
      const step = (i + 0.5) / nodes.length;
      const offset = i % 2 ? 1 : -1;
      n.x = wide ? step * width : width / 2 + offset * width * 0.21;
      n.y = wide ? height / 2 + offset * height * 0.12 : step * height;
    }
    return separate(nodes, width, height);
  }
  // Give each project its own centre. Propagate its anchor first to evidence
  // and then to entities. Shared subjects stay between their related projects.
  const roots = nodes.filter((n) => n.kind === "space" || n.kind === "project");
  const groups = new Map(roots.map((n, i) => [n.id, new Set([i])]));
  for (let pass = 0; pass < 2; pass++) {
    const next = new Map<string, Set<number>>();
    for (const { from, to, inferred } of lines) {
      if (inferred) continue;
      for (const [a, b] of [
        [from, to],
        [to, from],
      ]) {
        if (groups.has(b) || !groups.has(a)) continue;
        const members = next.get(b) ?? new Set<number>();
        groups.get(a)!.forEach((group) => members.add(group));
        next.set(b, members);
      }
    }
    next.forEach((v, k) => groups.set(k, v));
  }
  const horizontal = width > height;
  const columns =
    roots.length < 2
      ? 1
      : horizontal
        ? Math.ceil(Math.sqrt(roots.length))
        : Math.floor(Math.sqrt(roots.length));
  const rows = Math.max(1, Math.ceil(roots.length / columns));
  const centres = new Map(
    nodes.map((n, i) => {
      const ids = [...(groups.get(n.id) ?? [])];
      const x = ids.length ? ids.reduce((s, x) => s + ((x % columns) + 0.5) / columns, 0) / ids.length : 0.5;
      const y = ids.length
        ? ids.reduce((s, x) => s + (Math.floor(x / columns) + 0.5) / rows, 0) / ids.length
        : 0.5;
      n.x = width * x + Math.cos(i * 2.399963) * 0.12 * width;
      n.y = height * y + Math.sin(i * 2.399963) * 0.13 * height;
      return [
        n.id,
        { x: width * x, y: height * y, strength: roots.includes(n) ? 0.65 : ids.length ? 0.11 : 0.035 },
      ];
    }),
  );
  const link = forceLink<Dot, { source: string | Dot; target: string | Dot }>(
    lines.map((line) => ({ source: line.from, target: line.to })),
  )
    .id((d) => d.id)
    .distance(compact ? 72 : 91)
    .strength(0.74);
  const forces = forceSimulation<Dot>(nodes)
    .force("links", link)
    .force("space", forceManyBody<Dot>().strength(-140))
    .force(
      "clusterX",
      forceX<Dot>((d) => centres.get(d.id)!.x).strength((d) => centres.get(d.id)!.strength),
    )
    .force(
      "clusterY",
      forceY<Dot>((d) => centres.get(d.id)!.y).strength((d) => centres.get(d.id)!.strength),
    )
    .force("radius", forceCollide<Dot>((p) => Math.max(p.w, p.h) / 2 + 7).iterations(3))
    .stop();
  forces.tick(105);
  const bound = (n: Dot) => {
    n.x = clamp(n.x, n.w / 2 + 6, width - n.w / 2 - 6);
    n.y = clamp(n.y, n.h / 2 + 5, height - n.h / 2 - 5);
  };
  nodes.forEach(bound);
  for (let pass = 0; pass < 55; pass++) {
    let moved = false;
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      for (const b of nodes.slice(i + 1)) {
        const dx = a.x - b.x,
          dy = a.y - b.y;
        const overlapX = (a.w + b.w) / 2 + 5 - Math.abs(dx);
        const overlapY = (a.h + b.h) / 2 + 6 - Math.abs(dy);
        if (overlapX <= 0 || overlapY <= 0) continue;
        if (overlapX < overlapY) {
          const change = (Math.sign(dx) || 1) * (overlapX / 2 + 0.5);
          a.x += change;
          b.x -= change;
        } else {
          const change = (Math.sign(dy) || 1) * (overlapY / 2 + 0.5);
          a.y += change;
          b.y -= change;
        }
        bound(a);
        bound(b);
        moved = true;
      }
    }
    if (!moved) break;
  }
  return separate(nodes, width, height);
}

function overlaps(a: Box, b: Box) {
  return Math.abs(a.x - b.x) < (a.w + b.w) / 2 + 3 && Math.abs(a.y - b.y) < (a.h + b.h) / 2 + 3;
}

// Edges of a dense panel can trap colliding labels even after the force
// simulation settles. Try the nearest free rectangle before falling back
// to fitting a grid. Keep every source and its corresponding edges.
function separate(nodes: Dot[], width: number, height: number): Dot[] {
  const placed: Dot[] = [];
  for (const node of nodes) {
    const left = node.w / 2 + 5,
      top = node.h / 2 + 5;
    node.x = clamp(node.x, left, width - left);
    node.y = clamp(node.y, top, height - top);
    if (placed.some((other) => overlaps(other, node))) {
      const candidates = (axis: "x" | "y", len: "w" | "h", min: number, max: number) => {
        const values = [min, max, node[axis]];
        for (const p of placed) {
          const delta = (node[len] + p[len]) / 2 + 4;
          for (const v of [p[axis] - delta, p[axis] + delta]) if (v >= min && v <= max) values.push(v);
        }
        return values;
      };
      const xs = candidates("x", "w", left, width - left);
      const ys = candidates("y", "h", top, height - top);
      let best: { x: number; y: number; cost: number } | undefined;
      for (const x of xs)
        for (const y of ys) {
          const cost = (x - node.x) ** 2 + (y - node.y) ** 2;
          if (best && best.cost <= cost) continue;
          const box = { x, y, w: node.w, h: node.h };
          if (!placed.some((p) => overlaps(box, p))) best = { x, y, cost };
        }
      if (!best) return grid(nodes, width, height);
      node.x = best.x;
      node.y = best.y;
    }
    placed.push(node);
  }
  return nodes;
}

function grid(nodes: Dot[], width: number, height: number) {
  const cols = Math.max(1, Math.round(Math.sqrt(((nodes.length * width) / height) * 0.85)));
  const rows = Math.ceil(nodes.length / cols);
  const cellW = width / cols,
    cellH = height / rows;
  const cells = Array.from({ length: rows * cols }, (_, i) => ({
    x: ((i % cols) + 0.5) * cellW,
    y: (Math.floor(i / cols) + 0.5) * cellH,
  }));
  for (const n of [...nodes].sort((a, b) => b.weight - a.weight)) {
    const d = (p: { x: number; y: number }) => (p.x - n.x) ** 2 + (p.y - n.y) ** 2;
    cells.sort((a, b) => d(a) - d(b));
    const cell = cells.shift()!;
    n.x = cell.x;
    n.y = cell.y;
    n.w = Math.min(n.w, cellW - 7);
    n.h = Math.min(n.h, cellH - 7);
    n.radius = Math.min(n.radius, (n.h - 25) / 2, (n.w - 8) / 2);
    n.short = shorten(n.short, (n.w - 9) / 13);
  }
  return nodes;
}
