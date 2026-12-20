import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import {
  ArrowUpRight,
  ArrowDownToLine,
  BookmarkPlus,
  BrainCircuit,
  BookOpen,
  Box,
  CalendarClock,
  Check,
  ChevronDown,
  ClipboardList,
  FilePlus2,
  FileText,
  Folder,
  FolderPlus,
  GitFork,
  Globe2,
  Layers3,
  ListFilter,
  LoaderCircle,
  MessagesSquare,
  Plus,
  ScanText,
  ShieldOff,
  Sparkles,
  UserRound,
  UserRoundPlus,
  Workflow,
  Wand2,
  X,
  type LucideIcon,
} from "lucide-react";
import { workspaceApi } from "../../api";
import { useModalLayer } from "../../lib/useModalLayer";
import type { Citation, Conversation } from "../../types";
import type { DraftMessage } from "../runtime/runtimeTrace";
import { CopyButton, MessageContent } from "../chat/MessageContent";
import { Emblem } from "./Shared";
import { ModelSettingsLink, inClient, onDevice } from "./LocalAccess";
import { fetchedSources, webEvidence, type WebExcerpt } from "./fetchedSources";
import { graphEvidence } from "./graphEvidence";
import { WebSources } from "./WebSources";
import { useAction, useWorkspace } from "./Workspace";
import {
  agentLimit,
  allowsAgent,
  allowsGraphRecall,
  freshOptions,
  modelLabel,
  sameScope,
  spaceLabel,
  toggle,
  toolsEnabled,
  type Answer,
  type Options,
  type WorkspaceTrace,
} from "./types";

function Menu({
  icon: Icon,
  label,
  title,
  children,
  disabled,
  style = "",
}: {
  icon: LucideIcon;
  label?: string;
  title: string;
  disabled?: boolean;
  style?: string;
  children: (close: () => void) => ReactNode;
}) {
  const [show, setShow] = useState(false);
  const control = useRef<HTMLButtonElement>(null);
  const close = () => setShow(false);
  const ref = useModalLayer<HTMLDivElement>(show, close);
  useLayoutEffect(() => {
    if (!show) return;
    function position() {
      const anchor = control.current?.getBoundingClientRect();
      const box = ref.current;
      if (!anchor || !box) return;
      const viewport = window.visualViewport;
      const width = viewport?.width ?? window.innerWidth;
      const height = viewport?.height ?? window.innerHeight;
      box.style.maxHeight = Math.min(500, height - 26) + "px";
      const above = anchor.top - box.offsetHeight - 8;
      const y = above > 10 ? above : anchor.bottom + 8;
      box.style.top = Math.max(12, Math.min(y, height - box.offsetHeight - 12)) + "px";
      box.style.left = Math.max(12, Math.min(anchor.left, width - box.offsetWidth - 12)) + "px";
    }
    position();
    const resize = typeof ResizeObserver === "function" ? new ResizeObserver(position) : null;
    resize?.observe(ref.current!);
    window.addEventListener("resize", position);
    window.visualViewport?.addEventListener("resize", position);
    return () => {
      resize?.disconnect();
      window.removeEventListener("resize", position);
      window.visualViewport?.removeEventListener("resize", position);
    };
  }, [show, ref]);
  useEffect(() => {
    if (disabled) close();
  }, [disabled]);
  return (
    <>
      <button
        type="button"
        className={`chat-control ${style}`}
        title={title}
        aria-label={label ? title + "，" + label : title}
        aria-haspopup="dialog"
        ref={control}
        aria-expanded={show}
        disabled={disabled}
        onClick={() => setShow(!show)}
      >
        <Icon size={17} />
        {label && (
          <>
            <span>{label}</span>
            <ChevronDown size={13} />
          </>
        )}
      </button>
      {show &&
        createPortal(
          <div
            className="menu-cover"
            onMouseDown={(e) => {
              if (e.target === e.currentTarget) close();
            }}
          >
            <div role="dialog" ref={ref} className="floating-menu" aria-label={title}>
              <div className="floating-title">
                {title}
                <button type="button" className="icon-button" aria-label="关闭" onClick={close}>
                  <X size={17} />
                </button>
              </div>
              {children(close)}
            </div>
          </div>,
          document.body,
        )}
    </>
  );
}

function Choice({
  icon: Icon,
  label,
  hint,
  active,
  click,
  disabled,
}: {
  icon?: LucideIcon;
  label: string;
  hint?: string;
  active?: boolean;
  click: () => void;
  disabled?: boolean;
}) {
  return (
    <button type="button" className="menu-choice" disabled={disabled} aria-pressed={active} onClick={click}>
      {Icon && <Icon size={17} />}
      <span>
        {label}
        {hint && <small>{hint}</small>}
      </span>
      {active && <Check size={16} />}
    </button>
  );
}

