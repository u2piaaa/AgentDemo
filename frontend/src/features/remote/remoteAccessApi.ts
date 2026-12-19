export const durations = [15, 60, 240, 480] as const;
export type Duration = typeof durations[number];
export type RemoteActivity = "off" | "starting" | "active";
export type QuickTransport = "auto" | "http2";
export const sshModes = ["localhost_run", "tunnl_gg"] as const;
export type SshMode = typeof sshModes[number];
export type RemoteMode = "quick" | SshMode | "custom";
export function isSshMode(mode: RemoteMode | null): mode is SshMode {
  return sshModes.some(provider => mode === provider);
}

const sshStates = ["ready", "missing", "unverified", "unsupported"] as const;
export type RemoteCommand =
  | { action: "status"; refresh?: boolean }
  | { action: "cancel-install"; install_id: string }
  | { action: "install"; confirmed: true }
  | ({ action: "start"; confirmed: true; minutes: Duration; model_id: string } &
    ({ mode: "quick"; transport?: QuickTransport } |
      { mode: SshMode; transport?: never; origin?: never; port?: never } |
      { mode: "custom"; origin: string; port: number; transport?: never }))
  | { action: "invite" | "stop"; share_id: string };

export type RemoteAccessState = {
  state: "off" | "installing" | "starting" | "active" | "error";
  connector: "missing" | "ready" | "unverified" | "unsupported" | "storage";
  openssh?: typeof sshStates[number];
  share_id: string | null;
  mode: RemoteMode | null;
  transport?: QuickTransport | null;
  url: string | null;
  port: number | null;
  expires_at: string | null;
  model_id: string | null;
  guests: number;
  invite_id?: string | null;
  invite_expires_at: string | null;
  message: string | null;
  issue?: string | null;
  install_id?: string | null;
  download?: { received: number; total: number } | null;
  code?: string;
};

export function validInstallId(value: unknown): value is string {
  return typeof value === "string" && /^[0-9a-f]{32}$/.test(value);
}

export function validPort(value: string) {
  const port = Number(value);
  return /^\d{4,5}$/.test(value) && port >= 1024 && port <= 65535 && ![5173, 5432, 8000].includes(port);
}

// https://fetch.spec.whatwg.org/#port-blocking · keep in sync with app/core/loopback.py.
const browserBlockedPorts = new Set([
  0, 1, 7, 9, 11, 13, 15, 17, 19, 20, 21, 22, 23, 25, 37, 42, 43, 53, 69, 77, 79, 87, 95, 101,
  102, 103, 104, 109, 110, 111, 113, 115, 117, 119, 123, 135, 137, 139, 143, 161, 179, 389,
  427, 465, 512, 513, 514, 515, 526, 530, 531, 532, 540, 548, 554, 556, 563, 587, 601, 636,
  989, 990, 993, 995, 1719, 1720, 1723, 2049, 3659, 4045, 4190, 5060, 5061, 6000, 6566, 6665,
  6666, 6667, 6668, 6669, 6679, 6697, 10080,
]);

export function blockedPublicPort(value: string) {
  const raw = /^https:\/\/[\w.-]+:([1-9][0-9]{0,4})\/?$/i.exec(value.trim());
  return !!raw && browserBlockedPorts.has(Number(raw[1]));
}

function publicAddress(value: string) {
  if (!/^https:\/\/[^\s\\?#@]+$/i.test(value)) return null;
  try {
    const url = new URL(value);
    if (url.port && browserBlockedPorts.has(Number(url.port))) return null;
    const labels = url.hostname.split(".");
    const suffix = labels.at(-1) ?? "";
    if (labels.length < 2 || url.hostname.length > 253 ||
        !labels.every(label => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label)) ||
        !/^(?:[a-z]{2,63}|xn--[a-z0-9-]+)$/.test(suffix) ||
        ["localhost", "local", "internal", "onion"].includes(suffix) ||
        url.username || url.password) return null;
    return url;
  } catch {
    return null;
  }
}

export function publicOrigin(value: string) {
  const address = value.trim();
  // Check the raw path before URL normalization can remove /../ segments.
  if (address.length > 270 || !/^https:\/\/[a-z0-9.-]+(?::[1-9][0-9]{0,4})?\/?$/i.test(address)) return null;
  return publicAddress(address)?.origin ?? null;
}

export function parseRemoteAccess(data: unknown, action: RemoteCommand["action"]): RemoteAccessState {
  const result = data as RemoteAccessState;
  const hasShare = result?.state === "starting" || result?.state === "active";
  const date = (value: unknown) => typeof value === "string" && Number.isFinite(Date.parse(value));
  if (!result || !["off", "installing", "starting", "active", "error"].includes(result.state) ||
      (result.state === "installing" ? !validInstallId(result.install_id) : result.install_id != null) ||
      !["missing", "ready", "unverified", "unsupported", "storage"].includes(result.connector) ||
      (result.openssh !== undefined && !sshStates.includes(result.openssh)) ||
      !Number.isInteger(result.guests) || result.guests < 0 ||
      (result.transport != null && (result.mode !== "quick" || !["auto", "http2"].includes(result.transport))) ||
      (result.share_id != null && typeof result.share_id !== "string") ||
      (result.invite_id != null && typeof result.invite_id !== "string") ||
      (result.message != null && typeof result.message !== "string") ||
      (result.issue != null && typeof result.issue !== "string") ||
      (result.url != null && (typeof result.url !== "string" || !publicAddress(result.url))) ||
      (result.invite_expires_at != null && !date(result.invite_expires_at)) ||
      (result.port != null && (!Number.isInteger(result.port) || !validPort(String(result.port)))) ||
      (result.state === "active" && !result.url) ||
      (hasShare && (!result.share_id || !date(result.expires_at) || typeof result.model_id !== "string" ||
        !["quick", ...sshModes, "custom"].includes(result.mode ?? "")))) {
    throw new Error("无法识别远程访问状态，请刷新后重试。");
  }
  // A status check must never recover a secret from another view.
  const {code, ...status} = result;
  if (hasShare && result.invite_expires_at && (action === "start" || action === "invite") &&
      typeof code === "string" && code) return {...status, code};
  return status;
}
