import { readTranscript } from "./transcript";

self.onmessage = async (event: MessageEvent<File>) => {
  try {
    const text = new TextDecoder("utf-8", { fatal: true }).decode(await event.data.arrayBuffer());
    self.postMessage({ data: readTranscript(text) });
  } catch (e) {
    self.postMessage({
      error:
        e instanceof TypeError
          ? "请使用 UTF-8 编码的 JSONL。"
          : e instanceof Error
            ? e.message
            : "读取会话失败。",
    });
  }
};
