import { useState, type FormEvent } from "react";
import { KeyRound, Link2, LockKeyhole, LockKeyholeOpen, UserRound } from "lucide-react";
import { Mark } from "./Shared";
import { useAction, useWorkspace } from "./Workspace";
import type { LocalIdentity } from "./useLocalAccount";

export function LocalGate({ mode, unlock, reconnect }: {
  mode: "locked" | "expired";
  unlock: (password: string) => Promise<void>;
  reconnect: () => void;
}) {
  const { run, busy, error } = useAction();
  const locked = mode === "locked";
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!locked) return reconnect();
    const input = event.currentTarget.elements.namedItem("launch") as HTMLInputElement;
    const password = input.value;
    input.value = "";
    void run(() => unlock(password));
  }
  return (
    <main className="auth-screen">
      <form className="auth-panel" onSubmit={submit}>
        <div className="auth-brandmark"><Mark size={37}/>AgentDemo</div>
        <h1>{locked ? "工作区已锁定" : "本机会话已结束"}</h1>
        <p className="auth-lead">{locked ? "输入这台电脑的启动密码，继续使用工作区。" : "重新打开即可继续查看已保存的内容。"}</p>
        {locked && <>
          <label htmlFor="launch">启动密码</label>
          <input id="launch" name="launch" autoFocus autoComplete="off" type="password"
            maxLength={128} required readOnly={busy} />
        </>}
        {error && <div className="auth-error" role="alert">{error}</div>}
        <button className="primary-action" disabled={busy}>
          <LockKeyholeOpen size={17}/>{busy ? "正在解锁…" : locked ? "解锁工作区" : "重新打开"}
        </button>
      </form>
    </main>
  );
}

type Action = "link" | "unlink" | "password" | "remove";

const captions = {
  link: "确认关联",
  unlink: "确认返回本地工作区",
  password: "保存启动密码",
  remove: "确认关闭启动密码",
};

function EditIdentity({ account, action, close }: { account: LocalIdentity; action: Action; close: () => void }) {
  const { run, busy, error } = useAction();
  const association = action === "link" || action === "unlink";
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const value = (name: string) => String(fields.get(name) ?? "");
    void run(async () => {
      if (action === "link") {
        const username = value("username").trim();
        if (!/^[A-Za-z0-9_][A-Za-z0-9_.-]{2,39}$/.test(username)) throw new Error("请填写原账号的用户名。");
        await account.change({ action, username, password: value("password") });
      } else if (action === "unlink") {
        await account.change({ action });
      } else {
        const password = value("new_password");
        if (action === "password") {
          if (!password.trim()) throw new Error("启动密码不能全是空格。");
          if (password !== value("repeat")) throw new Error("两次输入的启动密码不一致。");
        }
        await account.change({
          action: "password",
          current_password: account.protected ? value("current_password") : undefined,
          new_password: action === "remove" ? null : password,
        });
      }
      close();
    });
  }
  return (
    <form aria-label={captions[action]} className="identity-form" onSubmit={submit}>
      {association && <p>{action === "link"
        ? "验证后，每次打开都会进入这个账号。"
        : "将停止自动进入已关联账号，恢复此前的本地资料。"}
        两端会一起切换，资料各自保留，不会合并。请先保存两端的草稿。
      </p>}
      {action === "link" && <>
        <label>原账号用户名
          <input name="username" required autoFocus autoComplete="username" minLength={3} maxLength={40} />
        </label>
        <label>原账号密码
          <input name="password" required type="password" autoComplete="current-password" minLength={4} maxLength={128} />
        </label>
      </>}
      {!association && <>
        <p>{action === "remove"
          ? "关闭后，当前 Windows 用户打开客户端或本机网页就能查看工作区。"
          : "请记住密码，应用无法找回。它只用于打开工作区，不会更改原账号密码或加密资料库。"}
          保存后其他窗口需要重新进入。
        </p>
        {account.protected && <label>当前启动密码
          <input name="current_password" type="password" autoFocus autoComplete="off" required maxLength={128} />
        </label>}
        {action === "password" && <>
          <label>新启动密码
            <input name="new_password" type="password" autoFocus={!account.protected}
              autoComplete="new-password" required placeholder="8 至 128 个字符" minLength={8} maxLength={128} />
          </label>
          <label>再次输入启动密码
            <input name="repeat" type="password" autoComplete="new-password" required minLength={8} maxLength={128} />
          </label>
        </>}
      </>}
      {error && <div className="inline-error" role="alert">{error}</div>}
      <div className="identity-actions">
        <button type="submit" className="primary-action" disabled={account.busy || busy}>
          {busy ? "正在保存…" : captions[action]}
        </button>
        <button type="button" className="secondary-action" onClick={close} disabled={busy}>取消</button>
      </div>
    </form>
  );
}

export function LocalIdentitySettings() {
  const { identity: account } = useWorkspace();
  const [action, edit] = useState<Action>();
  const { run, error } = useAction();
  if (!account) return null;
  const controls = (editAction: Action, label: string) => (
    <button className="secondary-action" onClick={() => edit(editAction)} disabled={account.busy}
      aria-expanded={action === editAction}>{label}</button>
  );
  const editor = action && <EditIdentity key={action} action={action} account={account} close={() => edit(undefined)}/>;
  return (
    <section className="local-identity" aria-label="账号与启动">
      <h3><UserRound size={18}/>账号与启动</h3>
      <div className="identity-row">
        <div>
          <strong><Link2 size={16}/>{account.linked ? "已关联 " + account.username : "本地工作区"}</strong>
          <p>{account.linked ? "打开时自动使用这个账号的资料。" : "无需注册。关联已有账号可查看以前的对话、资料和记忆。"}</p>
        </div>
        <div className="identity-actions">
          {controls("link", account.linked ? "切换关联账号" : "关联已有账号")}
          {account.linked && controls("unlink", "返回本地工作区")}
        </div>
      </div>
      {(action === "link" || action === "unlink") && editor}
      <div className="identity-row">
        <div>
          <strong><KeyRound size={16}/>启动密码{account.protected ? "已开启" : "未设置"}</strong>
          <p>{account.protected
            ? "关闭窗口会收起到托盘。离开时可立即锁定两个入口。"
            : "当前 Windows 用户可以直接打开。共享电脑时建议设置密码。"}</p>
        </div>
        <div className="identity-actions">
          {account.protected && <button className="secondary-action" onClick={() => void run(account.lock)} disabled={account.busy}>
            <LockKeyhole size={15}/>立即锁定
          </button>}
          {controls("password", account.protected ? "修改启动密码" : "设置启动密码")}
          {account.protected && controls("remove", "关闭启动密码")}
        </div>
      </div>
      {error && <div className="inline-error" role="alert">{error}</div>}
      {(action === "password" || action === "remove") && editor}
    </section>
  );
}
