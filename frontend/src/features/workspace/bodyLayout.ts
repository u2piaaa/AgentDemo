import { cloudLayout, graphLayout, type Box, type CloudCaption } from "./mapLayout";
import { validSource } from "./bodyLink";

export type BodyEvidence = {
  item_id: string;
  title: string;
  version: number;
  excerpt: string;
  start: number;
  end: number;
  tags: string[];
};
const facts = ["家徽", "驻地", "族语"] as const;
const articleTopics = ["家徽", "族语", "领地", "人物", "史事", "文化", "器物"] as const;
type HouseFact = {
  predicate: typeof facts[number];
  value: string;
  evidence: BodyEvidence;
  alternatives: boolean;
};
export type BodyNode = {
  id: string;
  label: string;
  kind: "person" | "house" | "place" | "region" | "event" | "culture" | "object" | "group" | "topic";
  mentions: number;
  matched?: boolean;
  exact?: boolean;
  context_only?: boolean;
  context_for?: string;
  documents: number;
  score: number;
  evidence: BodyEvidence[];
  house_facts?: HouseFact[];
  article_passages?: { topic: typeof articleTopics[number]; evidence: BodyEvidence }[];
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
  if (predicate === "曾任族长" || predicate === "曾任职于" || predicate === "曾任家族骑士") {
    return "原文说明曾任此职，不能据此判断目前是否在任。";
  }
}

const kinship = new Set(["父亲", "母亲", "儿子", "女儿", "子女", "配偶", "兄弟", "姐妹", "收养", "抚养"]);
const regionalBelief = new Set(["主要信仰", "居民信奉", "居民曾信奉", "多数居民信奉", "多数居民曾信奉"]);
const houseTies = new Set(["分支", "联姻", "结盟", "效忠", "封臣", "联合", "敌对", "宣战"]);
const housePlaces = new Set(["封地", "封地所在", "驻地", "昔日驻地", "来自", "地域关联", "统治", "曾统治"]);
const personToHouse = new Set([
  "出身于", "隶属于", "曾隶属于", "当时隶属于", "家族骑士", "曾任家族骑士", "加入", "选择加入", "任职于", "曾任职于", "时任族长", "曾任族长",
]);
const houseToPerson = new Set(["族长", "现任族长"]);
const allegiance = new Set(["效忠", "封臣", "结盟", "敌对"]);
const personalItems = new Set(["使用过", "曾手持", "曾持有", "交付", "收到", "获赠", "赠出"]);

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
  add("亲属与抚养", "收养或抚养不能证明血缘关系。", e =>
    kinds.get(e.left) === "person" && kinds.get(e.right) === "person" && kinship.has(e.predicate));
  add("人物与家族", "效忠或任职不代表血缘关系。", e => {
    // Current heads are recorded as house → person. Former or dated
    // roles point the other way. Never reverse an edge to fit a group.
    if (kinds.get(e.left) === "person" && house(e.right)) return personToHouse.has(e.predicate) || allegiance.has(e.predicate);
    if (house(e.left) && kinds.get(e.right) === "person") return houseToPerson.has(e.predicate) || allegiance.has(e.predicate);
    return false;
  });
  add("家族往来", "仅列家族之间的明确关系。",
    e => houseTies.has(e.predicate) && house(e.left) && house(e.right));
  add("家族与地点", "地点关联不代表领有，请核对原词。",
    e => housePlaces.has(e.predicate) && ((house(e.left) && place(e.right)) || (place(e.left) && house(e.right))));
  add("地方史与人文", "居民参战不等于当地发生战事。信仰范围以原文为准。", e => {
    if (e.predicate === "发生于") return kinds.get(e.left) === "event" && place(e.right);
    if (e.predicate === "居民参与") return place(e.left) && kinds.get(e.right) === "event";
    if (e.predicate === "起源于") return kinds.get(e.left) === "culture" && place(e.right);
    return place(e.left) && kinds.get(e.right) === "culture" && regionalBelief.has(e.predicate);
  });
  add("家徽与族语", "", e => house(e.left) && (
    (e.predicate === "家徽" && kinds.get(e.right) === "object") ||
    (e.predicate === "族语" && kinds.get(e.right) === "culture")
  ));
  add("器物持有与使用", "使用或交接不能证明当前归属。", e => {
    if (kinds.get(e.right) !== "object") return false;
    const actor = kinds.get(e.left);
    if (e.predicate === "持有") return actor === "person" || actor === "house" || actor === "group";
    if (e.predicate === "祖传器物" || e.predicate === "昔日祖传器物") return actor === "house";
    return actor === "person" && personalItems.has(e.predicate);
  });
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

