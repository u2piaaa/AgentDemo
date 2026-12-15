import { useMemo } from "react";
import { Bookmark, ChevronRight, FileText } from "lucide-react";
import { groupUpdates, sampleTopics } from "./topics";
import { useWorkspace } from "./Workspace";
import type { Item, Space } from "./types";

export function SpaceTopics({
  space,
  items,
  filter,
}: {
  space: Space;
  items: Item[];
  filter: (query: string) => void;
}) {
  const topics = useMemo(() => sampleTopics(items, space.keywords), [items, space.keywords]);
  if (!topics.length) return null;
  return (
    <section className="space-topics" aria-label="近期主题">
      <div>
        <h3>近期主题</h3>
        <small>
          取自最近 {items.length} 份资料的标题、标签和前 280
          字。数字为提及该词的资料数，点击可在空间内查全文。
        </small>
      </div>
      <div className="topic-cloud">
        {topics.map((topic, i) => (
          <button
            key={topic.label}
            data-weight={topic.emphasis}
            onClick={() => filter(topic.label)}
            data-hue={[space.color, "teal", "blue", "slate"][i % 4]}
          >
            {topic.label}
            <span>{topic.count}</span>
          </button>
        ))}
      </div>
    </section>
  );
}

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
