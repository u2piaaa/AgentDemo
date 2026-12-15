import { currentSessionSignal, RevisionRequired, workspaceApi } from "../../api";
import { errorText, type Item } from "./types";
import type { Source } from "./folderFiles";

export type Row = Source & {
  state: "waiting" | "checking" | "ok" | "conflict" | "failed";
  detail?: string;
  conflict?: RevisionRequired;
  id?: string;
  version?: number;
  fingerprint?: string;
  digest?: string;
};

export type Tracking = {
  paused: boolean;
  checking: boolean;
  checked?: Date;
  rows: Row[];
};
const empty = (): Tracking => ({ paused: false, checking: false, rows: [] });

async function digest(file: File) {
  const raw = await file.arrayBuffer();
  const hash = await crypto.subtle.digest("SHA-256", raw);
  return [...new Uint8Array(hash)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export class FolderTracker {
  private active = empty();
  private listeners = new Set<() => void>();
  private controller?: AbortController;
  private timer?: number;
  private spaces: string[] = [];
  constructor(private refresh: () => void) {}
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };
  snapshot = () => this.active;
  private update(changes: Partial<Tracking>) {
    this.active = { ...this.active, ...changes };
    for (const listener of this.listeners) listener();
  }
  private updateRow(row: Row, changes: Partial<Row>) {
    this.update({ rows: this.active.rows.map((r) => (r.path === row.path ? { ...r, ...changes } : r)) });
  }
  start(sources: Source[], spaces: string[]) {
    if (!sources.length || this.active.rows.length) return;
    this.controller = new AbortController();
    currentSessionSignal().addEventListener("abort", this.stop, {
      once: true,
      signal: this.controller.signal,
    });
    this.spaces = [...spaces];
    this.update({ rows: sources.map((source) => ({ ...source, state: "waiting" })) });
    this.timer = window.setInterval(() => {
      if (!document.hidden && !this.active.paused) void this.check(false);
    }, 60000);
    return this.check(true);
  }
  stop = () => {
    this.controller?.abort();
    this.controller = undefined;
    if (this.timer !== undefined) window.clearInterval(this.timer);
    this.timer = undefined;
    this.spaces = [];
    this.update(empty());
  };
  pause() {
    if (!this.active.checking) this.update({ paused: !this.active.paused });
  }
  forget(row: Row) {
    if (this.active.checking) return;
    const rows = this.active.rows.filter((r) => r.path !== row.path);
    if (!rows.length) this.stop();
    else this.update({ rows });
  }
  async check(force = true, retry?: Row) {
    if (this.active.checking || !this.controller) return;
    const signal = this.controller.signal;
    this.update({ checking: true });
    let saved = 0;
    try {
      for (const row of this.active.rows) {
        if (signal.aborted) return;
        if (retry ? row !== retry : row.state === "failed" || row.state === "conflict") continue;
        try {
          if (force) this.updateRow(row, { state: "checking" });
          const file = await row.handle.getFile();
          signal.throwIfAborted();
          if (file.name !== row.handle.name || !row.path.endsWith("/" + file.name))
            throw new Error("文件名变化，请重新选择。");
          if (file.size > 16 * 1024 * 1024) throw new Error("文件大于 16 MiB。");
          const fingerprint = `${file.size}:${file.lastModified}`;
          if (!force && row.fingerprint === fingerprint) continue;
          const hash = await digest(file);
          signal.throwIfAborted();
          if (row.digest === hash && !row.conflict) {
            this.updateRow(row, { state: "ok", fingerprint, detail: undefined });
            continue;
          }
          const data = new FormData();
          data.append("file", file);
          data.append("relative_path", row.path);
          // Only the first import adds the selected memberships. After that,
          // manual exclusions and changes to the library take precedence.
          if (!row.id) this.spaces.forEach((id) => data.append("space_ids", id));
          const id = row.conflict?.itemId ?? row.id;
          if (id) {
            data.append("expected_item", id);
            data.append("expected_version", String(row.conflict?.version ?? row.version));
          }
          const item = await workspaceApi<Item>("upload", "POST", data, signal);
          signal.throwIfAborted();
          saved++;
          this.updateRow(row, {
            state: "ok",
            detail: undefined,
            conflict: undefined,
            id: item.id,
            version: item.version,
            fingerprint,
            digest: hash,
          });
        } catch (e) {
          if (signal.aborted) return;
          if (e instanceof RevisionRequired) {
            this.updateRow(row, { state: "conflict", conflict: e, detail: e.message + "，已暂停此项" });
          } else {
            const detail =
              e instanceof DOMException
                ? e.name === "NotFoundError"
                  ? "文件已移走或删除，保留库内版本"
                  : "无法读取，请检查权限或重新选择文件夹"
                : errorText(e);
            this.updateRow(row, { state: "failed", detail, conflict: undefined });
          }
        }
      }
    } finally {
      if (!signal.aborted) {
        this.update({ checking: false, checked: new Date() });
        if (saved) this.refresh();
      }
    }
  }
}
