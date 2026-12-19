import type { BodyNode } from "./bodyLayout";

export type BodyEntry = { view: "cloud" | "graph"; kind: string; tag: string; focus: string };

const kinds: Record<BodyNode["kind"], true> = {
  house: true, person: true, place: true, region: true, event: true, object: true,
  culture: true, group: true, topic: true,
};
const spaceId = /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/;
const clean = (value: string, length: number) =>
  Array.from(value).length <= length && !/[\p{Cc}\p{Cs}\uFFFD]/u.test(value);

// Place only the requested view in the fragment. Never copy location.search,
// the current browser URL, free-form input, document fragments or authentication data.
export function bodyLink(space: string, entry: BodyEntry) {
  if (!spaceId.test(space)) return "";
  const params = new URLSearchParams({ view: entry.view });
  if (entry.tag) params.set("tag", entry.tag);
  if (entry.kind) params.set("kind", entry.kind);
  if (entry.focus) params.set("focus", entry.focus);
  return "#map/" + space + "/body?" + params;
}

export function bodyEntry(fragment: string, space: string): BodyEntry | undefined {
  const prefix = "#map/" + space + "/body?";
  if (!spaceId.test(space) || fragment.length > 3000 || !fragment.startsWith(prefix)) return;
  const params = new URLSearchParams(fragment.slice(prefix.length));
  for (const key of params.keys()) {
    if (!["view", "tag", "kind", "focus"].includes(key) || params.getAll(key).length !== 1) return;
  }
  const view = params.get("view");
  const kind = params.get("kind") || "";
  const tag = params.get("tag") || "";
  const focus = params.get("focus") || "";
  if (view !== "graph" && view !== "cloud") return;
  if ((kind && !Object.hasOwn(kinds, kind)) || !clean(tag, 40) || !clean(focus, 144)) return;
  if (focus && (!Object.hasOwn(kinds, focus.split(":", 1)[0]) || !/^[a-z]+:.+$/u.test(focus))) return;
  return { view, kind, tag, focus };
}
