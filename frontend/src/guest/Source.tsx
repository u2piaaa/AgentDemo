import { useEffect, useId, useRef, useState } from "react";
import { ArrowRight, Check, FileUp, Network, NotebookText } from "lucide-react";
import { describe, readDocument, type Fact } from "./client";

const sample = "海棠项目的负责人是林夏。海棠项目的预算是二十万元。\n海棠项目的会议地点是青云厅。";
export const starter = "海棠项目的负责人是谁？";

function reveal(target: HTMLElement | null, focus = false) {
  const panel = target?.closest(".guest-source");
  if (!target || !panel || getComputedStyle(panel).display === "none") return;
  // A slow request must not take focus back from someone already typing in chat.
  if (document.activeElement !== document.body && !panel.contains(document.activeElement)) return;
  if (focus) target.focus({preventScroll: true});
  target.scrollIntoView?.({block: focus ? "start" : "nearest"});
}

function FactRow({ fact, ask }: {fact: Fact; ask: (q: string) => void}) {
  const origin = fact.links.find(l => l.kind === "project");
  const values = fact.links.filter(l => !["topic", "project"].includes(l.kind));
  const label = origin?.label.trim() ?? "";
  const project = !label || /(?:项目|工程)$/.test(label) ? label : label + "项目";
  const person = values[0]?.kind === "person" || ["负责人", "对接人"].includes(fact.kind);
  const question = person ? "是谁？" : values[0]?.kind === "date" ? "是什么时候？" :
    values[0]?.kind === "amount" ? "是多少？" : "是什么？";
  return <li>
    {origin && values.length > 0 && <div className="guest-edge">
      <b>{origin.label}</b><span>{fact.kind}</span><ArrowRight size={14} />
      <b>{values[0].label}</b>
    </div>}
    <p>{fact.phrase}</p>
    <button onClick={() => ask(project ? project + "的" + fact.kind + question : fact.phrase)}>
      引用提问<ArrowRight size={15} />
    </button>
  </li>;
}

type Props = {
  text: string; busy: boolean; setSource: (text: string) => Promise<boolean>;
  ask: (value: string) => void; dismiss: () => void;
  drawMap: (current: () => boolean) => Promise<Fact[] | null>;
};

