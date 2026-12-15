import { useState } from "react";
import {
  ArrowUpRight,
  BadgeCheck,
  BriefcaseBusiness,
  Check,
  FileSearch,
  GraduationCap,
  Pencil,
  Plus,
  SlidersHorizontal,
  SquarePen,
  Trash2,
  UserRound,
  Wand2,
  X,
} from "lucide-react";
import { workspaceApi } from "../../api";
import { AppearancePicker, Emblem, Modal, Status } from "./Shared";
import { PageHeading } from "./Library";
import { useAction, useWorkspace } from "./Workspace";
import { splitTags, type Preset, type Sheet, type Space } from "./types";

const templates = [
  { title: "自定义", description: "", icon: "folder", color: "iris" },
  {
    title: "项目",
    description: "项目纪要、决策记录、验收标准和待办事项。",
    icon: "briefcase",
    color: "blue",
  },
  { title: "学习", description: "收藏文献、学习笔记和练习中的疑问。", icon: "book", color: "teal" },
  { title: "写作", description: "整理灵感、素材、草稿和校对意见。", icon: "pen", color: "amber" },
];
export function SpaceEditor({ space }: { space?: Space }) {
  const { notify, open, navigate, refresh, page, spaceId } = useWorkspace();
  const [name, setName] = useState(space?.name ?? "");
  const [description, setDescription] = useState(space?.description ?? "");
  const [keywords, setKeywords] = useState(space?.keywords.join("，") ?? "");
  const [appearance, change] = useState({ icon: space?.icon ?? "folder", color: space?.color ?? "iris" });
  const [remove, setRemove] = useState(false);
  const action = useAction();
  function save() {
    void action.run(async () => {
      if (remove && space) {
        await workspaceApi("spaces/" + space.id, "DELETE");
        if (spaceId === space.id) navigate("spaces");
        notify("空间已删除，原始资料仍在资料库中");
      } else {
        const result = await workspaceApi<Space>(
          space ? "spaces/" + space.id : "spaces",
          space ? "PUT" : "POST",
          { ...appearance, name, description, keywords: splitTags(keywords) },
        );
        notify(space ? "空间设置已保存" : "空间已创建");
        if (!space || page === "spaces") navigate("spaces", result.id);
      }
      refresh();
      open(null);
    });
  }
  return (
    <Modal
      title={remove ? "删除空间" : space ? "编辑空间" : "新建空间"}
      busy={action.busy}
      close={() => open(null)}
    >
      <form
        className="work-form"
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
      >
        {remove ? (
          <p>
            删除「{name}
            」及其归属关系？原文和对话都会保留。已绑定这个空间的旧对话仍能回看，但无法再按原范围继续。
          </p>
        ) : (
          <>
            {!space && (
              <div className="chip-group">
                {templates.map((t) => (
                  <button
                    className="filter-chip"
                    type="button"
                    key={t.title}
                    aria-pressed={appearance.icon === t.icon}
                    onClick={() => {
                      change({ color: t.color, icon: t.icon });
                      setDescription(t.description);
                    }}
                  >
                    {t.title}
                  </button>
                ))}
              </div>
            )}
            <div className="name-with-icon">
              <Emblem item={appearance} size={23} />
              <label>
                空间名称
                <input
                  required
                  maxLength={60}
                  value={name}
                  placeholder="例如，春季展览"
                  onChange={(e) => setName(e.target.value)}
                />
              </label>
            </div>
            <AppearancePicker value={appearance} change={change} />
            <label>
              描述
              <textarea
                value={description}
                rows={3}
                maxLength={800}
                placeholder="这个空间收录哪些内容？"
                onChange={(e) => setDescription(e.target.value)}
              />
            </label>
            <label>
              自动匹配关键词
              <input
                value={keywords}
                placeholder="可选，用逗号分隔"
                onChange={(e) => setKeywords(e.target.value)}
              />
            </label>
            <p className="muted">
              标题、标签或正文含任一关键词的资料会自动加入，包括已有资料。手动排除的内容不会加回。留空只使用手动分配。
            </p>
          </>
        )}
        <Status error={action.error} />
        <div className="dialog-actions split">
          {space && !remove && (
            <button
              type="button"
              className="icon-button destructive"
              aria-label="删除空间"
              title="删除空间"
              onClick={() => setRemove(true)}
            >
              <Trash2 size={17} />
            </button>
          )}
          <button
            className="secondary-action"
            type="button"
            disabled={action.busy}
            onClick={() => (remove ? setRemove(false) : open(null))}
          >
            取消
          </button>
          <button
            className={remove ? "danger-action" : "primary-action"}
            disabled={action.busy || !name.trim()}
          >
            {remove ? "确认删除" : space ? "保存更改" : "创建空间"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
const apps = [
  {
    name: "会议纪要",
    icon: "briefcase",
    color: "blue",
    instructions:
      "请根据会议记录，按已定决策、待确认问题、下一步行动整理。行动列出负责人和截止时间，缺少的字段写待确认，并标出资料来源。",
  },
  {
    name: "资料对读",
    icon: "book",
    color: "iris",
    instructions:
      "请对照选中范围的资料，列出一致结论、矛盾之处和缺失证据。为每个结论标注来源编号和版本，区分原文和推断。",
  },
  {
    name: "学习卡片",
    icon: "light",
    color: "amber",
    instructions:
      "从资料里挑选最值得掌握的概念，整理为一组问答卡片。每张卡片包含问题、简明答案、一个例子和出处。最后留两道自测题。",
  },
  {
    name: "项目交接",
    icon: "code",
    color: "teal",
    instructions:
      "请把当前项目写成简短的交接笔记，包括目标、最近决定、未解决的问题和建议的下一步。引用决策依据，不要补写缺失的日期或负责人。",
  },
];
const roleExamples = [
  {
    name: "审阅者",
    icon: "pen",
    color: "teal",
    instructions: "先指出影响结论的错误，再给出修改建议。清楚区分原文、推断和未核实信息。",
    Icon: FileSearch,
  },
  {
    name: "学习伙伴",
    icon: "book",
    color: "blue",
    instructions: "先用一个生活中的例子解释直觉，再引入术语。最后用一道小题帮助我检查理解。",
    Icon: GraduationCap,
  },
  {
    name: "项目助理",
    icon: "briefcase",
    color: "iris",
    instructions: "使用简洁中文。优先列出需要我拍板的决定、相关依据和后续行动，说明哪些信息仍然缺失。",
    Icon: BriefcaseBusiness,
  },
];

export function PresetEditor({ sheet }: { sheet: Extract<Sheet, { type: "preset" }> }) {
  const { open, refresh, notify } = useWorkspace();
  const { kind, preset } = sheet;
  const profile = kind === "persona";
  const [name, setName] = useState(preset?.name ?? "");
  const [instructions, setInstructions] = useState(preset?.instructions ?? "");
  const [traits, setTraits] = useState(preset?.traits ?? []);
  const [appearance, change] = useState({
    icon: preset?.icon ?? (profile ? "user" : "light"),
    color: preset?.color ?? "iris",
  });
  const [remove, setRemove] = useState(false);
  const action = useAction();
  const noun = profile ? "画像" : "应用";
  function save() {
    void action.run(async () => {
      if (remove && preset) await workspaceApi("presets/" + preset.id, "DELETE");
      else
        await workspaceApi(preset ? "presets/" + preset.id : "presets", preset ? "PUT" : "POST", {
          kind,
          name,
          instructions,
          traits: traits.filter((t) => t.label.trim()),
          ...appearance,
        });
      notify(noun + (remove ? "已删除" : "已保存"));
      open(null);
      refresh();
    });
  }
  return (
    <Modal
      title={(remove ? "删除" : preset ? "编辑" : "新建") + noun}
      close={() => open(null)}
      busy={action.busy}
    >
      <form
        className="work-form"
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
      >
        {remove ? (
          <p>确定删除「{name}」？已保存的对话不会被删除。</p>
        ) : (
          <>
            {profile && !preset && (
              <div className="chip-group">
                {roleExamples.map((r) => (
                  <button
                    type="button"
                    key={r.name}
                    className="filter-chip"
                    onClick={() => {
                      setName(r.name);
                      setInstructions(r.instructions);
                      change({ color: r.color, icon: r.icon });
                    }}
                  >
                    <r.Icon size={15} />
                    {r.name}
                  </button>
                ))}
              </div>
            )}
            <div className="name-with-icon">
              <Emblem item={appearance} size={22} />
              <label>
                {noun}名称
                <input
                  maxLength={60}
                  required
                  value={name}
                  placeholder={profile ? "我的写作偏好" : "每周回顾"}
                  onChange={(e) => setName(e.target.value)}
                />
              </label>
            </div>
            <AppearancePicker value={appearance} change={change} />
            <label>
              {profile ? "沟通偏好" : "提示词"}
              <textarea
                required
                maxLength={4000}
                value={instructions}
                rows={5}
                placeholder={profile ? "希望助手怎样组织回答？" : "说明希望完成的任务和交付格式"}
                onChange={(e) => setInstructions(e.target.value)}
              />
            </label>
            {profile && (
              <div className="trait-editor">
                {traits.map((t, i) => (
                  <div key={i}>
                    <input
                      type="checkbox"
                      aria-label={`启用特征 ${i + 1}`}
                      checked={t.enabled}
                      onChange={() =>
                        setTraits(traits.map((v, j) => (j === i ? { ...v, enabled: !v.enabled } : v)))
                      }
                    />
                    <input
                      value={t.label}
                      maxLength={240}
                      aria-label={`特征 ${i + 1}`}
                      placeholder="例如，先给结论再给依据"
                      onChange={(e) =>
                        setTraits(traits.map((v, j) => (j === i ? { ...v, label: e.target.value } : v)))
                      }
                    />
                    <button
                      className="icon-button"
                      type="button"
                      aria-label="移除特征"
                      onClick={() => setTraits(traits.filter((_, j) => i !== j))}
                    >
                      <X size={16} />
                    </button>
                  </div>
                ))}
                <button
                  type="button"
                  className="text-link"
                  disabled={traits.length >= 16}
                  onClick={() => setTraits([...traits, { label: "", enabled: true }])}
                >
                  <Plus size={15} />
                  添加特征
                </button>
              </div>
            )}
            <p className="muted">
              {profile
                ? "选用画像时，仅把沟通偏好和已勾选特征交给对话模型。无记忆模式不读取画像。"
                : "使用时会先填入对话框，可以修改后再发送。应用调用工具仍需遵循原有审批规则。"}
            </p>
          </>
        )}
        <Status error={action.error} />
        <div className="dialog-actions split">
          {preset && !remove && (
            <button
              className="icon-button destructive"
              type="button"
              aria-label="删除"
              onClick={() => setRemove(true)}
            >
              <Trash2 size={17} />
            </button>
          )}
          <button
            className="secondary-action"
            disabled={action.busy}
            type="button"
            onClick={() => (remove ? setRemove(false) : open(null))}
          >
            取消
          </button>
          <button className={remove ? "danger-action" : "primary-action"} disabled={action.busy}>
            {remove ? "确认删除" : "保存" + noun}
          </button>
        </div>
      </form>
    </Modal>
  );
}

export function Catalog({ kind }: { kind: Preset["kind"] }) {
  const { presets, open, usePreset, options } = useWorkspace();
  const persona = kind === "persona";
  const items = presets.filter((p) => p.kind === kind);
  const noun = persona ? "画像" : "应用";
  const create = () => open({ type: "preset", kind });
  return (
    <>
      <PageHeading
        title={persona ? "个人画像" : "常用应用"}
        subtitle={
          persona
            ? "为不同场景保存表达偏好，在对话中随时切换。"
            : "把重复的工作写成可复用的提示词。使用前可以修改内容和资料范围。"
        }
      >
        <button className="primary-action" onClick={create}>
          <Plus size={17} />
          新建{noun}
        </button>
      </PageHeading>
      <div className="catalog-grid">
        {items.map((p) => (
          <article key={p.id} className="catalog-card">
            <button className="catalog-main" onClick={() => open({ type: "preset", preset: p, kind })}>
              <Emblem item={p} size={22} />
              <strong>{p.name}</strong>
              <span>{p.instructions}</span>
              {persona && <small>已启用 {p.traits.filter((t) => t.enabled).length} 条特征</small>}
            </button>
            <button
              className="icon-button edit-option"
              aria-label={"编辑 " + p.name}
              onClick={() => open({ type: "preset", preset: p, kind })}
            >
              <Pencil size={16} />
            </button>
            <button className="text-link use-option" onClick={() => usePreset(p)}>
              {options.persona_id === p.id ? (
                <>
                  <Check size={15} />
                  已选用
                </>
              ) : (
                <>
                  在对话中使用
                  <ArrowUpRight size={14} />
                </>
              )}
            </button>
          </article>
        ))}
        <button className="catalog-create" onClick={create}>
          {persona ? <UserRound size={26} /> : <SquarePen size={26} />}
          <strong>创建{noun}</strong>
          <span>{persona ? "从模板开始或自定义沟通方式" : "写下自己的常用任务"}</span>
        </button>
      </div>
      {!persona && (
        <>
          <div className="section-heading">
            <h3>内置应用</h3>
          </div>
          <div className="catalog-grid">
            {apps.map((app) => (
              <article key={app.name} className="catalog-card">
                <button className="catalog-main" onClick={() => usePreset({ ...app, kind })}>
                  <Emblem item={app} size={22} />
                  <strong>{app.name}</strong>
                  <span>{app.instructions}</span>
                  <small>
                    <Wand2 size={14} />
                    填入对话
                  </small>
                </button>
              </article>
            ))}
          </div>
        </>
      )}
      {persona && items.length > 0 && (
        <div className="trait-list">
          <h3>全部特征</h3>
          {items.every((i) => !i.traits.length) && <p className="muted">编辑画像可添加和停用特征。</p>}
          {items.flatMap((p) =>
            p.traits.map((t, i) => (
              <button key={p.id + i} onClick={() => open({ type: "preset", preset: p, kind })}>
                <span>
                  {t.enabled ? <BadgeCheck size={16} /> : <SlidersHorizontal size={16} />}
                  {t.label}
                </span>
                <small>
                  {p.name} · {t.enabled ? "已启用" : "已停用"}
                </small>
              </button>
            )),
          )}
        </div>
      )}
    </>
  );
}
