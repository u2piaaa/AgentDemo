import { checkSession, sessionError, visit, VisitError, type Snapshot } from "./client";

const interval = 6000;
export type UploadPhase = "starting" | "sending" | "checking";

type Options = {
  controller: AbortController;
  shown: Snapshot & {sourceRevision: number};
  current: () => boolean;
  confirmed: (revision: number) => void;
  phase: (value: UploadPhase) => void;
};

// A missing acknowledgement does not tell us whether the host committed the edit.
export function needsReadback(error: unknown) {
  return !(error instanceof VisitError) || error.status === 0 || error.status === 408 || error.status >= 500;
}

export async function uploadText(text: string, {controller, shown, current, confirmed, phase}: Options) {
  const {viewer} = shown;
  const {signal} = controller;
  const started = Date.now();
  const heartbeat = new AbortController();
  const pulse = AbortSignal.any([signal, heartbeat.signal]);
  let revision = shown.revision;
  let newestText = 0;
  const unverified = () => new VisitError(0, "未能确认资料是否已保存。");

  async function check(active: AbortSignal) {
    active.throwIfAborted();
    if (!current() || !viewer) throw new VisitError(401, "访客身份已变化，请重新打开页面。");
    const proof = await checkSession(viewer, active);
    active.throwIfAborted();
    if (!current() || proof.revision < revision || proof.text_revision < newestText) throw unverified();
    revision = proof.revision;
    newestText = proof.text_revision;
    confirmed(revision);
  }

  async function poll() {
    if (pulse.aborted) return;
    phase("sending");
    try { await check(pulse); }
    catch (error) {
      // An unsuccessful probe cannot postpone the page's 30-second lock.
      if (sessionError(error)) controller.abort(error);
    }
    if (!pulse.aborted) timer = window.setTimeout(poll, interval);
  }

  let timer = window.setTimeout(poll, interval);
  let result: Snapshot;
  try {
    result = await visit("text", {text}, viewer, shown.sourceRevision, shown, undefined, signal);
  } finally {
    window.clearTimeout(timer);
    heartbeat.abort();
  }
  signal.throwIfAborted();
  if (Date.now() - started >= interval) {
    // A check sent before the last byte cannot authorize a buffered reply.
    phase("checking");
    try { await check(signal); }
    catch (error) {
      signal.throwIfAborted();
      if (sessionError(error)) throw error;
      // Even a definite rejection of this check leaves the preceding write uncertain.
      throw unverified();
    }
    if (result.viewer !== viewer || result.revision !== revision || result.revision !== newestText) throw unverified();
  }
  if (result.revision <= shown.revision) throw unverified();
  return result;
}
