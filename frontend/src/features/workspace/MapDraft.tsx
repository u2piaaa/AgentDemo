import { useEffect, useState } from "react";
import { Network, RotateCcw } from "lucide-react";
import { workspaceApi } from "../../api";
import type { Projection } from "./mapData";
import { errorText } from "./types";

const example =
  "青岚项目的负责人是周遥，预算定为18万元，正式上线时间定在2027年6月12日。\n小满项目由林溪负责，预算定为26万元。";
type Draft = { text: string; loading: boolean; data?: Projection; error?: string };

// Editing clears the previous graph immediately. A draft only goes to the
// workspace after an explicit submit, and never becomes part of the URL.
export function useMapDraft() {
  const [state, set] = useState<Draft | null>(null);
  const [editing, show] = useState(false);
  useEffect(() => {
    if (!state?.loading) return;
    const controller = new AbortController();
    const text = state.text;
    workspaceApi<Projection>("knowledge-map/preview", "POST", { text }, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) set({ text, data, loading: false });
      })
      .catch((e) => {
        if (!controller.signal.aborted) set({ text, error: errorText(e), loading: false });
      });
    return () => controller.abort();
  }, [state]);
  return {
    state,
    hint:
      state?.text === example ? "点击「周遥」，再选「金额 · 18万元」查看关联。" : "点击人物或项目查看关联。",
    editing: editing || !!state?.error || state?.data?.sources.length === 0,
    expand: () => show(true),
    example: () => {
      show(false);
      set({ text: example, loading: true });
    },
    edit: (text: string) => set({ text, loading: false }),
    draw: () => {
      show(false);
      if (state) set({ text: state.text, loading: true });
    },
    close: () => set(null),
  };
}

export function MapDraft({ draft, clear }: { draft: ReturnType<typeof useMapDraft>; clear: () => void }) {
  const state = draft.state;
  if (!state) return null;
  return (
    <form
      className="map-draft"
      onSubmit={(e) => {
        e.preventDefault();
        clear();
        draft.draw();
      }}
    >
      <div>
        <label htmlFor="map-draft-text">试画内容</label>
        <span className="muted">最多提取 6 条 · {state.text.length} / 1600</span>
      </div>
      <textarea
        id="map-draft-text"
        autoFocus
        autoComplete="off"
        spellCheck={false}
        rows={4}
        maxLength={1600}
        value={state.text}
        placeholder="写一句确定的项目安排，例如“云杉项目由程越负责，预算定为5万元。”"
        onChange={(e) => draft.edit(e.target.value)}
      />
      <div className="map-draft-actions">
        <button type="submit" className="primary-action" disabled={state.loading || !state.text.trim()}>
          <Network size={16} />
          {state.loading ? "正在试画…" : "生成图谱"}
        </button>
        <button
          type="button"
          className="text-link"
          onClick={() => {
            clear();
            draft.example();
          }}
        >
          <RotateCcw size={15} />
          恢复示例
        </button>
        <span className="muted">改好内容后点「生成图谱」。</span>
      </div>
    </form>
  );
}
