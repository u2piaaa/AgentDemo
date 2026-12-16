import { Activity, AlertCircle, Check, CheckCircle2, Loader2, PauseCircle, ShieldCheck, X, XCircle } from "lucide-react";
import { displayLabel } from "./display";
import { ActionDestination, actionTitle, ApprovalArguments, ApprovalTime } from "./ActionDetails";
import {
  compactSummary, compactToolSummary, formatDuration, isPending,
  type ConfirmationDecision, type ExecutionTrace, type ToolTrace,
} from "./runtimeTrace";
import type { AgentRun } from "../../types";
import "./execution.css";

const stopReasons: Record<string, string> = {
  step_limit: "已达到步数上限，使用已有结果回答。",
  planner_timeout: "选择工具超时，使用已有内容回答。",
  planner_unavailable: "模型暂时无法选择工具，本轮转为普通回答。",
  invalid_call: "工具或参数未通过校验，已停止调用。",
  catalog_changed: "工具目录发生变化，本轮不执行新建议。",
  duplicate: "已跳过相同操作，使用上次结果。",
  context_limit: "问题接近长度上限，已为回答保留空间。",
  snippets_only: "已跳过后续网页读取，使用已有来源回答。",
  no_tools: "当前没有可选工具，使用已有内容回答。",
  tool_failed: "上一步没有取得完整结果，停止追加操作。",
  needs_arguments: "工具还需要参数，请补充信息后重试。",
};

export function providerLabel(provider: string | undefined, name?: string): string {
  if (name === "web_search") return "网络搜索";
  return provider === "mcp_server" || name?.startsWith("mcp_ref.") ? "MCP" : "本机";
}

type TraceActions = {
  busy: boolean;
  onConfirm: (tool: ToolTrace, finishSearch?: boolean) => void;
  onCancel: (tool: ToolTrace) => void;
};

function RunProgress({ run, label }: { run: AgentRun; label: string }) {
  const finished = run.stage === "finished";
  return (
    <div className="run-progress">
      <span>{finished ? `已执行 ${run.completed} 步` : `第 ${run.step} / ${run.limit} 步`}</span>
      <span className="run-bars" aria-hidden="true">
        {Array.from({ length: run.limit }, (_, i) => (
          <i key={i} className={i < run.completed ? "past" : !finished && i + 1 === run.step ? "next" : ""}/>
        ))}
      </span>
      <span>{label}</span>
    </div>
  );
}

function ToolStep({ tool, decision, actions, active }: {
  tool: ToolTrace; decision?: ConfirmationDecision; actions: TraceActions; active: boolean;
}) {
  const decided = decision === "confirmed" || decision === "cancelled" || decision === "skipped";
  const pending = !decided && isPending(tool);
  const ready = pending && !!tool.approval_id;
  const pendingLabel = ready ? "待确认" : active ? "正在保存审批请求" : "缺少审批编号";
  const status = decided ? decision === "confirmed" ? "approved" : decision : tool.status;
  const Icon = pending ? ShieldCheck : status === "running" ? Loader2 :
    status === "success" || status === "approved" ? CheckCircle2 : ["cancelled", "skipped"].includes(status) ? PauseCircle : XCircle;
  const source = tool.source === "model" ? "模型建议" : tool.source === "page" ? "核对搜索结果" :
    tool.source === "direct" ? "指定操作" : "";
  const showReason = tool.reason && !["model", "approved"].includes(tool.source ?? "");
  return (
    <div className={`execution-step tool-step ${status}`}
      data-approval={ready ? tool.approval_id : undefined}
      role={ready ? "group" : undefined} aria-label={ready ? "待核对的操作" : undefined}
      tabIndex={ready ? -1 : undefined}>
      <Icon className={status === "running" ? "spin" : ""} size={16} aria-hidden="true" />
      <div>
        <div className="step-heading">
          <strong>{tool.step ? `${tool.step}. ` : ""}{actionTitle(tool)}</strong>
          <span>{pending ? pendingLabel : displayLabel(status)}
            {["success", "timeout", "failed"].includes(status) && tool.duration_ms != null &&
              " · " + formatDuration(tool.duration_ms)}</span>
        </div>
        <div className="provider-row">
          <span className="provider-pill">{providerLabel(tool.provider, tool.tool_name)}</span>
          <ActionDestination tool={tool} />
          {source && <span>{source}</span>}
        </div>
        {tool.page_title && <p><strong>{tool.page_title}</strong></p>}
        {showReason && <p>{displayLabel(tool.reason!)}</p>}
        {pending ? <ApprovalArguments args={tool.arguments}/> :
          <pre aria-label="工具参数" dir="ltr">{compactSummary(tool.arguments, 500)}</pre>}
        {tool.output_summary && <p>{displayLabel(compactToolSummary(tool.output_summary))}</p>}
        {tool.error && !pending && !decided && <p className="inline-error">{displayLabel(tool.error)}</p>}
        {pending && !ready && !active && <p>此记录缺少可用的审批编号，请重新提问。</p>}
        {ready && (
          <div className="confirmation-box">
            <p>{tool.search_enrichment ? "可确认读取此页，或跳过剩余网页，用已有内容回答。" :
              "请核对目标与完整参数。本次只批准上面这一项操作。"}</p>
            <div className="confirmation-actions">
              <button className="primary-action compact" type="button" disabled={actions.busy}
                onClick={() => actions.onConfirm(tool)}>
                <Check size={15} aria-hidden="true"/>确认执行
              </button>
              {tool.search_enrichment && <button className="secondary-action compact" type="button"
                disabled={actions.busy} onClick={() => actions.onConfirm(tool, true)}>
                用已有内容回答
              </button>}
              <button className="secondary-action compact" type="button" disabled={actions.busy}
                onClick={() => actions.onCancel(tool)}>
                <X size={15} aria-hidden="true"/>取消
              </button>
            </div>
            <ApprovalTime date={tool.approval_expires_at}/>
          </div>
        )}
      </div>
    </div>
  );
}