function ScopeEditor({ bound, close }: { bound: boolean; close: () => void }) {
  const { options, spaces, compose, setOptions, open, navigate, selection, server } = useWorkspace();
  const [scope, setScope] = useState(options.scope);
  const [earlier, setEarlier] = useState(options.recall_earlier ?? false);
  const [graphRecall, setGraphRecall] = useState(options.graph_recall);
  const graphHint = useId();
  const change = bound && !sameScope(scope, options.scope);
  function apply() {
    const next: Options = {
      ...options,
      scope,
      remember: false,
      recall_earlier: scope.mode === "conversation" && earlier,
    };
    if (graphRecall !== undefined) next.graph_recall = graphRecall;
    if (scope.mode === "none") {
      next.persona_id = null;
      next.include_global = false;
      next.semantic = false;
    }
    close();
    if (change) compose(next);
    else setOptions({ ...next, remember: sameScope(scope, options.scope) && options.remember });
  }
  return (
    <>
      <Choice
        label="通用"
        icon={Layers3}
        hint="资料库、记忆片段和当前对话附件"
        active={scope.mode === "universal"}
        click={() => setScope(freshOptions().scope)}
      />
      <Choice
        label="仅本对话"
        icon={MessagesSquare}
        hint="保留本对话历史和附件，不查跨会话资料库"
        active={scope.mode === "conversation"}
        click={() => setScope({ ...freshOptions().scope, mode: "conversation" })}
      />
      {scope.mode === "conversation" && (
        <>
          <label className="check-option">
            <input type="checkbox" checked={earlier} onChange={(e) => setEarlier(e.target.checked)} />
            检索本对话早期原文
          </label>
          <p className="control-hint">
            从近期窗口外的消息中按关键词查找，最多提供一组相邻问答。此项独立于自动摘要。
          </p>
        </>
      )}
      <Choice
        label="无记忆"
        icon={ShieldOff}
        hint={`只发送本次问题，不读历史、不调用工具。对话仍保存在${server ? "服务器" : "本机"}。`}
        active={scope.mode === "none"}
        click={() => setScope({ ...freshOptions().scope, mode: "none" })}
      />
      {options.scope.mode === "items" ? (
        <Choice
          icon={FileText}
          label={spaceLabel(options.scope, spaces)}
          hint={selection.data?.map((s) => s.title).join("、") ?? "从资料库选择"}
          active={scope.mode === "items"}
          click={() => setScope(options.scope)}
        />
      ) : (
        <Choice
          icon={FileText}
          label="选择特定资料"
          hint="前往资料库，选 1 至 8 份对照提问"
          click={() => {
            close();
            navigate("library");
          }}
        />
      )}
      <div className="menu-label">项目空间 · 可多选</div>
      {spaces.map((s) => (
        <button
          type="button"
          key={s.id}
          className="menu-choice"
          aria-pressed={scope.space_ids.includes(s.id)}
          onClick={() => {
            const ids = toggle(scope.space_ids, s.id);
            setScope({ mode: "spaces", space_ids: ids, edition: scope.edition });
          }}
        >
          <Emblem item={s} size={15} />
          <span>
            {s.name}
            <small>
              {s.documents} 份文档 · {s.episodes} 条片段
            </small>
          </span>
          {scope.space_ids.includes(s.id) && <Check size={16} />}
        </button>
      ))}
      {!spaces.length && (
        <Choice
          icon={FolderPlus}
          label="创建空间"
          click={() => {
            close();
            open({ type: "space" });
          }}
        />
      )}
      {(scope.mode === "universal" || scope.mode === "spaces" || scope.mode === "items") && (
        <label className="check-option">
          <input
            type="checkbox"
            checked={scope.edition === "first"}
            onChange={(e) => setScope({ ...scope, edition: e.target.checked ? "first" : "current" })}
          />
          查阅资料初版
        </label>
      )}
      {allowsGraphRecall(scope) && (
        <>
          <label className="check-option">
            <input
              type="checkbox"
              aria-describedby={graphHint}
              checked={graphRecall !== false}
              onChange={(e) => setGraphRecall(e.target.checked)}
            />
            关联检索
          </label>
          <p id={graphHint} className="control-hint">
            仅在所选范围内，沿知识图谱的关系补查原文。关闭后仍可直接检索。
          </p>
        </>
      )}
      <button
        type="button"
        className="primary-action apply-choice"
        onClick={apply}
        disabled={
          scope.mode === "spaces" &&
          (!scope.space_ids.length ||
            scope.space_ids.length > 32 ||
            scope.space_ids.some((id) => !spaces.some((s) => s.id === id)))
        }
      >
        {change ? "以此范围开启新对话" : "应用范围"}
      </button>
    </>
  );
}

