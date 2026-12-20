import { useState } from "react";
import { ArrowUp, BadgeCheck, BookOpen, Plus, RotateCcw, Settings2, X } from "lucide-react";
import { workspaceApi } from "../../api";
import { Modal, Status } from "./Shared";
import { useAction, useResource, useWorkspace } from "./Workspace";
import { allowsGraphRecall, toolsEnabled, spaceLabel, modelLabel, type Options, type Preset, type Trait, type Sheet } from "./types";

function Evidence({ id }: { id: string }) {
  const [shown, show] = useState(false);
  const { data, error, loading } = useResource<{ preview: string; title: string }>(
    shown ? "preferences/sources/" + id : null,
  );
  return (
    <>
      <button type="button" className="text-link" onClick={() => show(!shown)} aria-expanded={shown}>
        <BookOpen size={14} />
        {shown ? "收起来源" : "查看来源"}
      </button>
      {shown && (
        <>
          <Status loading={loading} error={error} />
          {data && (
            <p className="quote-preview">
              <strong>{data.title}</strong>
              <br />
              {data.preview}
            </p>
          )}
        </>
      )}
    </>
  );
}

export function TraitFields({ traits, change }: { traits: Trait[]; change: (value: Trait[]) => void }) {
  return (
    <div className="trait-editor">
      {traits.map((t, i) => {
        const update = (patch: Partial<Trait>) =>
          change(traits.map((v, j) => (i === j ? { ...v, ...patch } : v)));
        return (
          <section key={i} className="trait-field">
            <div>
              <input
                type="checkbox"
                aria-label={`启用特征 ${i + 1}`}
                checked={t.enabled}
                onChange={() => update({ enabled: !t.enabled })}
              />
              <input
                value={t.label}
                maxLength={240}
                aria-label={`特征 ${i + 1}`}
                placeholder="例如，先给结论再给依据"
                onChange={(e) => update({ label: e.target.value })}
              />
              {traits.length > 1 && (
                <button
                  className="icon-button"
                  type="button"
                  disabled={!i}
                  aria-label={`上移特征 ${i + 1}`}
                  onClick={() => {
                    const result = [...traits];
                    result.splice(i, 1);
                    result.splice(i - 1, 0, t);
                    change(result);
                  }}
                >
                  <ArrowUp size={15} />
                </button>
              )}
              <button
                className="icon-button"
                type="button"
                aria-label={`移除特征 ${i + 1}`}
                onClick={() => change(traits.filter((_, j) => i !== j))}
              >
                <X size={16} />
              </button>
            </div>
            {t.source_message_id && <Evidence key={t.source_message_id} id={t.source_message_id} />}
          </section>
        );
      })}
      <button
        type="button"
        className="text-link"
        disabled={traits.length >= 16}
        onClick={() => change([...traits, { label: "", enabled: true }])}
      >
        <Plus size={15} /> 添加特征
      </button>
    </div>
  );
}