export type CloudFragment = { evidence: BodyEvidence; labels: string[] };

// Only group a fragment when its cited house is also a visible result.
// With no search term, use the server's reference and verify its suffix.
export function cloudMatches(nodes: BodyNode[], query: string, kind = "") {
  const normalize = (text: string) => text.normalize("NFKC").trim().replace(/\s+/g, " ").toLowerCase();
  const term = normalize(query);
  if (!term && kind !== "house") return { nodes };
  const cited = (e: BodyEvidence, text: string) => e.item_id && e.title?.trim() && e.version > 0 && e.start >= 0 &&
    e.end > e.start && e.excerpt && normalize(e.excerpt).includes(text);
  const houses = nodes.filter(n => n.kind === "house" && !n.context_only);
  if (term && !houses.some(n => n.exact === true && normalize(n.label) === term &&
    n.evidence.some(e => cited(e, term)))) return { nodes };
  const anchors = new Map(houses.map(n => [n.id, n]));
  const excerpts = new Map<string, CloudFragment>();
  const visible = nodes.filter(n => {
    if (n.context_only !== true || n.kind !== "house" || n.exact) return true;
    const label = normalize(n.label);
    let keyword = query;
    if (!term) {
      const anchor = n.context_for && anchors.get(n.context_for);
      if (!anchor || anchor.id === n.id || !/^house:.+/.test(anchor.id)) return true;
      const name = normalize(anchor.label);
      if (!name || name === label || !label.endsWith(name) || !anchor.evidence.some(e => cited(e, name))) return true;
      keyword = anchor.label;
    } else if (!label.includes(term)) return true;
    const sources = n.evidence.filter(e => cited(e, term || label));
    for (const evidence of sources) {
      const key = [evidence.item_id, evidence.version, evidence.start, evidence.end].join("/");
      const previous = excerpts.get(key);
      if (!previous) excerpts.set(key, { evidence, labels: [keyword] });
      else if (!previous.labels.includes(keyword)) previous.labels.push(keyword);
    }
    return !sources.length;
  });
  return excerpts.size ? { nodes: visible, fragments: { query, sources: [...excerpts.values()] } } : { nodes };
}

function readable(e: BodyEvidence) {
  return !!e && validSource(e) && e.title?.trim() && e.excerpt?.trim() && Number.isInteger(e.start) &&
    e.start >= 0 && e.end === e.start + Array.from(e.excerpt).length;
}

const areaTopics = ["史事", "文化", "领地", "人物", "器物"] as const;
const readingOrder: Partial<Record<BodyNode["kind"], readonly (typeof articleTopics[number])[]>> = {
  house: articleTopics, region: areaTopics, place: areaTopics,
  person: ["史事", "人物", "器物", "领地", "文化"],
  object: ["人物", "器物", "史事", "文化", "领地"],
  event: ["人物", "领地", "史事", "文化", "器物"],
};

// Same-title articles are reading leads, separate from entity descriptions
// and relationships. The passage itself may discuss another subject.
export function articleReadings(node: BodyNode) {
  const rows = node.article_passages;
  const topics = readingOrder[node.kind];
  if (!topics || !rows?.length) return [];
  const legacyHouse = node.kind === "house" && !node.id.includes(":") && node.id.trim();
  if (!legacyHouse && (!node.id.startsWith(node.kind + ":") || !node.id.slice(node.kind.length + 1).trim())) return [];
  return topics.flatMap(topic => {
    const sources = rows.filter(row => row.topic === topic && readable(row.evidence))
      .slice(0, 2).map(row => row.evidence);
    return sources.length ? [{ topic, sources }] : [];
  });
}