function ModelEditor() {
  const { options, setOptions, catalog, local, identity, navigate, server } = useWorkspace();
  const [compare, setCompare] = useState(!options.auto_route && options.model_ids.length > 1);
  const targets = catalog?.models ?? [];
  const ids = options.model_ids;
  const group = catalog?.route_groups?.find((g) => g.includes(ids[0]));
  function automatic(enabled: boolean) {
    const other = group?.includes(ids[1]) ? ids[1] : group?.find((key) => key !== ids[0]);
    if (enabled && !other) return;
    setCompare(false);
    setOptions({
      ...options,
      model_ids: enabled && other ? [ids[0], other] : [ids[0]],
      auto_route: enabled,
      effort: null,
    });
  }
  function pickLane(index: number, id: string) {
    const next = [...ids];
    if (id === ids[1 - index]) next[1 - index] = ids[index];
    next[index] = id;
    setOptions({ ...options, model_ids: next });
  }
  function select(key: string) {
    const simple = key === "local";
    const selected = compare && !simple && !local ? toggle(ids, key) : [key];
    if (selected.length > 3 || !selected.length) return;
    if (simple) setCompare(false);
    setOptions({
      ...options,
      model_ids: selected,
      ...(key.startsWith("loop-") && !ids.includes(key)
        ? { tools_enabled: false, semantic: false, effort: null }
        : {}),
      ...(simple
        ? { persona_id: null, include_global: false, semantic: false, remember: false, effort: null }
        : {}),
    });
  }
  return (
    <>
      {(group || options.auto_route) && (
        <label className="check-option">
          <input
            type="checkbox"
            checked={!!options.auto_route}
            onChange={(e) => automatic(e.target.checked)}
          />
          按问题自动选择模型
        </label>
      )}
      {options.auto_route ? (
        group && ids.every((id) => group.includes(id)) ? (
          <div className="auto-route">
            {["常用模型", "深度分析"].map((label, index) => (
              <label className="inline-select" key={label}>
                {label}
                <select
                  aria-label={label}
                  value={ids[index]}
                  onChange={(e) => pickLane(index, e.target.value)}
                >
                  {targets
                    .filter((t) => group.includes(t.id))
                    .map((t) => (
                      <option key={t.id} value={t.id}>
                        {modelLabel(t, server)}
                      </option>
                    ))}
                </select>
              </label>
            ))}
            <p className="control-hint">
              {server ? "服务器" : "本机"}按问题文本判断。长问题、推导、重构或多项问题用深度分析模型。其余使用常用模型。每轮只选一个，同一服务内切换。
            </p>
            <p className="control-hint">取消自动选择后可手动选模型、调整推理强度或并排对照。</p>
          </div>
        ) : (
          <p className="control-hint">候选模型已变化，请取消自动选择并重新配置。</p>
        )
      ) : (
        <>
          {targets.filter((t) => t.id !== "local").length >= 2 && (
            <label className="check-option">
              <input
                type="checkbox"
                checked={compare}
                onChange={(e) => {
                  setCompare(e.target.checked);
                  if (!e.target.checked) setOptions({ ...options, model_ids: ids.slice(0, 1) });
                }}
              />
              并排对照 · 最多三个模型
            </label>
          )}
          {targets.map((t) => (
            <Choice
              key={t.id}
              label={modelLabel(t, server)}
              icon={t.id === "local" ? ScanText : Box}
              hint={
                t.id === "local"
                  ? server ? "在服务器查找原文，不调用对话模型" : "本机查找原文，不联网、不生成回答"
                  : t.provider === "loopback"
                    ? (server ? "服务器推理 · " : "本机推理 · ") + t.host
                    : t.group === "secondary" || t.id === "openai"
                      ? "第二对话 · " + t.host
                      : t.group?.includes(":") ? t.group.split(":")[1] + " · " + t.host : t.host
              }
              active={ids.includes(t.id)}
              click={() => select(t.id)}
              disabled={compare && ids.length === 3 && !ids.includes(t.id) && t.id !== "local"}
            />
          ))}
          {compare && (
            <p className="control-hint">问题与同一批资料会发送给选中的每个模型。默认沿用首个成功的回答。</p>
          )}
          {!local && (
            <label className="inline-select">
              推理强度
              <select
                value={options.effort ?? ""}
                onChange={(e) =>
                  setOptions({ ...options, effort: (e.target.value as Options["effort"]) || null })
                }
              >
                <option value="">服务默认</option>
                <option value="low">低</option>
                <option value="medium">中</option>
                <option value="high">高</option>
              </select>
            </label>
          )}
          {!local && <p className="control-hint">仅支持推理强度的模型可手动调整。</p>}
        </>
      )}
      <div className="model-setup">
        {targets.length === 1 && targets[0].id === "local" && (
          <p className="control-hint">{server ? "当前未配置对话模型。需要生成回答时，请联系部署者。" : "需要生成回答时，可以接入本机模型或兼容服务。"}</p>
        )}
        {!server && (inClient() || (identity && onDevice())) ? (
          <ModelSettingsLink />
        ) : (
          <>
            {!server && onDevice() && <p className="control-hint">使用 Windows 客户端时，右键系统托盘中的 AgentDemo 图标，选择「模型设置」。</p>}
            <button className="text-link" type="button" onClick={() => navigate("settings")}>
              {server ? "查看服务器模型与数据去向" : "查看模型配置方法"}<ArrowUpRight size={14} />
            </button>
          </>
        )}
      </div>
    </>
  );
}

