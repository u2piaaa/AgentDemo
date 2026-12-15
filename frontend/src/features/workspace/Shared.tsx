import { useEffect, useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import {
  ArrowLeft,
  ArrowRight,
  Beaker,
  BookOpen,
  BriefcaseBusiness,
  Check,
  Code2,
  Coffee,
  Compass,
  Folder,
  Heart,
  Leaf,
  Lightbulb,
  LoaderCircle,
  PenLine,
  Search,
  UserRound,
  X,
  type LucideIcon,
} from "lucide-react";
import { useWorkspace } from "./Workspace";
import { toggle, type Appearance } from "./types";

export const icons: Record<string, LucideIcon> = {
  folder: Folder,
  book: BookOpen,
  briefcase: BriefcaseBusiness,
  code: Code2,
  heart: Heart,
  beaker: Beaker,
  light: Lightbulb,
  pen: PenLine,
  leaf: Leaf,
  user: UserRound,
  coffee: Coffee,
  compass: Compass,
};
const colors = {
  iris: "紫罗兰",
  teal: "青碧",
  blue: "湖蓝",
  amber: "琥珀",
  rose: "玫瑰",
  slate: "岩灰",
  green: "松绿",
  coral: "珊瑚",
};

export function Mark({ size = 34 }: { size?: number }) {
  const id = useId().replaceAll(":", "");
  return (
    <svg width={size} height={size} viewBox="0 0 44 44" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id={id} x1="4" y1="3" x2="39" y2="42" gradientUnits="userSpaceOnUse">
          <stop stopColor="#8B80FF" />
          <stop offset=".6" stopColor="#6855DE" />
          <stop offset="1" stopColor="#5340B9" />
        </linearGradient>
      </defs>
      <rect width="44" height="44" rx="13" fill={`url(#${id})`} />
      <path d="m8 26 12-6.5a4 4 0 0 1 4 0L36 26l-12 6.5a4 4 0 0 1-4 0Z" fill="#B9AAFF" />
      <path d="m8 21 12-6.5a4 4 0 0 1 4 0L36 21l-12 6.5a4 4 0 0 1-4 0Z" fill="#DAD6FF" />
      <path d="m8 16 12-6.5a4 4 0 0 1 4 0L36 16l-12 6.5a4 4 0 0 1-4 0Z" fill="white" />
      <path d="m16 16 6-3.2 6 3.2-6 3.2Z" fill="#8276EB" />
    </svg>
  );
}

export function Emblem({ item, size = 18 }: { item: Appearance; size?: number }) {
  const Icon = icons[item.icon] ?? Folder;
  return (
    <span className="emblem" data-hue={item.color}>
      <Icon size={size} aria-hidden="true" />
    </span>
  );
}
export function AppearancePicker({ value, change }: { value: Appearance; change: (v: Appearance) => void }) {
  return (
    <div className="appearance">
      <div role="group" aria-label="图标">
        {Object.entries(icons).map(([name, Icon]) => (
          <button
            key={name}
            type="button"
            aria-label={name}
            aria-pressed={name === value.icon}
            onClick={() => change({ ...value, icon: name })}
          >
            <Icon size={18} />
          </button>
        ))}
      </div>
      <div role="group" aria-label="颜色">
        {Object.entries(colors).map(([name, title]) => (
          <button
            key={name}
            data-hue={name}
            type="button"
            aria-label={title}
            title={title}
            aria-pressed={name === value.color}
            onClick={() => change({ ...value, color: name })}
          >
            <span>{name === value.color && <Check size={14} />}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

export function Modal({
  title,
  children,
  wide = false,
  busy = false,
  close,
}: {
  title: string;
  children: ReactNode;
  wide?: boolean;
  busy?: boolean;
  close: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const node = ref.current!;
    if (node.showModal) node.showModal();
    else node.setAttribute("open", "");
    node.querySelector<HTMLElement>("[data-focus]")?.focus();
    return () => {
      node.close?.();
    };
  }, []);
  return createPortal(
    <dialog
      ref={ref}
      className={`workspace-dialog${wide ? " wide" : ""}`}
      aria-labelledby={id}
      onKeyDown={(e) => {
        if (
          e.key === "Escape" &&
          !e.nativeEvent.isComposing &&
          e.target instanceof HTMLInputElement &&
          e.target.type === "search"
        ) {
          e.preventDefault();
          if (!busy) close();
        }
      }}
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) close();
      }}
      onClick={(e) => {
        if (e.target === ref.current && !busy) {
          const r = ref.current.getBoundingClientRect();
          if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) close();
        }
      }}
    >
      <div className="dialog-heading">
        <h2 id={id}>{title}</h2>
        <button className="icon-button" aria-label="关闭" type="button" disabled={busy} onClick={close}>
          <X size={19} />
        </button>
      </div>
      {children}
    </dialog>,
    document.body,
  );
}
export function SpaceChecks({ ids, change }: { ids: string[]; change: (value: string[]) => void }) {
  const { spaces } = useWorkspace();
  return (
    <fieldset className="space-checks">
      <legend>加入空间</legend>
      {spaces.length ? (
        <div className="chip-group">
          {spaces.map((s) => (
            <button
              type="button"
              key={s.id}
              className="filter-chip"
              aria-pressed={ids.includes(s.id)}
              onClick={() => change(toggle(ids, s.id))}
            >
              <Emblem item={s} size={14} />
              {s.name}
              {ids.includes(s.id) && <Check size={14} />}
            </button>
          ))}
        </div>
      ) : (
        <p className="muted">会保存在通用资料库，创建空间后也可分配。</p>
      )}
    </fieldset>
  );
}
export function Status({
  loading,
  error,
  children,
}: {
  loading?: boolean;
  error?: string;
  children?: ReactNode;
}) {
  return error ? (
    <p role="alert" className="inline-error">
      {error}
    </p>
  ) : loading ? (
    <p className="busy-line" role="status">
      <LoaderCircle className="spin" size={17} />
      正在加载…
    </p>
  ) : (
    <>{children}</>
  );
}
export function SearchBox({
  label,
  value,
  change,
  focus,
}: {
  focus?: boolean;
  label: string;
  value: string;
  change: (s: string) => void;
}) {
  return (
    <label className="work-search">
      <Search size={17} />
      <input
        data-focus={focus || undefined}
        type="search"
        value={value}
        maxLength={160}
        placeholder={label}
        aria-label={label}
        onChange={(e) => change(e.target.value)}
      />
    </label>
  );
}
export function Pages({
  total,
  step,
  offset,
  change,
}: {
  total: number;
  step: number;
  offset: number;
  change: (v: number) => void;
}) {
  if (total <= step && !offset) return null;
  return (
    <div className="pagination">
      <button
        className="icon-button"
        aria-label="上一页"
        disabled={!offset}
        onClick={() => change(Math.max(0, offset - step))}
      >
        <ArrowLeft size={18} />
      </button>
      <span>
        {offset + 1}–{Math.min(total, offset + step)} / {total}
      </span>
      <button
        className="icon-button"
        aria-label="下一页"
        disabled={offset + step >= total}
        onClick={() => change(offset + step)}
      >
        <ArrowRight size={18} />
      </button>
    </div>
  );
}
export function Empty({
  icon: Icon,
  title,
  children,
}: {
  icon: LucideIcon;
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="work-empty">
      <div>
        <Icon size={27} />
      </div>
      <h3>{title}</h3>
      {children}
    </div>
  );
}
export function downloadText(name: string, content: string, type = "text/plain") {
  const url = URL.createObjectURL(new Blob([content], { type: type + ";charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name.replace(/[<>:"/\\|?*]/g, "_");
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
