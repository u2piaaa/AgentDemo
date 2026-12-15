import { afterEach, beforeEach, it, expect, vi } from "vitest";
import { currentSessionSignal, workspaceApi, RevisionRequired } from "../../api";
import { eligibleFile, listDirectory, type Directory, type Source } from "./folderFiles";
import { FolderTracker } from "./folderTracker";
vi.mock("../../api", async (original) => ({
  ...(await original<typeof import("../../api")>()),
  currentSessionSignal: vi.fn(),
  workspaceApi: vi.fn(),
}));
let session: AbortController;
function fakeFile(body = "sample", lastModified = Date.now()) {
  return new File([body], "plan.txt", { lastModified });
}
function source(read = async () => fakeFile()): Source {
  return { path: "demo/plan.txt", handle: { kind: "file", name: "plan.txt", getFile: read } };
}
beforeEach(() => {
  session = new AbortController();
  vi.mocked(currentSessionSignal).mockReturnValue(session.signal);
  vi.stubGlobal("window", globalThis);
  vi.stubGlobal("document", { hidden: false });
  vi.useFakeTimers();
});
afterEach(() => {
  session.abort();
  vi.useRealTimers();
  vi.resetAllMocks();
  vi.unstubAllGlobals();
});

it("lists only eligible names without reading file bodies", async () => {
  for (const part of [
    "node_modules/data.json",
    ".keys/one.md",
    "secrets.json",
    "private-key.txt",
    "dev.tokens.json",
    "dist/plan.txt",
    "C:/info.txt",
    "data.bin",
  ]) {
    expect(eligibleFile("root/" + part)).toBe(false);
  }
  const read = vi.fn(async () => fakeFile());
  const root: Directory = {
    kind: "directory",
    name: "demo",
    async *values() {
      yield {
        kind: "directory",
        name: "dist",
        async *values() {
          yield source(read).handle;
        },
      };
      yield { ...source(read).handle, name: "auth.json" };
      yield source(read).handle;
    },
  };
  const { files, skipped } = await listDirectory(root, session.signal);
  expect(skipped).toBe(2);
  expect(files.map((f) => f.path)).toEqual(["demo/plan.txt"]);
  expect(read).not.toHaveBeenCalled();
});

it("checks foreground changes, skips identical content, and does not restore old space links", async () => {
  const refresh = vi.fn();
  const tracker = new FolderTracker(refresh);
  let file = fakeFile("alpha", 1);
  const read = vi.fn(async () => file);
  const transport = vi.mocked(workspaceApi);
  transport.mockResolvedValueOnce({ id: "a", version: 1 }).mockResolvedValueOnce({ id: "a", version: 2 });
  await tracker.start([source(read)], ["work"]);
  expect(refresh).toHaveBeenCalledTimes(1);
  expect((transport.mock.calls[0][2] as FormData).get("space_ids")).toBe("work");
  file = fakeFile("alpha", 2);
  await tracker.check(false);
  expect(transport).toHaveBeenCalledTimes(1);
  tracker.pause();
  file = fakeFile("beta", 3);
  await vi.advanceTimersByTimeAsync(60000);
  tracker.pause();
  vi.stubGlobal("document", { hidden: true });
  await vi.advanceTimersByTimeAsync(60000);
  expect(read).toHaveBeenCalledTimes(2);
  vi.stubGlobal("document", { hidden: false });
  await tracker.check(false);
  expect(transport).toHaveBeenCalledTimes(2);
  const body = transport.mock.calls[1][2] as FormData;
  expect(body.has("space_ids")).toBe(false);
  expect(body.get("expected_item")).toBe("a");
  expect(body.get("expected_version")).toBe("1");
  tracker.forget(tracker.snapshot().rows[0]);
  expect(vi.getTimerCount()).toBe(0);
});

it("requires explicit retry after a conflict and stops reading after a missing source", async () => {
  const tracker = new FolderTracker(vi.fn());
  const read = vi.fn(async () => fakeFile());
  const transport = vi.mocked(workspaceApi);
  transport
    .mockRejectedValueOnce(new RevisionRequired("a", 4, "old"))
    .mockResolvedValueOnce({ id: "a", version: 5 });
  await tracker.start([source(read)], []);
  const row = tracker.snapshot().rows[0];
  expect(row.state).toBe("conflict");
  await tracker.check();
  expect(read).toHaveBeenCalledTimes(1);
  await tracker.check(true, row);
  expect((transport.mock.calls[1][2] as FormData).get("expected_version")).toBe("4");
  read.mockRejectedValueOnce(new DOMException("missing", "NotFoundError"));
  await tracker.check();
  await tracker.check(false);
  expect(tracker.snapshot().rows[0].state).toBe("failed");
  expect(read).toHaveBeenCalledTimes(3);
  expect(transport).toHaveBeenCalledTimes(2);
});

it("an ended session cannot post file contents to the next account", async () => {
  const tracker = new FolderTracker(vi.fn());
  let release!: (file: File) => void;
  const task = tracker.start(
    [
      source(
        () =>
          new Promise<File>((resolve) => {
            release = resolve;
          }),
      ),
    ],
    [],
  );
  session.abort();
  release(fakeFile());
  await task;
  expect(workspaceApi).not.toHaveBeenCalled();
  expect(tracker.snapshot().rows).toEqual([]);
  expect(vi.getTimerCount()).toBe(0);
});
