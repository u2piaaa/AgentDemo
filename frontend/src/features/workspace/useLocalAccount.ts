import { useCallback, useEffect, useRef, useState } from "react";
import {
  checkLocalSession,
  clearAuthToken,
  lockLocalWorkspace,
  openLocalWorkspace,
  releaseLocalSession,
  setAuthToken,
  updateLocalWorkspace,
  type LocalChange,
  type LocalReady,
} from "../../api";
import type { User } from "../../types";
import type { RemoteActivity } from "../remote/remoteAccessApi";

type Gate = "locked" | "expired";
type Account = Pick<LocalReady, "protected" | "linked"> & { username: string };
export type LocalIdentity = Account & {
  busy: boolean;
  remote: {
    activity: RemoteActivity;
    report: (state: RemoteActivity) => void;
    focus: boolean;
    setFocus: (focus: boolean) => void;
  };
  change: (change: LocalChange) => Promise<void>;
  lock: () => Promise<void>;
};

export function useLocalAccount(
  enter: (user: User) => void,
  resetWorkspace: () => void,
  reconnect: () => void,
  notify: (message: string) => void,
) {
  const [account, setAccount] = useState<Account>();
  const [gate, setGate] = useState<Gate>();
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const invalidated = useRef<"reopen" | "expired" | null>(null);
  const [activity, setActivity] = useState<RemoteActivity>("off");
  const [focusRemote, setFocusRemote] = useState(false);
  const revision = useRef(0);
  // Management responses supersede an older session check still in flight.
  const report = useCallback((next: RemoteActivity) => {
    revision.current++;
    setActivity(next);
  }, []);

  function reset() {
    report("off");
    setFocusRemote(false);
    setAccount(undefined);
    setGate(undefined);
  }

  function accept(result: LocalReady, sameUser = false) {
    report("off");
    setFocusRemote(false);
    setAuthToken(result.token);
    setGate(undefined);
    setAccount({ username: result.user.username, protected: result.protected, linked: result.linked });
    if (!sameUser) enter(result.user);
    if (result.lost_link) notify("原账号的凭据已变化，已回到本地工作区。请在设置中重新关联。");
  }

  function restore(result: Awaited<ReturnType<typeof openLocalWorkspace>>) {
    if (!result.locked) return accept(result);
    clearAuthToken();
    setGate("locked");
  }

  function invalidate(reason: "reopen" | "expired") {
    if (pending.current) {
      // A successful change rotates the token. Ignore stale requests from this
      // window until we know if this change or a different window won the race.
      invalidated.current = reason;
      return;
    }
    resetWorkspace();
    if (reason === "reopen") reconnect();
    else setGate("expired");
  }

  useEffect(() => {
    if (gate !== "locked") return;
    let active = true;
    let checking = false;
    // Another unlocked window may have removed the startup password.
    async function resumeIfOpen() {
      if (!active || checking || document.hidden) return;
      checking = true;
      try {
        const result = await openLocalWorkspace();
        if (active && !result.locked) accept(result);
      } catch {
        // An unavailable host cannot unlock this page.
      } finally {
        checking = false;
      }
    }
    const timer = window.setInterval(resumeIfOpen, 10000);
    window.addEventListener("focus", resumeIfOpen);
    document.addEventListener("visibilitychange", resumeIfOpen);
    return () => {
      active = false;
      window.clearInterval(timer);
      window.removeEventListener("focus", resumeIfOpen);
      document.removeEventListener("visibilitychange", resumeIfOpen);
    };
  }, [gate]);

  useEffect(() => {
    if (!account) return;
    const controller = new AbortController();
    let checking = false;
    async function observe() {
      if (checking || pending.current || controller.signal.aborted) return;
      checking = true;
      const before = revision.current;
      try {
        const state = await checkLocalSession(controller.signal);
        if (state && before === revision.current && !controller.signal.aborted) setActivity(state);
      } catch {
        // API events handle revocation. The workspace connection banner handles outages.
      } finally {
        checking = false;
      }
    }
    const reopen = () => invalidate("reopen");
    const expired = () => invalidate("expired");
    // Watching the lock must continue during edits, streams and pending tool approvals.
    void observe();
    const timer = window.setInterval(observe, 2500);
    function hide(event: PageTransitionEvent) {
      if (event.persisted) document.documentElement.hidden = true;
      releaseLocalSession();
    }
    function show(event: PageTransitionEvent) {
      if (event.persisted) window.location.reload();
    }
    window.addEventListener("pagehide", hide);
    window.addEventListener("pageshow", show);
    window.addEventListener("agent-local-reopen", reopen);
    window.addEventListener("agent-local-expired", expired);
    window.addEventListener("focus", observe);
    document.addEventListener("visibilitychange", observe);
    return () => {
      controller.abort();
      window.clearInterval(timer);
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("pageshow", show);
      window.removeEventListener("agent-local-reopen", reopen);
      window.removeEventListener("agent-local-expired", expired);
      window.removeEventListener("focus", observe);
      document.removeEventListener("visibilitychange", observe);
    };
  }, [account]);

  async function change(action: LocalChange | { action: "lock" }) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    try {
      if (action.action === "lock") {
        await lockLocalWorkspace();
        resetWorkspace();
        setGate("locked");
      } else {
        const result = await updateLocalWorkspace(action);
        if (action.action !== "password") resetWorkspace();
        accept(result, action.action === "password");
        if (action.action === "password") {
          notify(result.protected ? "已保存启动密码" : "已关闭启动密码");
        } else {
          notify(result.linked ? "已关联 " + result.user.username : "已回到本地工作区");
        }
      }
      invalidated.current = null;
    } finally {
      pending.current = false;
      setBusy(false);
      if (invalidated.current) {
        invalidate(invalidated.current);
        invalidated.current = null;
      }
    }
  }

  const identity: LocalIdentity | undefined = account && {
    ...account, busy, change, lock: () => change({ action: "lock" }),
    remote: {activity, report, focus: focusRemote, setFocus: setFocusRemote},
  };
  return { identity, gate, reset, restore, unlock: async (password: string) => restore(await openLocalWorkspace(password)) };
}
