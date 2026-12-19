import { useEffect, useId, useRef, useState } from "react";
import { ArrowRight, BookOpen, ChevronDown, Route } from "lucide-react";
import { bodyKindLabel, type BodyEdge, type BodyEvidence, type BodyNode } from "./BodyAtlas";
import { officeNote, relation } from "./bodyLayout";
import { useWorkspace } from "./Workspace";

type Point = Pick<BodyNode, "id" | "label" | "kind">;
export type Visit = Point & { neighbors: string; via?: BodyEdge };
export const MAX_STEPS = 6;

function Endpoint({ point }: { point: Point }) {
  return <span className="trail-end"><small>{bodyKindLabel(point.kind)}</small>{point.label}</span>;
}

function Step({ from, to, number, open }: {
  from: Visit;
  to: Point;
  number: number;
  open: (source: BodyEvidence, trigger: HTMLButtonElement) => void;
}) {
  const edge = from.via;
  const reverse = edge?.left === to.id && edge.right === from.id;
  const source = reverse || (edge?.left === from.id && edge.right === to.id) ? edge?.evidence[0] : undefined;
  const directed = source && !edge?.inferred;
  const backwards = directed && reverse;
  const translation = directed && edge?.predicate === "文中对译";
  const note = edge && officeNote(relation(edge));
  const label = "第 " + number + " 步";
  return (
    <article aria-label={label} className="trail-step">
      <div className="trail-fact">
        <span className="trail-number">{label}</span>
        <Endpoint point={backwards ? to : from} />
        {source && edge ? (
          <span className="trail-verb" data-inferred={edge.inferred}>
            {edge.inferred ? "同段出现" : edge.predicate}
            {directed && <ArrowRight size={15} aria-hidden="true" />}
          </span>
        ) : <span className="trail-gap">与</span>}
        <Endpoint point={backwards ? from : to} />
        {backwards && <small>反向查看</small>}
      </div>
      {!source ? <p className="trail-notice">此步没有可核对的直接关系</p> : (
        <>
          {edge?.inferred && <p className="trail-notice">虚线仅表示同段提及，不能据此确定具体关系。</p>}
          {translation && <p className="trail-notice">原文并列标注了译名，两个名称分别保留。</p>}
          {note && <p className="trail-notice">{note}</p>}
          <blockquote>{source.excerpt}</blockquote>
          <div className="trail-source">
            <button type="button" className="text-link"
              aria-label={"查看" + label + "原文 " + source.title + " 第" + source.version + "版"}
              onClick={event => open(source, event.currentTarget)}>
              <BookOpen size={14} aria-hidden="true" />
              <span>{source.title}</span>
              <small>第{source.version}版</small>
            </button>
            {source.tags.map((tag, i) => <span key={i}>{tag}</span>)}
          </div>
        </>
      )}
    </article>
  );
}

export function BodyTrail({ entries, target, visit, onOpen }: {
  entries: Visit[];
  target?: Point;
  visit: (index: number) => void;
  onOpen: (source: BodyEvidence) => void;
}) {
  const { sheet } = useWorkspace();
  const [expanded, setExpanded] = useState(false);
  const trigger = useRef<HTMLButtonElement | null>(null);
  const id = useId();
  useEffect(() => {
    if (sheet || !trigger.current) return;
    const button = trigger.current;
    trigger.current = null;
    if (button.isConnected && document.activeElement === document.body) {
      button.focus({ preventScroll: true });
    }
  }, [sheet]);
  function open(source: BodyEvidence, button: HTMLButtonElement) {
    trigger.current = button;
    onOpen(source);
  }
  return (
    <>
      <nav className="atlas-recent" aria-label="在本次浏览中返回之前查看的对象">
        <span>最近查看</span>
        {entries.map((item, i) => {
          const shared = target?.label === item.label || entries.some(e => e.label === item.label && e.id !== item.id);
          const name = shared ? item.label + " · " + bodyKindLabel(item.kind) : item.label;
          return (
            <button type="button" className="filter-chip" key={item.id}
              aria-label={"回到 " + name} title={name} onClick={() => visit(i)}>
              {name}
            </button>
          );
        })}
        {target && <button type="button" className="text-link trail-toggle" aria-label="沿途依据"
          aria-controls={id} aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
          <Route size={15} aria-hidden="true" />沿途依据 · {entries.length} 步
          <ChevronDown size={14} aria-hidden="true" />
        </button>}
      </nav>
      {target && <section id={id} className="atlas-trail" aria-label="沿途依据" hidden={!expanded}>
        {expanded && <>
          <p className="trail-notice">
            仅保留最近 {MAX_STEPS} 步。每步展示当时所选或首条可见关系的一段原文，不能据此推断首尾关系。
          </p>
          {entries.map((from, i) => (
            <Step key={from.id} number={i + 1} from={from} to={entries[i + 1] ?? target} open={open} />
          ))}
        </>}
      </section>}
    </>
  );
}
