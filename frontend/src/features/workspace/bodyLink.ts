import type { BodyNode } from "./bodyLayout";

export type BodySource = { item_id: string; version: number };
export type BodyEntry = { view: "cloud" | "graph"; kind: string; tag: string; focus: string; source?: BodySource };

const kinds: Record<BodyNode["kind"], true> = {
  house: true, person: true, place: true, region: true, event: true, object: true,
  culture: true, group: true, topic: true,
};
const uuid = /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/;
export const validSource = ({ item_id, version }: BodySource) =>
  uuid.test(item_id) && Number.isInteger(version) && version > 0 && version <= 2147483647;
const clean = (value: string, length: number) =>
  Array.from(value).length <= length && !/[\p{Cc}\p{Cs}\uFFFD]/u.test(value);

// Place only the requested view in the fragment. Never copy location.search,
// the current browser URL, free-form input, document fragments or authentication data.
export function bodyLink(space: string, entry: BodyEntry) {
  if (!uuid.test(space)) return "";
  const params = new URLSearchParams({ view: entry.view });
  if (entry.tag) params.set("tag", entry.tag);
  if (entry.kind) params.set("kind", entry.kind);
  if (entry.focus) params.set("focus", entry.focus);
  if (entry.source) {
    if (!validSource(entry.source)) return "";
    params.set("item_id", entry.source.item_id);
    params.set("item_version", String(entry.source.version));
  }
  return "#map/" + space + "/body?" + params;
}

export function bodyEntry(fragment: string, space: string): BodyEntry | undefined {
  const prefix = "#map/" + space + "/body?";
  if (!uuid.test(space) || fragment.length > 3000 || !fragment.startsWith(prefix)) return;
  const params = new URLSearchParams(fragment.slice(prefix.length));
  for (const key of params.keys()) {
    if (!["view", "tag", "kind", "focus", "item_id", "item_version"].includes(key) || params.getAll(key).length !== 1) return;
  }
  const view = params.get("view");
  const kind = params.get("kind") || "";
  const tag = params.get("tag") || "";
  const focus = params.get("focus") || "";
  if (view !== "graph" && view !== "cloud") return;
  if ((kind && !Object.hasOwn(kinds, kind)) || !clean(tag, 40) || !clean(focus, 144)) return;
  if (focus && (!Object.hasOwn(kinds, focus.split(":", 1)[0]) || !/^[a-z]+:.+$/u.test(focus))) return;
  const entry: BodyEntry = { view, kind, tag, focus };
  if (params.has("item_id") || params.has("item_version")) {
    const version = params.get("item_version");
    const source = { item_id: params.get("item_id") ?? "", version: Number(version) };
    if (!validSource(source) || String(source.version) !== version) return;
    entry.source = source;
  }
  return entry;
}

// Only a bare navigation target may default to the entire map. A broken
// fragment must not silently drop its tag, document or revision.
export function bodyRoute(fragment: string, space: string): BodyEntry | "invalid" | undefined {
  if (fragment === "#map" || (uuid.test(space) && fragment === "#map/" + space)) return;
  return bodyEntry(fragment, space) ?? "invalid";
}