export function ExecutionTraceCard({ trace, decisions, active, ...actions }: TraceActions & {
  trace: ExecutionTrace; active: boolean; decisions: Record<string, ConfirmationDecision>;
}) {
  const { run, statuses, toolCalls, error, plans } = trace;
  const latest = toolCalls.at(-1);
  const pending = toolCalls.find(t => isPending(t) && !["cancelled", "confirmed", "skipped"].includes(decisions[t.id]));
  const decided = latest && decisions[latest.id];
  const approval = latest?.approval_status;
  const pendingLabel = pending?.approval_id ? "等待确认" : active ? "正在保存审批请求" : "缺少审批编号";
  const label = pending ? pendingLabel : error ? "运行中断" :
    decided === "skipped" || approval === "skipped" ? "已跳过" :
    decided === "cancelled" || approval === "cancelled" ? "已取消" :
    approval === "expired" ? "已过期" : approval === "failed" ? "运行中断" :
    decided === "confirmed" || approval === "completed" || approval === "approved" ? "已批准" :
    active ? statuses?.at(-1) || "正在运行" : "查看执行过程";
  const reason = run?.stop_code && Object.hasOwn(stopReasons, run.stop_code) ? stopReasons[run.stop_code] : "";
  const extra = plans.filter(p => p.no_tool || !toolCalls.some(t => t.tool_name === p.tool_name)).at(-1);
  return (
    <div className="run-card">
      <details className="execution-trace" aria-label="执行步骤" open={!!pending || !!error}>
        <summary>
          <Activity size={15} aria-hidden="true" />
          {run ? <RunProgress run={run} label={label}/> : <>
            <span>{label}</span><span className="trace-count">{toolCalls.length || ""}</span>
          </>}
        </summary>
        <div className="execution-trace-body">
          {!!statuses?.length && !pending && <p className="execution-stages">{statuses.join(" · ")}</p>}
          {toolCalls.map(tool => <ToolStep key={tool.id} tool={tool} decision={decisions[tool.id]} actions={actions} active={active}/>)}
          {extra && !reason && !pending && <p className="execution-stages">{displayLabel(extra.reason)}</p>}
          {error && <div className="execution-step failed">
            <AlertCircle size={15} aria-hidden="true" /><div><strong>错误</strong><p>{displayLabel(error)}</p></div>
          </div>}
        </div>
      </details>
      {reason && <p className="execution-hint">{reason}</p>}
    </div>
  );
}