export function ChatControls({
  conversation,
  bound,
  busy,
  canTask,
  attach,
  schedule,
  background,
}: {
  conversation: string | null;
  bound: boolean;
  busy: boolean;
  canTask: boolean;
  attach: () => void;
  schedule: () => void;
  background: () => void;
}) {
  const {
    options: opts,
    server,
    setOptions,
    spaces,
    presets,
    catalog,
    local,
    open,
    navigate,
    preferences,
  } = useWorkspace();
  const scope = opts.scope;
  const stepLimit = agentLimit(catalog);
  const steps = Math.min(opts.agent_steps ?? 4, stepLimit);
  const models = opts.model_ids.map((id) => modelLabel(catalog?.models.find((m) => m.id === id), server));
  const persona = presets.find((p) => p.id === opts.persona_id);
  const canRemember = scope.space_ids.length === 1 && scope.edition === "current" && !local;
  const hasTools = !server || catalog?.search?.configured === true;
  return (
    <div className="chat-controls">
      <Menu icon={Plus} title="添加与操作" disabled={busy} style="add-control">
        {(close) => (
          <>
            {scope.mode !== "none" && (
              <>
                {scope.mode !== "conversation" && scope.mode !== "items" && (
                  <Choice
                    icon={FilePlus2}
                    label="导入资料"
                    hint={scope.mode === "spaces" ? "加入本轮选中的项目" : "保存到资料库，跨会话使用"}
                    click={() => {
                      close();
                      open({ type: "add", mode: "upload", ids: scope.space_ids });
                    }}
                  />
                )}
                {(scope.mode === "universal" || scope.mode === "conversation") && (
                  <Choice
                    icon={ArrowDownToLine}
                    label="仅附到当前对话"
                    hint={
                      opts.semantic
                        ? "不加入资料库，提取的文本会发送至向量服务"
                        : server ? "上传到当前服务器，仅在本对话建立索引" : "不加入资料库，仅在本机建立索引"
                    }
                    click={() => {
                      close();
                      attach();
                    }}
                  />
                )}
                {!local && !server && (
                  <Choice
                    icon={Globe2}
                    label="读取网页"
                    hint="发送链接，确认工具后读取"
                    click={() => {
                      close();
                      open({ type: "add", mode: "web", ids: scope.space_ids });
                    }}
                  />
                )}
              </>
            )}
            <Choice
              icon={Wand2}
              label="常用应用"
              click={() => {
                close();
                navigate("workflows");
              }}
            />
            <div className="menu-label">执行任务</div>
            <Choice
              icon={CalendarClock}
              label="定时执行"
              disabled={!canTask || opts.agent_mode}
              click={() => {
                close();
                schedule();
              }}
            />
            <Choice
              icon={ClipboardList}
              label="后台执行"
              disabled={!canTask || opts.agent_mode}
              click={() => {
                close();
                background();
              }}
            />
            {opts.agent_mode ? <p className="control-hint">分步执行需要你在对话中确认。关闭后可设置后台或定时任务。</p>
              : !canTask && <p className="control-hint">输入任务后即可选择执行方式。</p>}
          </>
        )}
      </Menu>
      <Menu
        icon={scope.mode === "none" ? ShieldOff : scope.mode === "spaces" ? Folder : Layers3}
        label={spaceLabel(scope, spaces)}
        style="scope-control"
        title="记忆范围"
        disabled={busy}
      >
        {(close) => <ScopeEditor bound={bound} close={close} />}
      </Menu>
      {!local && scope.mode !== "none" && (
        <Menu
          icon={persona ? UserRound : ListFilter}
          label={persona?.name ?? "偏好"}
          title="画像与记忆"
          disabled={busy}
          style="persona-control"
        >
          {(close) => (
            <>
              <Choice label="管理长期记忆" icon={BrainCircuit}
                hint={preferences.memory_enabled === false ? "已暂停" : "查看来源、更正或暂停自动记忆"}
                click={() => {close();navigate("memories");}}/>
              {!!preferences.traits.length && (
                <label className="check-option">
                  <input
                    type="checkbox"
                    checked={opts.include_global ?? false}
                    onChange={(e) => setOptions({ ...opts, include_global: e.target.checked })}
                  />
                  使用通用特征 · {preferences.traits.filter((t) => t.enabled).length} 条启用
                </label>
              )}
              <Choice
                icon={UserRound}
                label="不使用场景画像"
                active={!opts.persona_id}
                click={() => setOptions({ ...opts, persona_id: null })}
              />
              {presets
                .filter((p) => p.kind === "persona")
                .map((p) => (
                  <Choice
                    key={p.id}
                    label={p.name}
                    hint={p.instructions.slice(0, 56)}
                    active={opts.persona_id === p.id}
                    click={() => setOptions({ ...opts, persona_id: p.id })}
                  />
                ))}
              <Choice
                label="管理画像"
                icon={ArrowUpRight}
                click={() => {
                  close();
                  navigate("personas");
                }}
              />
              <label className="check-option">
                <input
                  type="checkbox"
                  checked={opts.summaries_enabled !== false}
                  onChange={(e) => setOptions({ ...opts, summaries_enabled: e.target.checked })}
                />
                读取和更新会话摘要
              </label>
              <p className="control-hint">
                长对话中，模型可把较早消息压缩为摘要。关闭后仍保留近期消息和已选资料，早期原文检索单独设置。
              </p>
              {conversation && (
                <button
                  className="text-link"
                  type="button"
                  onClick={() => {
                    close();
                    open({ type: "summaries", id: conversation });
                  }}
                >
                  管理会话摘要
                  <ArrowUpRight size={15} />
                </button>
              )}
              {canRemember && (
                <label className="check-option">
                  <input
                    type="checkbox"
                    checked={opts.remember}
                    onChange={(e) => setOptions({ ...opts, remember: e.target.checked })}
                  />
                  在此空间自动保存问答
                </label>
              )}
              {canRemember && (
                <p className="control-hint">问题和主回答会成为可检索的记忆片段。没有结果的工具提示仅留在对话中。删除源对话会一并删除片段。</p>
              )}
              {hasTools && <label className="check-option">
                <input
                  type="checkbox"
                  checked={toolsEnabled(opts)}
                  onChange={(e) => setOptions({ ...opts, tools_enabled: e.target.checked })}
                />
                允许使用工具
              </label>}
              <p className="control-hint">
                {!hasTools ? "当前服务器未接入联网搜索。" : server
                  ? "仅支持联网搜索，每次发送查询前都需要确认。待审批操作需单独取消。"
                  : "关闭后仅用对话与选定资料回答，不执行搜索、网页读取、插件或 MCP 工具。待审批操作需单独取消。"}
              </p>
              {(catalog?.embedding_host || catalog?.rerank_host) && (
                <>
                  <label className="check-option">
                    <input
                      type="checkbox"
                      checked={opts.semantic}
                      onChange={(e) => setOptions({ ...opts, semantic: e.target.checked })}
                    />
                    启用外部语义检索
                  </label>
                  <p className="control-hint">
                    {catalog.embedding_host && `问题向量化由 ${catalog.embedding_host} 处理。`}
                    {catalog.rerank_host && `问题及候选片段由 ${catalog.rerank_host} 重排。`}
                  </p>
                </>
              )}
            </>
          )}
        </Menu>
      )}
      {!local && scope.mode !== "none" && (hasTools || opts.agent_mode) && (
        <Menu icon={Workflow} title="分步执行" style={opts.agent_mode ? "agent-control active" : "agent-control"}
          label={opts.agent_mode ? `分步 · ${steps}` : "分步"} disabled={busy || !catalog}>
          {() => (
            <>
              <label className="check-option">
                <input type="checkbox" checked={!!opts.agent_mode} disabled={!allowsAgent(opts)}
                  onChange={(e) => setOptions({
                    ...opts, agent_mode: e.target.checked, agent_steps: steps,
                    ...(e.target.checked ? { tools_enabled: true } : {}),
                  })} />
                开启分步执行
              </label>
              {!hasTools ? <p className="control-hint">当前服务器未接入联网搜索，请关闭分步执行。</p> : !allowsAgent(opts)
                ? <p className="control-hint">请先选择一个对话模型，并关闭自动选择或并排回答。</p>
                : (
                  <>
                    <p className="control-hint">
                      {toolsEnabled(opts) ? "" : "开启后也会允许使用工具。"}
                      模型可根据上一步的结果选择下一个工具，每次执行前都需要你确认。取消即停止。
                    </p>
                    <label className="agent-step-limit">
                      最多执行
                      <select value={steps} aria-label="分步执行上限"
                        onChange={(e) => setOptions({ ...opts, agent_steps: Number(e.target.value) })}>
                        {Array.from({ length: stepLimit }, (_, index) => (
                          <option key={index} value={index + 1}>{index + 1} 步</option>
                        ))}
                      </select>
                    </label>
                    <p className="control-hint">
                      问题、候选工具说明和已执行的结果片段会发给所选模型。{server ? "每次搜索占一步" : "搜索和逐页读取各占一步"}，达到上限后按已有内容回答。
                    </p>
                  </>
                )}
            </>
          )}
        </Menu>
      )}
      <Menu
        icon={local ? ScanText : Sparkles}
        title="选择模型"
        label={opts.auto_route ? "自动选择" : models.join(" / ") || "选择模型"}
        disabled={busy || !catalog}
        style="model-control"
      >
        {() => <ModelEditor />}
      </Menu>
    </div>
  );
}

