import { Edit2, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import type { Options } from "./types";

type Question = { text: string; options: Options };
type NewDraft = Question & { number: number };

// A draft's delivery choices travel with its text. Keep both only in memory in
// the originating window. A new draft has no server ID until the first send.
export function useChatDrafts() {
  const saved = useRef(new Map<string, Question>());
  const serial = useRef(0);
  const currentNumber = useRef<number | null>(null);
  const [fresh, setFresh] = useState<NewDraft[]>([]);

  function park(chat: string | null, text: string, options: Options) {
    if (!text.trim()) return;
    if (chat) {
      saved.current.set(chat, { text, options });
    } else {
      const number = currentNumber.current ?? ++serial.current;
      setFresh(items => [{ number, text, options }, ...items]);
    }
  }

  function take(chat: string) {
    const draft = saved.current.get(chat);
    saved.current.delete(chat);
    return draft;
  }

  function discard(number: number) {
    setFresh(items => items.filter(item => item.number !== number));
  }

  function clear() {
    saved.current.clear();
    setFresh([]);
    serial.current = 0;
    currentNumber.current = null;
  }

  return {
    fresh, park, take, discard, clear,
    forget: (chat: string) => saved.current.delete(chat),
    leave: () => { currentNumber.current = null; },
    edit(number: number) {
      discard(number);
      currentNumber.current = number;
    },
  };
}

export function ChatDrafts({ items, resume, discard }: {
  items: NewDraft[];
  resume: (draft: NewDraft) => void;
  discard: (number: number) => void;
}) {
  const [confirm, setConfirm] = useState<number | null>(null);
  if (!items.length) return null;
  return (
    <nav className="conversation-list unsent-drafts" aria-label="未发送草稿">
      <p>草稿 · 仅本窗口，刷新后清空</p>
      {items.map(draft => {
        const id = draft.number;
        const removing = confirm === id;
        return (
          <div key={id} className="conversation"
            onBlur={event => {
              if (removing && !event.currentTarget.contains(event.relatedTarget)) setConfirm(null);
            }}
            onKeyDownCapture={event => {
              if (removing && event.key === "Escape") {
                event.stopPropagation();
                setConfirm(null);
              }
            }}
          >
            <button className="conversation-select" type="button"
              onClick={() => removing ? setConfirm(null) : resume(draft)}>
              <Edit2 size={15} aria-hidden="true"/>
              <span>{removing ? "保留草稿" : "继续草稿"} {id}</span>
            </button>
            <button type="button" className="conversation-delete"
              aria-label={`${removing ? "确认丢弃" : "丢弃"}草稿 ${id}`}
              title={removing ? "确认丢弃" : "丢弃草稿"}
              onClick={event => {
                if (removing) discard(id);
                else {
                  // A second Enter should keep the draft, not erase it.
                  const keep = event.currentTarget.previousElementSibling;
                  if (keep instanceof HTMLButtonElement) keep.focus();
                }
                setConfirm(removing ? null : id);
              }}>
              {removing ? "确认丢弃" : <Trash2 size={15} aria-hidden="true"/>}
            </button>
          </div>
        );
      })}
    </nav>
  );
}
