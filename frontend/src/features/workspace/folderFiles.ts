export const accepted =
  ".txt,.md,.mdx,.markdown,.pdf,.docx,.json,.jsonl,.csv,.tsv,.log,.rst,.yaml,.yml,.xml,.tex,.toml,.py,.ts,.tsx,.js,.jsx,.sql,.java,.rs,.go,.css,.srt,.vtt";
const suffixes = new Set(accepted.split(","));
const privateName =
  /(?:^|[-_. ])(?:credentials?|secrets?|service[-_]?account|mcp\.servers|tokens?|passwords?|private[-_]?keys?|api[-_]?keys?|auth)(?:[-_. ]|$)/i;

export function eligibleSegment(part: string) {
  return (
    !!part &&
    part === part.trim() &&
    part.length <= 260 &&
    !part.startsWith(".") &&
    !/[\\/:\x00-\x1f\x7f]/.test(part) &&
    !["node_modules", "dist", "__pycache__"].includes(part.toLowerCase()) &&
    !privateName.test(part)
  );
}
export function eligibleFile(path: string) {
  const parts = path.split("/");
  const filename = parts.at(-1) ?? "";
  return (
    path.length <= 1024 &&
    parts.every(eligibleSegment) &&
    suffixes.has("." + filename.split(".").pop()?.toLowerCase())
  );
}

// Only the read-only subset of the browser API is used. Directory handles
// are released after enumeration. Only selected file handles outlive the dialog.
export type TrackedFile = { name: string; kind: "file"; getFile(): Promise<File> };
export type Directory = { name: string; kind: "directory"; values(): AsyncIterable<Directory | TrackedFile> };
export type Source = { path: string; handle: TrackedFile };
type Picker = { showDirectoryPicker?: (options: { mode: "read" }) => Promise<Directory> };
export function supportsTracking() {
  return window.isSecureContext && typeof (window as Picker).showDirectoryPicker === "function";
}
export function pickDirectory() {
  return (window as Picker).showDirectoryPicker!({ mode: "read" });
}

export async function listDirectory(root: Directory, signal: AbortSignal) {
  if (!eligibleSegment(root.name)) throw new Error("请选择普通资料文件夹，避开隐藏或含账户凭据的目录。");
  const files: Source[] = [];
  let skipped = 0;
  let visited = 0;
  async function visit(dir: Directory, prefix: string) {
    for await (const entry of dir.values()) {
      signal.throwIfAborted();
      visited++;
      if (visited > 10000) throw new Error("此目录超过一万个项目，请选择具体的子文件夹。");
      const path = prefix + "/" + entry.name;
      if (!eligibleSegment(entry.name) || path.length > 1024) {
        skipped++;
        continue;
      }
      if (entry.kind === "directory") await visit(entry, path);
      else if (eligibleFile(path)) files.push({ path, handle: entry });
      else skipped++;
    }
  }
  await visit(root, root.name);
  files.sort((a, b) => a.path.localeCompare(b.path));
  return { files, skipped };
}