export function SelectedSources() {
  const { selection, open } = useWorkspace();
  if (!selection.data?.length) return null;
  return (
    <div className="selected-sources" aria-label="所选资料">
      {selection.data.map((s) => (
        <button
          type="button"
          key={s.id}
          className="filter-chip"
          title={s.title}
          onClick={() => open({ type: "detail", id: s.id, version: s.version })}
        >
          <FileText size={15} />
          <span>{s.title}</span>v{s.version}
        </button>
      ))}
    </div>
  );
}
export function RoutingHint() {
  const { catalog, options, local, unavailable, loadError, refresh, selection, preferences, server } = useWorkspace();
  if (loadError)
    return (
      <button className="text-link inline-error" type="button" onClick={refresh}>
        工作区未就绪，点击重试
      </button>
    );
  if (!catalog) return <span>正在读取模型配置…</span>;
  if (selection.loading) return <span>正在核对资料版本…</span>;
  if (selection.error)
    return (
      <button type="button" className="text-link inline-error" onClick={refresh}>
        {selection.error} · 重试
      </button>
    );
  if (unavailable) return <span className="inline-error">所选空间、画像或模型已不可用，请重新选择。</span>;
  const hosts = [...new Set(options.model_ids.map((id) => catalog.models.find((m) => m.id === id)?.host))];
  const memory = options.scope.edition === "current" && ["universal","spaces"].includes(options.scope.mode)
    ? preferences.memory_enabled === false ? " · 长期记忆暂停" :
      options.scope.space_ids.length > 1 ? " · 仅读长期记忆" : " · 自动记忆开启"
    : "";
  if (local)
    return (
      <span>
        {options.scope.mode === "none"
          ? "无记忆已关闭本地检索，生成回答需要对话模型"
          : `${server ? "服务器" : "本机"}${catalog.local_encoder ? "语义" : "关键词"}检索 · 不调用对话模型或工具`}
        {memory}
      </span>
    );
  const prefix = options.scope.mode === "none" ? "只发送当前问题" : "问题与相关上下文";
  return (
    <span>
      {prefix} → {hosts.join("、")}
      {options.agent_mode && ` · 逐步确认，最多 ${options.agent_steps} 步`}
      {options.auto_route && " · 自动选择一个模型"}
      {options.include_global && preferences.traits.some((t) => t.enabled) && " · 通用特征"}
      {options.remember && " · 自动保存问答"}
      {options.scope.mode === "conversation" && options.recall_earlier && " · 回查早期原文"}
      {!toolsEnabled(options) && options.scope.mode !== "none" && " · 工具关闭"}
      {memory}
      {options.semantic && " · 外部语义检索"}
    </span>
  );
}