// Only expose verbatim, independently cited descriptions. Neighbour edges
// and the general mention excerpts need not include the defining sentence.
export function houseClues(node: BodyNode) {
  const records = node.house_facts;
  if (node.kind !== "house" || !records?.length) return [];
  return facts.flatMap(predicate => {
    const rows = records.filter(row => row.predicate === predicate);
    const readings: HouseFact[] = [];
    for (const row of rows) {
      const { value, evidence: e } = row;
      if (!value?.trim() || !readable(e) || !e.excerpt.includes(value)) continue;
      if (!readings.some(item => item.value === value)) readings.push(row);
      if (readings.length === 2) break;
    }
    const alternatives = readings.length > 1 || rows.some(row => row.alternatives);
    return readings.length ? [{ predicate, readings, alternatives }] : [];
  });
}

const graphemes = typeof Intl.Segmenter === "function" ? new Intl.Segmenter() : null;
// Preserve a continuous piece of the source. In “a bronze bell on a blue
// field” the field is the background. The unabridged clue remains in the card.
function emblemSubject(text: string, limit: number): string | undefined {
  const ground = /\s+(?:set )?(?:on|upon|against|over)\s+\S/i.exec(text);
  if (!ground) return;
  const before = text.slice(0, ground.index);
  // A participle can come before the subject (“a flying bird”) as well
  // as after it (“a bird flying”). Only stop once a noun can precede it.
  const qualifiers = /\s+(?:with|carrying|holding|bearing|flying|breathing|standing|running)(?=\s|$)/gi;
  const detail = Array.from(before.matchAll(qualifiers)).find(m => !/^(?:a|an|the)$/i.test(before.slice(0, m.index)));
  const part = before.slice(0, detail?.index).replace(/[,;:\s]+$/, "");
  // Inverted descriptions and compound fields can put the motif at the end.
  if (!part || /^(?:a|an|the|on|upon|against|over)$|\b(?:field|background|ground)\b|[,;:]/i.test(part)) return;
  if (part.length < limit) return part + "…";
  const words = part.match(/\S+$/);
  if (!words) return;
  // Prefer an intact final noun, with its nearest modifier if it also fits.
  const tail = part.slice(2 - limit);
  const boundary = /\s/.test(part.at(1 - limit)!) ? 0 : tail.search(/\s/);
  const whole = boundary < 0 ? "" : tail.slice(boundary).trimStart();
  if (whole) return "…" + whole + "…";
  // A word that does not fit is more recognizable by its start.
  return words.index ? "…" + words[0].slice(0, limit - 2) + "…" : part.slice(0, limit - 1) + "…";
}

function shortClue({ predicate, value }: HouseFact) {
  const text = value.trim();
  // Keep complete graphemes and signal omissions at each truncated end.
  const chars = graphemes ? Array.from(graphemes.segment(text), part => part.segment) : Array.from(text);
  const limit = /^[\x20-\x7e]+$/.test(text) ? 13 : 8;
  if (chars.length <= limit) return text;
  if (predicate === "家徽") {
    if (limit === 13) {
      const subject = emblemSubject(text, limit);
      if (subject) return subject;
    }
    const tail = chars.slice(-limit + 1).join("");
    if (limit === 8) {
      // Skip stranded particles, partial color names and counting words.
      const motif = tail.replace(/^(?:[\u3400-\u9fff]{0,2}色的|上的|的)?(?:一[只隻头頭匹面])?/, "");
      if (motif !== tail && Array.from(motif).length >= 2) return "…" + motif;
    }
    const clipped = /[a-z'-]/i.test(chars.at(-limit)!) ? tail.replace(/^[a-z'-]+\s+/i, "") : tail;
    return "…" + (clipped.trimStart() || tail);
  }
  const head = chars.slice(0, limit - 1).join("");
  const clipped = /[a-z'-]/i.test(chars[limit - 1]) ? head.replace(/\s+[a-z'-]+$/i, "") : head;
  return (clipped.trimEnd() || head) + "…";
}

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
  const captions = new Map<string, CloudCaption>();
  const maxHints = width < 300 ? 1 : width < 480 ? 2 : 4;
  for (const node of ordered) {
    const clue = houseClues(node).find(c => !c.alternatives);
    if (!clue) continue;
    captions.set(node.id, { label: clue.predicate, text: shortClue(clue.readings[0]) });
    if (captions.size >= maxHints) break;
  }
  const layout = cloudLayout(words, width, height, keep, captions);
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
