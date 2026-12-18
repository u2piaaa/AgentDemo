import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, currentSessionSignal, manageRemoteAccess } from "../../api";
import type { RemoteAccessState, RemoteActivity, RemoteCommand } from "./remoteAccessApi";

type Pending = { action: RemoteCommand["action"]; controller: AbortController };

export function hasExpired(value: string | null, now = Date.now()) {
  return !!value && Date.parse(value) <= now;
}

function mergeInvite(previous: RemoteAccessState | null, next: RemoteAccessState, now: number) {
  const same = previous && previous.share_id === next.share_id && previous.invite_id === next.invite_id &&
    previous.invite_expires_at === next.invite_expires_at && previous.guests >= next.guests;
  const code = next.code ?? (same ? previous.code : undefined);
  const valid = (next.state === "starting" || next.state === "active") && next.invite_expires_at &&
    !hasExpired(next.expires_at, now) && !hasExpired(next.invite_expires_at, now);
  return {...next, code: valid ? code : undefined};
}

export function useRemoteAccess(watch: boolean, report?: (state: RemoteActivity) => void) {
  const session = currentSessionSignal();
  const [status, setStatus] = useState<RemoteAccessState | null>(null);
  const [pending, setPending] = useState<Pending["action"] | null>(null);
  const [error, setError] = useState("");
  const [checkError, setCheckError] = useState<{action: RemoteCommand["action"]; message: string} | null>(null);
  const [now, setNow] = useState(Date.now);
  const request = useRef<Pending | null>(null);

  const run = useCallback(async (command: RemoteCommand, silent = false) => {
    const {action} = command;
    const prior = request.current;
    // An explicit stop can also supersede a pending invite for this share.
    const stopping = action === "stop" && prior?.action === "invite";
    // A manual recheck supersedes a cached poll, never an owner operation.
    const checkingAgain = action === "status" && !command.refresh;
    if (session.aborted || (prior && !stopping && (prior.action !== "status" || checkingAgain))) return;
    prior?.controller.abort();
    const controller = new AbortController();
    request.current = {action, controller};
    if (!silent) {
      setPending(action);
      setError("");
    }
    try {
      const next = await manageRemoteAccess(command, controller.signal);
      if (controller.signal.aborted || session.aborted) return;
      if (action === "start" || action === "stop") {
        report?.(next.state === "active" || next.state === "starting" ? next.state : "off");
      }
      const received = Date.now();
      setStatus(before => mergeInvite(before, next, received));
      setNow(received);
      setCheckError(null);
      return next;
    } catch (reason) {
      if (controller.signal.aborted || session.aborted) return;
      // A lost response does not mean a running share stopped. An explicit
      // validation rejection leaves the current settings available to edit.
      const rejected = reason instanceof ApiError && [400, 422].includes(reason.status);
      if (action === "status" || !rejected) {
        // Repeated failed polls must not turn an unconfirmed install into a sharing warning.
        setCheckError(before => ({
          action: action === "status" && before ? before.action : action,
          message: action === "status" && reason instanceof ApiError ? reason.message : "请检查本机服务并刷新。",
        }));
      }
      if (action !== "status" && reason instanceof ApiError) setError(reason.message);
    } finally {
      if (request.current?.controller === controller) {
        request.current = null;
        setPending(null);
      }
    }
  }, [session, report]);

  const checking = watch || !!checkError || status?.state === "installing" ||
    status?.state === "starting" || status?.state === "active" || !!status?.share_id;
  useEffect(() => {
    const refresh = () => {
      if (!document.hidden) void run({action: "status"}, true);
    };
    function reset() {
      request.current?.controller.abort();
      request.current = null;
      setStatus(null);
      setPending(null);
      setError("");
      setCheckError(null);
    }
    session.addEventListener("abort", reset);
    document.addEventListener("visibilitychange", refresh);
    window.addEventListener("focus", refresh);
    window.addEventListener("online", refresh);
    refresh();
    return () => {
      request.current?.controller.abort();
      request.current = null;
      session.removeEventListener("abort", reset);
      document.removeEventListener("visibilitychange", refresh);
      window.removeEventListener("focus", refresh);
      window.removeEventListener("online", refresh);
    };
  }, [run, session]);

  useEffect(() => {
    if (!checking) return;
    const timer = window.setInterval(() => {
      if (!document.hidden) void run({action: "status"}, true);
    }, 3000);
    return () => window.clearInterval(timer);
  }, [checking, run]);

  useEffect(() => {
    if (!status?.share_id) return;
    const update = () => {
      const time = Date.now();
      setNow(time);
      setStatus(previous => previous?.code &&
        (hasExpired(previous.expires_at, time) || hasExpired(previous.invite_expires_at, time))
        ? {...previous, code: undefined} : previous);
    };
    // Expiry is independent of the poll interval, even if the host goes offline.
    const deadline = Math.min(...[status.expires_at, status.invite_expires_at]
      .map(value => value ? Date.parse(value) : Infinity).filter(time => time > now));
    const timer = Number.isFinite(deadline)
      ? window.setTimeout(update, Math.max(0, deadline - Date.now()))
      : undefined;
    document.addEventListener("visibilitychange", update);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", update);
    };
  }, [status?.share_id, status?.expires_at, status?.invite_expires_at, now]);

  return {status, now, run, pending, error, checkError};
}