export function UserMessage({ message, busy }: { message: DraftMessage; busy: boolean }) {
  const { options, open } = useWorkspace();
  return (
    <>
      <p className="user-message-text">{message.content}</p>
      {!busy && /^[0-9a-f-]{36}$/i.test(message.id) && (
        <div className="message-actions user-actions">
          <button
            type="button"
            className="icon-button"
            aria-label="从提问保存偏好"
            title="从提问保存偏好"
            onClick={() => open({ type: "preference", messageId: message.id, preview: message.content })}
          >
            <UserRoundPlus size={15} />
          </button>
          <button
            type="button"
            className="icon-button"
            aria-label="保存提问为记忆片段"
            title="保存提问为记忆片段"
            onClick={() =>
              open({
                type: "bookmark",
                messageId: message.id,
                preview: message.content,
                ids: options.scope.space_ids,
              })
            }
          >
            <BookmarkPlus size={15} />
          </button>
        </div>
      )}
    </>
  );
}

export function AnswerBody({
  message,
  conversation,
  busy,
}: {
  message: DraftMessage;
  conversation: string | null;
  busy: boolean;
}) {
  const { open, resume, spaces, focusHistory, navigate, server } = useWorkspace();
  const action = useAction();
  const meta = message.metadata ?? message.metadata_ ?? {};
  const trace = meta.workspace as WorkspaceTrace | undefined;
  const answers = (meta.answers ?? []) as Answer[];
  const web = useMemo(() => webEvidence(meta.web_sources, meta.tool_calls), [meta.web_sources, meta.tool_calls]);
  const excerpts = useMemo(() => web.length ? [] : fetchedSources(meta.tool_calls), [meta.tool_calls, web]);
  const evidence = useRef<HTMLDivElement>(null);
  function saveWeb({ url, content }: WebExcerpt) {
    open({
      type: "add", mode: "web", url, content,
      ids: trace?.options.scope.space_ids.filter(id => spaces.some(s => s.id === id)) ?? [],
    });
  }
  const citations = (meta.citations ?? []) as Citation[];
  // A conversation fork keeps the original citations but omits the workspace snapshot.
  const graph = !trace || (trace.graph_status === "used" && trace.answer_origin !== "runtime")
    ? graphEvidence(citations) : null;
  const list = useRef<HTMLDivElement>(null);
  const sources = useMemo(() => {
    if (!citations.length && !web.length) return;
    return {
      web: {
        titles: new Map(web.map(item => [item.id, item.title])),
        show(id: string) {
          const item = evidence.current?.querySelector<HTMLDetailsElement>(`details[data-source="${id}"]`);
          if (!item) return;
          const parent = item.closest<HTMLDetailsElement>(".web-more");
          if (parent) parent.open = true;
          item.open = true;
          item.querySelector("summary")?.focus({ preventScroll: true });
          item.scrollIntoView({ block: "nearest" });
        },
      },
      titles: new Map(citations.map((c, i) => [c.source_number ?? i + 1, c.title])),
      show(number: number) {
        const item = list.current?.querySelector<HTMLDetailsElement>(`details[data-number="${number}"]`);
        if (!item) return;
        item.open = true;
        item.querySelector("summary")?.focus({ preventScroll: true });
        item.scrollIntoView({ block: "nearest" });
      },
    };
  }, [citations, web]);
  const persistent = !busy && !message.id.startsWith("assistant-");
  const branch = (answer_index?: number) =>
    action.run(async () => {
      const item = await workspaceApi<Conversation>(`history/${conversation}/continue`, "POST", {
        message_id: message.id,
        answer_index,
      });
      resume(item);
    });
  return (
    <>
      {!!meta.preview && (!!meta.interrupted || !busy) && (
        <p className="preview-notice">
          回答未完成，以下为临时预览。可先复制需要的内容，保存情况请以对话历史为准。
          {answers.length < 2 && !!message.content && (
            <CopyButton text={message.content} label="复制未完成的回答" />
          )}
        </p>
      )}
      {answers.length > 1 ? (
        <div className="comparison" style={{ "--answers": answers.length } as React.CSSProperties}>
          {answers.map((answer, index) => (
            <section key={answer.id}>
              <header>
                <Box size={16} />
                <strong>{answer.name}</strong>
                {answer.primary && <span>续聊中</span>}
              </header>
              {answer.pending ? (
                <>
                  {answer.content && <MessageContent text={answer.content} />}
                  <p className="busy-line">
                    {meta.interrupted || !busy ? (
                      "未收到完整回答"
                    ) : (
                      <>
                        <LoaderCircle className="spin" size={15} />
                        正在回答…
                      </>
                    )}
                  </p>
                  {(!!meta.interrupted || !busy) && !!answer.content && (
                    <CopyButton text={answer.content} label="复制未完成的回答" />
                  )}
                </>
              ) : answer.error ? (
                <p className="inline-error">{answer.error}</p>
              ) : (
                <>
                  <MessageContent text={answer.content} sources={sources} />
                  <div className="row-actions">
                    <CopyButton text={answer.content} label="复制这份回答" />
                    <button
                      type="button"
                      className="icon-button"
                      disabled={!persistent}
                      title="摘录这份回答"
                      aria-label={`摘录 ${answer.name} 的回答`}
                      onClick={() =>
                        open({
                          type: "bookmark",
                          messageId: message.id,
                          preview: answer.content,
                          answer: index,
                          ids: trace?.options.scope.space_ids ?? [],
                        })
                      }
                    >
                      <BookmarkPlus size={15} />
                    </button>
                    <button
                      type="button"
                      className="text-link"
                      disabled={action.busy || !persistent}
                      onClick={() => void branch(index)}
                    >
                      <GitFork size={14} />
                      从此回答续聊
                    </button>
                  </div>
                </>
              )}
            </section>
          ))}
        </div>
      ) : (
        <MessageContent text={message.content} sources={sources} />
      )}
      {trace && (
        <div className="trace-scope">
          <Layers3 size={14} />
          <span title={trace.items?.map((item) => `${item.title} v${item.version}`).join("、")}>
            {spaceLabel(trace.options.scope, trace.spaces)}
          </span>
          {trace.answer_origin !== "runtime" && trace.items &&
            new Set(citations.map((c) => c.metadata?.item_id)).size < trace.items.length && (
            <span>本轮引用未覆盖所有选定资料</span>
          )}
          {trace.answer_origin !== "runtime" && (
            <>
              {!!trace.global_count && <span>通用特征 {trace.global_count} 条</span>}
              {!!trace.summary_count && <span>会话摘要 {trace.summary_count} 条</span>}
              {trace.earlier_limited && <span>未能带入早期原文</span>}
              {trace.graph_status === "budget" && <span>上下文长度不足，本轮未带入整组关联原文</span>}
              {trace.graph_status === "fallback" && (
                <span>本轮使用常规检索。资料较多时，可先在「知识图谱」的「文章正文」里完成分析。</span>
              )}
              {trace.persona && <span>{trace.persona}</span>}
            </>
          )}
          {trace.options.tools_enabled === false && trace.options.scope.mode !== "none" && (
            <span>工具关闭</span>
          )}
          {trace.answer_origin === "runtime" ? (
            <span title="本条回答由程序直接返回。搜索和工具调用可在执行过程中核对。">
              {server ? "服务器直接返回" : "本机直接返回"}
            </span>
          ) : (
            <span>
              {trace.auto_choice && "自动选择 · "}
              {trace.models.map((m) => modelLabel(m, server)).join(" / ")}
              {trace.auto_choice && "（" + trace.auto_choice.reason + "）"}
            </span>
          )}
          {trace.episode_id && (
            <button
              type="button"
              className="text-link"
              onClick={() => open({ type: "detail", id: trace.episode_id! })}
            >
              已保存为片段
            </button>
          )}
          {trace.capture_skipped === "no_result" && <span>未取得结果，未自动保存为片段</span>}
          {trace.capture_failed && <span className="inline-error">片段未能自动保存</span>}
          {trace.memory_failed && <span className="inline-error">本轮未能保存长期记忆</span>}
          {trace.memory_saved && trace.memory_saved.length > 0 && (
            <button type="button" className="text-link" onClick={() =>
              navigate("memories", trace.memory_saved?.length === 1 ? trace.memory_saved[0].id : undefined)}
              title={trace.memory_saved.map(s=>s.label).join("、")}>
              <BrainCircuit size={15}/>
              {trace.memory_saved.every(s=>s.action === "updated") ? "已更新" : "已记住"}
              {trace.memory_saved.length === 1 ? trace.memory_saved[0].label : ` ${trace.memory_saved.length} 条记忆`}
            </button>
          )}
          {trace.memory_saved?.length === 0 && <span>没有新增记忆</span>}
        </div>
      )}
      {conversation && trace?.answer_origin !== "runtime" && !!trace?.earlier_ids?.length && (
        <button
          className="text-link earlier-source"
          type="button"
          disabled={busy}
          onClick={() => {
            focusHistory({
              id: conversation,
              query: "",
              first: trace.earlier_ids?.[0],
              last: trace.earlier_ids?.at(-1),
            });
            navigate("history");
          }}
        >
          <MessagesSquare size={15} />
          查看本轮带入的早期原文 · {trace.earlier_ids.length} 条
        </button>
      )}
      {citations.length > 0 && (
        <div className="citation-list" ref={list}>
          <small className="source-note">
            {trace?.options.model_ids?.includes("local")
              ? "摘录来源"
              : trace?.history_count != null
                ? "本轮提供给模型的资料 · 点击回答中的编号可核对原文"
                : "检索到的资料"}
            {!!graph?.size && (
              <span className="graph-note">
                {trace?.graph_followup ? "沿用上一问的对象，" : ""}根据关联依据 1 的线索补查了依据 2。
              </span>
            )}
          </small>
          {citations.map((c, i) => (
            <details key={`${c.document_id}:${c.chunk_index}:${c.source_number ?? i + 1}`} data-number={c.source_number ?? i + 1}>
              <summary>
                <FileText size={15} />
                <span>
                  [{c.source_number ?? i + 1}] {c.title}
                  {graph?.has(c) && <span className="graph-label">{graph.get(c)}</span>}
                </span>
                <small>
                  {c.metadata?.memory_id ? "长期记忆" : <>
                    {c.metadata?.version && `v${c.metadata.version} · `}第 {c.chunk_index + 1} 段
                  </>}
                </small>
                <ChevronDown size={15} />
              </summary>
              {c.retrieval_method === "local_multilingual" && (
                <span className="muted">本地多语匹配 · 请核对原句和版本。</span>
              )}
              {c.retrieval_method === "selected_excerpt" && (
                <span className="muted">未命中关键词或语义匹配，摘录所选资料的开头段落。</span>
              )}
              {c.metadata?.truncated && (
                <span className="muted">受本轮上下文长度限制，只提供了下列部分原文。</span>
              )}
              <pre tabIndex={0} aria-label="本轮资料原文" role="region">
                {c.content}
              </pre>
              {c.metadata?.memory_id && (
                <div className="row-actions">
                  {c.metadata.via_memory_id && <span className="muted">通过负责人记录关联到该项目</span>}
                  {c.metadata.recorded_at && <span className="muted">{new Date(c.metadata.recorded_at).toLocaleDateString("zh-CN")}</span>}
                  <button type="button" className="text-link" onClick={() => navigate("memories", c.metadata!.memory_id!)}>
                    <BrainCircuit size={15}/>查看记忆与变更
                  </button>
                  {c.metadata.source_message_id && c.metadata.conversation_id && (
                    <button type="button" disabled={busy} className="text-link" onClick={() => {
                      focusHistory({id:c.metadata!.conversation_id!,query:"",first:c.metadata!.source_message_id,last:c.metadata!.source_message_id});
                      navigate("history");
                    }}><BookOpen size={15}/>在对话中定位</button>
                  )}
                </div>
              )}
              {c.metadata?.attachment && conversation && (
                <button
                  type="button"
                  className="text-link"
                  onClick={() =>
                    open({
                      type: "attachment",
                      id: c.document_id,
                      conversationId: conversation,
                      start: c.metadata?.start_char,
                      end: c.metadata?.end_char,
                    })
                  }
                >
                  <BookOpen size={15} />
                  在附件中定位
                </button>
              )}
              {c.metadata?.item_id && (
                <button
                  type="button"
                  className="text-link"
                  onClick={() =>
                    open({
                      type: "detail",
                      id: c.metadata!.item_id!,
                      version: c.metadata?.version,
                      start: c.metadata?.start_char,
                      end: c.metadata?.end_char,
                    })
                  }
                >
                  <BookOpen size={15} />
                  在原文中定位
                </button>
              )}
            </details>
          ))}
        </div>
      )}
      <WebSources list={evidence} rows={web} onSave={persistent ? saveWeb : undefined}/>
      {persistent && !!excerpts.length && (
        <div className="row-actions fetched-sources">
          {excerpts.map(({ url, content, host }, i) => (
            <button
              key={i}
              className="text-link"
              type="button"
              title={url}
              onClick={() => saveWeb({url, host, content})}
            >
              <Globe2 size={15} /> 保存网页内容 · {host}
              {excerpts.length > 1 ? ` (${i + 1})` : ""}
            </button>
          ))}
        </div>
      )}
      {persistent && (
        <div className="message-actions">
          <CopyButton text={message.content} label="复制回答" />
          <button
            className="icon-button"
            type="button"
            aria-label="保存为记忆片段"
            title="保存为记忆片段"
            onClick={() =>
              open({
                type: "bookmark",
                messageId: message.id,
                preview: message.content,
                ids: trace?.options.scope.space_ids ?? [],
              })
            }
          >
            <BookmarkPlus size={16} />
          </button>
          {conversation && (
            <button
              className="icon-button"
              type="button"
              aria-label="从这里续聊"
              title="从这里续聊"
              disabled={action.busy}
              onClick={() => void branch()}
            >
              <MessagesSquare size={16} />
            </button>
          )}
        </div>
      )}
      {action.error && (
        <p role="alert" className="inline-error">
          {action.error}
        </p>
      )}
    </>
  );
}
