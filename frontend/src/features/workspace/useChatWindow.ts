import { useLayoutEffect, useMemo, useRef, useState } from "react";
import type { MessageWindow } from "../../types";
import { getChatWindow } from "../../api";
import { hasPendingConfirmation, traceFromMessage, type DraftMessage } from "../runtime/runtimeTrace";

export function useChatWindow() {
  const [messages, setMessages] = useState<DraftMessage[]>([]);
  const [earlierTools, setEarlierTools] = useState<DraftMessage[]>([]);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const version = useRef(0);
  const messageListRef = useRef<HTMLDivElement | null>(null);
  const followLatest = useRef(true);
  const previousHeight = useRef<number | null>(null);

  useLayoutEffect(() => {
    const list = messageListRef.current;
    if (list && previousHeight.current != null) {
      list.scrollTop += list.scrollHeight - previousHeight.current;
    }
    previousHeight.current = null;
  }, [messages]);
  useLayoutEffect(
    () => () => {
      version.current++;
    },
    [],
  );

  function replace(data?: MessageWindow) {
    version.current++;
    setOffset(data?.offset ?? 0);
    setEarlierTools(data?.earlier_tools ?? []);
    setMessages(data?.items ?? []);
    setLoading(false);
    setError("");
    previousHeight.current = null;
  }
  async function loadEarlier(id: string) {
    if (!offset || loading) return;
    const epoch = ++version.current;
    setLoading(true);
    setError("");
    try {
      const data = await getChatWindow(id, Math.max(0, offset - 48), Math.min(48, offset));
      if (epoch !== version.current) return;
      if (!data.items.length || data.offset + data.items.length !== offset)
        throw new Error("这段记录已变化，请重新打开对话。");
      followLatest.current = false;
      previousHeight.current = messageListRef.current?.scrollHeight ?? null;
      setMessages((current) => [...data.items, ...current]);
      setOffset(data.offset);
      setEarlierTools(data.earlier_tools);
    } catch (e) {
      if (epoch === version.current) setError(e instanceof Error ? e.message : "无法加载更早的消息。");
    } finally {
      if (epoch === version.current) setLoading(false);
    }
  }
  const pending = useMemo(
    () => earlierTools.filter((m) => hasPendingConfirmation(traceFromMessage(m) ?? undefined)),
    [earlierTools],
  );
  return {
    messages,
    setMessages,
    earlierTools,
    pending,
    offset,
    replace,
    loadEarlier,
    loading,
    error,
    messageListRef,
    followLatest,
  };
}

export function approvalMessage(id: string, messages: DraftMessage[], pinned: DraftMessage[]) {
  const index = messages.findIndex((m) => m.id === id);
  const source = index >= 0 ? messages[index] : pinned.find((m) => m.id === id);
  const approval = (source?.metadata ?? source?.metadata_)?.approval as { message?: unknown } | undefined;
  if (typeof approval?.message === "string" && approval.message) return approval.message;
  for (let i = index - 1; i >= 0; i--) {
    if (messages[i]?.role === "user") return messages[i].content;
  }
  return "";
}
