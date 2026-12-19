import { Check, Copy, ExternalLink, Globe2, Monitor, Settings2 } from "lucide-react";
import { useState } from "react";
import { openModelSettings } from "../../api";
import { useWorkspace } from "./Workspace";

const chatHash = /^#chat\/([a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12})$/i;
export const onDevice = () => location.protocol === "http:" &&
  ["127.0.0.1", "localhost", "[::1]"].includes(location.hostname);
export const inClient = () => onDevice() && /\bAgentDemoDesktop\/[0-9]/.test(navigator.userAgent);

export function ServerInfo() {
  return (
    <p className="auth-lead server-info">
      <strong><Globe2 size={15} aria-hidden="true" /><bdi>{location.host}</bdi></strong>
      账号由部署者创建。对话和资料保存在当前服务器，共享模型由部署者配置。
    </p>
  );
}

export function consumeChatLink() {
  const id = chatHash.exec(location.hash)?.[1];
  if (id) history.replaceState(null, "", "#chat");
  return id?.toLowerCase();
}

export function WebEntry({ chat, compact = false }: { chat?: string | null; compact?: boolean }) {
  if (!inClient()) return null;
  const hash = chat && chatHash.test("#chat/" + chat) ? "#chat/" + chat : "";
  const label = hash ? "在浏览器打开当前对话" : "在浏览器打开工作区";
  return (
    <a href={location.origin + "/" + hash} target="_blank" rel="noopener noreferrer"
       title={label} aria-label={label} className={compact ? "icon-button web-entry" : "web-entry"}>
      {compact ? <Globe2 size={18} /> : <ExternalLink size={15} />}
      {compact ? <span>网页版</span> : "在浏览器打开"}
    </a>
  );
}

export function ModelSettingsLink() {
  const { identity, notify } = useWorkspace();
  const [opening, setOpening] = useState(false);
  async function showDialog() {
    setOpening(true);
    try {
      await openModelSettings();
      notify("请在 Windows 的模型设置窗口中继续");
    } catch {
      notify("请右键系统托盘中的 AgentDemo 图标，选择「模型设置」。");
    } finally {
      setOpening(false);
    }
  }
  if (!inClient()) {
    if (!onDevice() || !identity) return null;
    return (
      <button className="web-entry native-settings" type="button" onClick={showDialog} disabled={opening}>
        <Settings2 size={15} />{opening ? "正在打开…" : "打开模型设置"}
      </button>
    );
  }
  return (
    <a className="web-entry" href={location.origin + "/#setup-models"} target="_blank" rel="noopener noreferrer">
      <Settings2 size={15} />打开模型设置
    </a>
  );
}

export function LocalAccess() {
  const [copied, setCopied] = useState(false);
  const { notify, identity } = useWorkspace();
  if (!onDevice()) return null;
  const address = location.origin + "/";
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(address);
      setCopied(true);
      notify("已复制本机网页地址");
      window.setTimeout(() => setCopied(false), 2400);
    } catch {
      notify("复制未完成，请选中本机地址手动复制。");
    }
  };
  return (
    <section className="local-access">
      <h3><Monitor size={18} />本机访问</h3>
      <div className="local-address">
        <code>{address}</code>
        <button type="button" onClick={copy}>
          {copied ? <Check size={15} /> : <Copy size={15} />}
          {copied ? "已复制" : "复制地址"}
        </button>
        <WebEntry />
      </div>
      <p>{identity
        ? "客户端和本机浏览器共用当前工作区。"
        : "客户端和浏览器需要分别登录。"}同一账号共享对话、资料和记忆，未发送的草稿留在当前窗口。</p>
      <p>双击「AgentDemo」或「AgentDemo 网页版」启动。关闭客户端窗口后，网页仍可访问。要停止服务，请在系统托盘右键退出。</p>
    </section>
  );
}
