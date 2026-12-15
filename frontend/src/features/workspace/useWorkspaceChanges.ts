import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { workspaceApi } from "../../api";

export type ChangeSet = { cursor: string; chats: boolean; library: boolean };
type ApplyChanges = (change: ChangeSet, signal: AbortSignal) => Promise<boolean>;

/** Keep the two app views independent, including drafts, preferences and active threads. */
export function useWorkspaceChanges(owner: string | undefined, paused: boolean, apply: ApplyChanges) {
  const [offline, setOffline] = useState(false);
  const latest = useRef({ paused, apply });
  const wake = useRef<() => void>(() => {});
  const retry = useCallback(() => wake.current(), []);
  const loading = useRef<AbortController | null>(null);

  useLayoutEffect(() => {
    latest.current = { paused, apply };
    if (paused) loading.current?.abort();
  });

  useEffect(() => {
    setOffline(false);
    if (!owner) return;
    let cursor = "";
    let stopped = false;
    let failures = 0;
    let timer: number | undefined;
    let running = false;
    function next(delay: number) {
      window.clearTimeout(timer);
      if (!stopped && document.visibilityState !== "hidden") {
        timer = window.setTimeout(check, delay);
      }
    }
    async function check() {
      if (running || stopped || document.visibilityState === "hidden") return;
      if (latest.current.paused && cursor) {
        next(1500);
        return;
      }
      running = true;
      const controller = new AbortController();
      loading.current = controller;
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]);
      try {
        const state = await workspaceApi<ChangeSet>(
          cursor ? `changes?after=${cursor}` : "changes",
          "GET", undefined, signal,
        );
        if (stopped || signal.aborted || !state.cursor) return;
        if (!state.chats && !state.library) {
          cursor = state.cursor;
        } else if (!latest.current.paused && await latest.current.apply(state, signal)) {
          if (!signal.aborted) cursor = state.cursor;
        }
        if (stopped || signal.aborted) return;
        failures = 0;
        setOffline(false);
      } catch {
        if (!stopped && !controller.signal.aborted && ++failures >= 2) setOffline(true);
      } finally {
        running = false;
        if (loading.current === controller) loading.current = null;
        next(failures ? 3500 : 6000);
      }
    }
    const resume = () => next(60);
    const visibility = () => {
      if (document.visibilityState === "hidden") window.clearTimeout(timer);
      else resume();
    };
    wake.current = resume;
    void check();
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("focus", resume);
    window.addEventListener("online", resume);
    return () => {
      stopped = true;
      loading.current?.abort();
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", visibility);
      window.removeEventListener("focus", resume);
      window.removeEventListener("online", resume);
    };
  }, [owner]);

  return { offline, retry };
}