export function GlobalSummary() {
  const { open, preferences } = useWorkspace();
  const active = preferences.traits.filter((t) => t.enabled);
  return (
    <div className="general-traits">
      <div className="section-heading">
        <h3>
          <BadgeCheck size={18} />
          通用特征
        </h3>
        <button className="text-link" onClick={() => open({ type: "traits" })}>
          <Settings2 size={15} />
          管理通用特征
        </button>
      </div>
      {!active.length ? (
        <p className="muted">可从自己的提问保存偏好，也可以手动填写。对话中勾选「使用通用特征」后生效。</p>
      ) : (
        <div className="chip-group">
          {active.map((t) => (
            <span className="mini-label" key={t.label}>
              {t.label}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

export function GlobalTraits() {
  const { open, refresh, notify, preferences, server } = useWorkspace();
  const [traits, change] = useState(preferences.traits);
  const [revision] = useState(preferences.revision);
  const action = useAction();
  return (
    <Modal title="管理通用特征" close={() => open(null)} busy={action.busy}>
      <form
        className="work-form"
        onSubmit={(e) => {
          e.preventDefault();
          void action.run(async () => {
            await workspaceApi("preferences", "PUT", {
              revision,
              traits: traits.filter((t) => t.label.trim()),
            });
            notify("通用特征已更新");
            refresh();
            open(null);
          });
        }}
      >
        <p className="muted">
          在「画像与记忆」中勾选使用后，已启用的特征会随问题发送。与场景画像冲突时优先采用场景画像。无记忆和{server ? "原文摘录" : "本地摘录"}不会读取偏好。
        </p>
        <TraitFields traits={traits} change={change} />
        <Status error={action.error} />
        <div className="dialog-actions">
          <button
            type="button"
            className="secondary-action"
            disabled={action.busy}
            onClick={() => open(null)}
          >
            取消
          </button>
          <button className="primary-action" disabled={action.busy}>
            保存通用特征
          </button>
        </div>
      </form>
    </Modal>
  );
}

/** Suggest one literal sentence only after the user has asked to save a preference. */
export function preferenceSentence(text: string) {
  return (
    text
      .split(/[。！？；\n]/)
      .map((s) => s.trim())
      .find(
        (s) =>
          /^(?:我(?:更)?(?:希望|喜欢|偏好|习惯)|请(?:以后|用|使用|先)|以后|今后|回答时|I prefer |Please (?:use|always) )/i.test(
            s,
          ) &&
          s.length <= 240 &&
          !/(?:密钥|密码|令牌|验证码|password|token|api[_ -]?key|https?:\/\/)/i.test(s),
      ) ?? ""
  );
}

export function SavePreference({ sheet }: { sheet: Extract<Sheet, { type: "preference" }> }) {
  const { open, notify, refresh, preferences, options, presets } = useWorkspace();
  const profiles = presets.filter((p) => p.kind === "persona");
  const [target, setTarget] = useState(profiles.find((p) => p.id === options.persona_id)?.id ?? "");
  const [label, setLabel] = useState(() => preferenceSentence(sheet.preview));
  const profile = profiles.find((p) => p.id === target);
  const action = useAction();
  const full = (profile ?? preferences).traits.length >= 16;
  return (
    <Modal title="从提问保存偏好" busy={action.busy} close={() => open(null)}>
      <form
        className="work-form"
        onSubmit={(e) => {
          e.preventDefault();
          void action.run(async () => {
            if (target && !profile) throw new Error("画像已不可用");
            const trait: Trait = { label, enabled: true, source_message_id: sheet.messageId };
            if (profile) {
              const { name, color, icon, instructions, kind, traits, updated_at } = profile;
              await workspaceApi<Preset>("presets/" + target, "PUT", {
                name,
                color,
                icon,
                instructions,
                kind,
                traits: [...traits, trait],
                expected_updated_at: updated_at,
              });
            } else {
              await workspaceApi("preferences", "PUT", {
                revision: preferences.revision,
                traits: [...preferences.traits, trait],
              });
            }
            refresh();
            open(null);
            notify(
              profile ? "偏好已加入「" + profile.name + "」" : "已保存。可在「画像与记忆」中使用通用特征。",
            );
          });
        }}
      >
        <p className="quote-preview">{sheet.preview.slice(0, 600)}</p>
        <label>
          保存到
          <select value={target} onChange={(e) => setTarget(e.target.value)}>
            <option value="">通用特征</option>
            {profiles.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          偏好内容
          <textarea
            value={label}
            required
            maxLength={240}
            rows={3}
            onChange={(e) => setLabel(e.target.value)}
            placeholder="请写下需要保留的表达习惯"
          />
        </label>
        <p className="muted">
          只保存你确认的这条特征和来源链接。启用时向模型发送特征文字。删除原对话会使链接失效，已确认的特征可在个人画像中独立删除。
        </p>
        <Status error={full ? "已达到 16 条特征，请先在个人画像中整理。" : action.error} />
        <div className="dialog-actions">
          <button
            type="button"
            className="secondary-action"
            onClick={() => open(null)}
            disabled={action.busy}
          >
            取消
          </button>
          <button className="primary-action" disabled={action.busy || !label.trim() || full}>
            确认保存
          </button>
        </div>
      </form>
    </Modal>
  );
}

export function NewChatDefaults() {
  const { options, preferences, notify, refresh, spaces, presets, catalog, unavailable, server } = useWorkspace();
  const action = useAction();
  const defaults = preferences.defaults;
  function describe(opts: Options) {
    const models = opts.model_ids.map((id) => modelLabel(catalog?.models.find((m) => m.id === id), server, "模型不可用"));
    const profile = opts.persona_id && (presets.find((p) => p.id === opts.persona_id)?.name ?? "画像不可用");
    const effort = opts.effort && { low: "低强度", medium: "中强度", high: "高强度" }[opts.effort];
    return [
      spaceLabel(opts.scope, spaces),
      ...(opts.auto_route ? ["自动选择", "常用 " + models[0], "深度分析 " + models[1]] : models),
      effort,
      profile,
      opts.include_global && "通用特征",
      !toolsEnabled(opts) && "工具关闭",
      opts.summaries_enabled === false && "会话摘要关闭",
      allowsGraphRecall(opts.scope) && opts.graph_recall === false && "关联检索关闭",
      opts.recall_earlier && opts.scope.mode === "conversation" && "回查早期原文",
    ]
      .filter(Boolean)
      .join(" · ");
  }
  function save(value: Options | null) {
    void action.run(async () => {
      await workspaceApi("preferences", "PUT", {
        revision: preferences.revision,
        defaults: value ? { ...value, semantic: false, remember: false } : null,
      });
      notify(value ? "下次新建对话时生效" : "已恢复跟随当前对话");
      refresh();
    });
  }
  return (
    <section>
      <h3>
        <Settings2 size={18} />
        新对话默认设置
      </h3>
      <p>
        {defaults ? describe(defaults) : "跟随当前对话的范围、模型和画像。选定的单份或多份资料不会沿用。"}
      </p>
      <p>当前选择为 {describe(options)}。默认设置不含特定资料、自动保存问答或外部语义检索。</p>
      <div className="row-actions">
        <button
          className="text-link"
          disabled={!catalog || action.busy || unavailable || options.scope.mode === "items"}
          onClick={() => save(options)}
        >
          将当前选择设为默认
        </button>
        {defaults && (
          <button className="text-link" disabled={action.busy} onClick={() => save(null)}>
            <RotateCcw size={15} />
            恢复跟随
          </button>
        )}
      </div>
      <Status error={action.error} />
    </section>
  );
}
