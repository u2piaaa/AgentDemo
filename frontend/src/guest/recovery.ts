import { checkSession, sessionError, visit, VisitError, type Snapshot } from "./client";

export const disconnectLimit = 30_000;
export const locked = "长时间无法连接，当前页面已锁定。";
const checkInterval = 6_000;
const stallLimit = 15_000;
const expired = () => new VisitError(410, "本次访问已到期。");
const timedOut = () => new DOMException("同步超时", "TimeoutError");
const changed = () => new VisitError(401, "访客身份已变化，请重新打开页面。");
const retry = () => new VisitError(0, "资料正在变化，请重新检查连接。");

export type Progress = {received: number; total?: number; verifying?: boolean};

type Options = {
  controller: AbortController;
  viewer?: string;
  revision: number;
  shown: Snapshot | null;
  lastContact: number;
  confirmed: (time: number) => void;
  progress: (value: Progress) => void;
};

// A stream of bytes from a relay can outlive the session that requested it.
// Only authenticated replies, never transfer progress, renew the privacy clock.
export async function readState(options: Options): Promise<Snapshot | undefined> {
  const {controller, confirmed, progress} = options;
  const {signal} = controller;
  let {viewer, revision, shown, lastContact} = options;
  let highest = revision;
  let newestText = 0;
  let expiry = shown ? Date.parse(shown.expires_at) : Infinity;
  let deadline = 0;
  let stalled = 0;
  let heartbeat = 0;
  let notice = 0;
  let closing = false;
  let bytes: Progress = {received: 0};
  const started = Date.now();

  function guard() {
    signal.throwIfAborted();
    if (Date.now() >= expiry) throw expired();
    if (Date.now() < lastContact || Date.now() - lastContact >= disconnectLimit) throw new VisitError(401, locked);
  }

  function watchContact() {
    window.clearTimeout(deadline);
    deadline = window.setTimeout(() => {
      controller.abort(Date.now() >= expiry ? expired() : new VisitError(401, locked));
    }, Math.min(expiry, lastContact + disconnectLimit) - Date.now());
  }

  function watchTransfer() {
    window.clearTimeout(stalled);
    stalled = window.setTimeout(() => controller.abort(timedOut()), stallLimit);
  }

  async function check(final: boolean) {
    guard();
    const proof = await checkSession(viewer, signal);
    if (closing && !final) return;
    guard();
    if (viewer && viewer !== proof.viewer) throw changed();
    if (proof.revision < highest || proof.text_revision < newestText) throw retry();
    viewer = proof.viewer;
    highest = proof.revision;
    newestText = proof.text_revision;
    expiry = Math.min(expiry, Date.parse(proof.expires_at));
    lastContact = Date.now();
    confirmed(lastContact);
    watchContact();
  }

  let pending: Promise<void> | undefined;
  function schedule() {
    heartbeat = window.setTimeout(() => {
      pending = check(false).catch(error => {
        // A dropped check can be retried until the privacy deadline. A revoked
        // identity cannot, even when the previous download is still running.
        if (sessionError(error)) controller.abort(error);
      }).finally(() => {
        pending = undefined;
        if (!closing && !signal.aborted) schedule();
      });
    }, checkInterval);
  }

  async function receive() {
    // One replacement is enough to follow a document edit during a slow
    // download. Repeated edits require another user-visible sync, not a loop.
    for (let attempt = 0; attempt < 2; attempt++) {
      closing = false;
      bytes = {received: 0};
      watchTransfer();
      schedule();
      const data = await visit<Snapshot | undefined>("state", {}, viewer, revision, shown, {
        signal,
        progress(received, total) {
          if (signal.aborted || closing || received <= bytes.received) return;
          watchTransfer();
          const previous = bytes.received;
          bytes = {received, total};
          if (Date.now() - started >= 1500 && Math.floor(previous / 1024) !== Math.floor(received / 1024))
            progress(bytes);
        },
      });
      closing = true;
      window.clearTimeout(stalled);
      window.clearTimeout(heartbeat);
      guard();
      if (data && Date.parse(data.expires_at) <= Date.now()) throw expired();
      if (data && viewer && data.viewer !== viewer) throw changed();
      // A buffered page reload can race a revocation even on a fast link.
      // Never reveal a restored document or transcript on that reply alone.
      const restoring = !options.viewer && (data?.text || data?.turns.length);
      if (!attempt && !restoring && Date.now() - started < checkInterval) return data;

      // Never authorize display with a check that began before the last byte.
      bytes = {...bytes, verifying: true};
      if (Date.now() - started >= 1500) progress(bytes);
      await pending;
      guard();
      viewer ??= data?.viewer;
      if (!viewer) throw retry();
      await check(true);
      guard();
      const candidate = data?.revision ?? revision;
      if (candidate > highest) throw retry();
      if (candidate >= newestText) {
        if (attempt && data?.text === undefined) throw retry();
        return data;
      }
      // A clear or text replacement advanced text_revision. Reuse only known
      // completed turns and require a fresh copy of the document.
      revision = candidate;
      shown = data ?? shown;
      progress({received: 0});
    }
    throw retry();
  }

  guard();
  watchContact();
  notice = window.setTimeout(() => progress(bytes), 1500);
  const cancelled = new Promise<never>((_, reject) =>
    signal.addEventListener("abort", () => reject(signal.reason), {once: true}));
  try {
    return await Promise.race([receive(), cancelled]);
  } finally {
    closing = true;
    window.clearTimeout(heartbeat);
    window.clearTimeout(deadline);
    window.clearTimeout(stalled);
    window.clearTimeout(notice);
    controller.abort();
  }
}
