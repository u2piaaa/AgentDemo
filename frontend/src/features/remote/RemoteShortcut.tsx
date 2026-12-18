import { LoaderCircle, Radio } from "lucide-react";
import { onDevice } from "../workspace/LocalAccess";
import { useWorkspace } from "../workspace/Workspace";
import "./remoteShortcut.css";

export function RemoteShortcut() {
  const {identity, navigate} = useWorkspace();
  const remote = identity?.remote;
  if (!remote || remote.activity === "off" || !onDevice()) return null;
  const active = remote.activity === "active";
  const label = active ? "远程访问中" : "远程连接中";
  return <button type="button" className="remote-shortcut" data-active={active}
    aria-label={label} title={label + "，前往设置查看或关闭"}
    onClick={() => {
      remote.setFocus(true);
      navigate("settings");
    }}>
    {active ? <Radio size={17} aria-hidden="true" /> :
      <LoaderCircle size={17} className="spin" aria-hidden="true" />}
    <span>远程<span>{active ? "访问中" : "连接中"}</span></span>
  </button>;
}
