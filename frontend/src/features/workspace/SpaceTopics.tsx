import { Bookmark, ChevronRight, FileText } from "lucide-react";
import { groupUpdates } from "./topics";
import { useWorkspace } from "./Workspace";
import type { Item } from "./types";

export function Timeline({ items }: { items: Item[] }) {
  const { open } = useWorkspace();
  return (
    <div className="space-timeline">
      {groupUpdates(items).map(([label, day]) => (
        <section key={label}>
          <h4>{label}</h4>
          {day.map((item) => (
            <button key={item.id} onClick={() => open({ type: "detail", id: item.id })}>
              <time dateTime={item.updated_at}>
                {new Date(item.updated_at).toLocaleTimeString("zh-CN", {
                  hour: "2-digit",
                  minute: "2-digit",
                  hour12: false,
                })}
              </time>
              {item.kind === "episode" ? <Bookmark size={15} /> : <FileText size={15} />}
              <span>
                <strong>{item.title}</strong>
                <span>{item.preview}</span>
              </span>
              <small>v{item.version}</small>
              <ChevronRight size={15} />
            </button>
          ))}
        </section>
      ))}
    </div>
  );
}