export function Source({text, busy, setSource, ask, dismiss, drawMap}: Props) {
  const [draft, setDraft] = useState(text);
  const [reading, setReading] = useState(false);
  const [facts, setFacts] = useState<Fact[] | null>(null);
  const [problem, setProblem] = useState("");
  const [drawing, setDrawing] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const editor = useRef<HTMLTextAreaElement>(null);
  const result = useRef<HTMLHeadingElement>(null);
  const alert = useRef<HTMLParagraphElement>(null);
  const help = useId();
  const was = useRef(text);
  const version = useRef(0);
  const changed = draft.trim() !== text;
  const blocked = busy || drawing || reading;
  useEffect(() => {
    const previous = was.current;
    was.current = text;
    version.current++;
    setFacts(null);
    setProblem("");
    setDraft(d => d.trim() === previous || d.trim() === text ? text : d);
    return () => { version.current++; };
  }, [text]);
  useEffect(() => { if (facts) reveal(result.current, true); }, [facts]);
  useEffect(() => { if (problem) reveal(alert.current); }, [problem]);

  function allows(value: string) {
    // Native maxlength counts UTF-16 units and can truncate a paste before onChange.
    if (value.length > 24000 || Array.from(value).length > 12000) {
      setProblem("资料最多 12,000 字，本次未写入。请缩短内容后重试。");
      return false;
    }
    if (/[\0\uD800-\uDFFF]/u.test(value)) {
      setProblem("文字包含无效字符，本次未写入。请重新选取完整的文字。");
      return false;
    }
    return true;
  }

  async function draw() {
    setDrawing(true);
    setFacts(null);
    setProblem("");
    const turn = version.current;
    const current = () => turn === version.current;
    try {
      const data = await drawMap(current);
      if (current()) setFacts(data);
    } catch (err) {
      if (current()) setProblem(describe(err));
    } finally { setDrawing(false); }
  }

  return <section className="guest-source" aria-label="临时资料">
    <div className="guest-section-title"><NotebookText size={20} /><h2>临时资料</h2></div>
    <p>粘贴文字或从本机读取一份文件。点「使用资料」后才发送文字，文件名留在浏览器里。</p>
    <div className="guest-file-actions">
      <input hidden type="file" accept=".md,.txt" ref={file} onChange={async e => {
        const item = e.target.files?.[0];
        e.target.value = "";
        if (!item || blocked) return;
        const before = version.current;
        setReading(true);
        setProblem("");
        try {
          const next = await readDocument(item);
          if (before !== version.current) {
            setProblem("资料已更新，本次未导入。请核对后重新选择文件。");
            return;
          }
          if (draft && !window.confirm("用文件内容替换编辑框里的文字？")) return;
          setDraft(next);
          reveal(editor.current, true);
        } catch (e) {
          setProblem((e as Error).message + (draft ? "原文已保留。" : ""));
        } finally { setReading(false); }
      }} />
      <button disabled={blocked} onClick={() => file.current?.click()}><FileUp size={16} />{reading ? "读取中…" : "导入 TXT / MD"}</button>
      {!draft.trim() && <button disabled={blocked} onClick={() => {
        setDraft(sample); setProblem(""); editor.current?.focus();
      }}>填入示例</button>}
    </div>
    <textarea aria-label="资料正文" rows={8} ref={editor} value={draft} readOnly={blocked}
      aria-describedby={help} placeholder="粘贴一段资料，或试试上面的示例…"
      onPaste={e => {
        const {value, selectionStart, selectionEnd} = e.currentTarget;
        const inserted = e.clipboardData.getData("text/plain").replace(/\r\n?/g, "\n");
        if (blocked || !allows(value.slice(0, selectionStart) + inserted + value.slice(selectionEnd))) {
          e.preventDefault();
        }
      }}
      onChange={e => {
        if (!allows(e.currentTarget.value)) {
          // Repeated invalid input may keep the same error and skip a render.
          e.currentTarget.value = draft;
          return;
        }
        setDraft(e.currentTarget.value);
        setProblem("");
      }}/>
    <div id={help} className="guest-source-stats"><span>{changed ? "尚未应用" : text ? "已应用" : "未添加"}</span>
      <span>{Array.from(draft).length.toLocaleString("zh-CN")} / 12,000</span></div>
    {problem && <p ref={alert} className="guest-error" role="alert">{problem}</p>}
    <button className="guest-action" disabled={!changed || blocked} onClick={async () => {
      if (text && !window.confirm("更新后，已有回答和引用仍会保留。要继续吗？")) return;
      setProblem("");
      if (await setSource(draft.trim())) { setDraft(draft.trim()); dismiss(); }
    }}><Check size={18}/>{!draft.trim() && text ? "移除资料" : "使用资料"}</button>
    {text && <button className="guest-show-map" onClick={draw} disabled={blocked || changed}>
      <Network size={17} />{drawing ? "正在提取关系…" : "查看知识图谱"}
    </button>}
    {changed && text && <details className="guest-applied">
      <summary>查看当前已应用的资料</summary>
      <p tabIndex={0}>{text}</p>
    </details>}
    {facts && !changed && <div className="guest-map" aria-live="polite">
      <h3 ref={result} tabIndex={-1}>知识图谱</h3>
      {facts.length ? <ul>{facts.map((f,i) => <FactRow key={i} fact={f} ask={ask}/>)}</ul> :
        <p>暂时没有识别到关系。可以试试「海棠项目的负责人是林夏。」这样的完整句子。</p>}
    </div>}
  </section>;
}
