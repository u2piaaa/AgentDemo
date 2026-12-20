import { ToolCatalog } from "./features/runtime/ToolCatalog";
import { FormEvent, Fragment, KeyboardEvent, useEffect, useEffectEvent, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  ArrowDown,
  ArrowUp,
  AlertCircle,
  BookOpen,
  CalendarClock,
  Check,
  CircleDot,
  ClipboardList,
  Edit2,
  FileUp,
  Loader2,
  LogIn,
  LogOut,
  LockKeyhole,
  Menu,
  MessageSquare,
  MessageSquarePlus,
  Moon,
  Search,
  ShieldCheck,
  Square,
  Settings2,
  Sparkles,
  Sun,
  Trash2,
  User as UserIcon,
  UserPlus,
  Wrench,
  X,
} from "lucide-react";
import {
  cancelTask,
  ApiError,
  type AuthStatus,
  cancelToolApproval,
  checkAccessToken,
  clearAccessToken,
  clearAuthToken,
  currentSessionSignal,
  createAgentTask,
  createConversation,
  createTaskSchedule,
  deleteConversation,
  deleteTaskSchedule,
  getCurrentUser,
  getAuthStatus,
  getConversations,
  getDocuments,
  getChatWindow,
  getTasks,
  getTaskSchedules,
  getTools,
  login,
  logout,
  openLocalWorkspace,
  register,
  setAccessToken,
  setAuthToken,
  setTaskScheduleEnabled,
  streamChat,
  streamConfirmedTool,
  runTaskScheduleNow,
  updateConversationTitle,
  uploadDocument
} from "./api";
import { mergeComparison } from "./features/workspace/comparison";
import { graphEvidence, retrievalLabel } from "./features/workspace/graphEvidence";
import { useWorkspaceState, WorkspaceContext, type Workspace } from "./features/workspace/Workspace";
import { freshOptions, type Options, type Page } from "./features/workspace/types";
import { AnswerBody, ChatControls, RoutingHint, SelectedSources, UserMessage } from "./features/workspace/ChatControls";
import { WorkspaceNav, WorkspacePage, Sheets, QuickStart } from "./features/workspace/Navigation";
import { Mark } from "./features/workspace/Shared";
import { LocalGate } from "./features/workspace/LocalIdentity";
import { useLocalAccount } from "./features/workspace/useLocalAccount";
import { RemoteShortcut } from "./features/remote/RemoteShortcut";
import { displayLabel } from "./features/runtime/display";
import { useModalLayer } from "./lib/useModalLayer";
import { useMediaQuery } from "./lib/useMediaQuery";
import { StreamScope } from "./lib/streamScope";
import { readBrowserStorage, writeBrowserStorage } from "./lib/browserStorage";
import { TaskList } from "./features/tasks/TaskList";
import { DocumentCard } from "./features/knowledge/DocumentCard";
import { ScheduleComposer } from "./features/tasks/ScheduleComposer";
import { ScheduleList } from "./features/tasks/ScheduleList";
import { isTaskTerminal, taskStatusLabel } from "./features/tasks/taskUtils";
import {
  appendTraceStatus,
  compactSummary,
  compactToolSummary,
  createExecutionTrace,
  conversationTools,
  extractLatestCitations,
  formatDuration,
  hasPendingConfirmation,
  hasVisibleTraceSteps,
  isPending,
  makeClientId,
  mergeToolResult,
  runtimeStatusLabel,
  traceFromDoneEvent,
  traceFromMessage
} from "./features/runtime/runtimeTrace";
import type {
  ConfirmationDecision,
  DraftMessage,
  ExecutionTrace,
  ToolTrace
} from "./features/runtime/runtimeTrace";
import type {
  Citation,
  Conversation,
  KnowledgeDocument,
  StreamEvent,
  Task,
  TaskSchedule,
  TaskScheduleCreateInput,
  ToolManifest,
  User
} from "./types";

import { consumeChatLink, inClient, onDevice, ServerInfo, WebEntry } from "./features/workspace/LocalAccess";
import { ChatDrafts, useChatDrafts } from "./features/workspace/ChatDrafts";
import { useWorkspaceChanges } from "./features/workspace/useWorkspaceChanges";
import { approvalMessage, useChatWindow } from "./features/workspace/useChatWindow";

import { ExecutionTraceCard, providerLabel } from "./features/runtime/ExecutionTraceCard";

type Theme = "light" | "dark";
type InspectorTab = "activity" | "context" | "tools";

function initialTheme(): Theme {
  if (typeof window === "undefined") return "light";
    const stored = readBrowserStorage("agentdemo-theme");
  if (stored === "light" || stored === "dark") return stored;
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function App() {
  const [theme, setTheme] = useState<Theme>(initialTheme);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const windowedChat = useChatWindow();
  const { messages, setMessages, earlierTools, messageListRef, followLatest } = windowedChat;
  const [tools, setTools] = useState<ToolManifest[]>([]);
  const [input, setInput] = useState("");
  const [status, setStatus] = useState("就绪");
  const [isStreaming, setIsStreaming] = useState(false);
  const [citations, setCitations] = useState<Citation[]>([]);
  const graphCitations = graphEvidence(citations);
  const [currentUser, setCurrentUser] = useState<User | null>(null);
  const [authStatus, setAuthStatus] = useState<AuthStatus>({ required: false });
  const server = authStatus.server === true;
  const registration = !server && authStatus.registration !== false;
  const [hasAccess, setHasAccess] = useState(false);
  const [accessTokenInput, setAccessTokenInput] = useState("");
  const [accessError, setAccessError] = useState("");
  const [requestedMode, setAuthMode] = useState<"login" | "register">("login");
  const authMode = registration ? requestedMode : "login";
  const [authUsername, setAuthUsername] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [isCheckingAuth, setIsCheckingAuth] = useState(true);
  const [authRetry, setAuthRetry] = useState(0);
  const [bootstrapError, setBootstrapError] = useState("");
  const [isAuthenticating, setIsAuthenticating] = useState(false);
  const [isLoggingOut, setIsLoggingOut] = useState(false);
  const [logoutError, setLogoutError] = useState("");
  const [authError, setAuthError] = useState("");
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [taskError, setTaskError] = useState("");
  const [isLoadingTasks, setIsLoadingTasks] = useState(false);
  const [isCreatingTask, setIsCreatingTask] = useState(false);
  const [cancellingTaskIds, setCancellingTaskIds] = useState<Set<string>>(() => new Set());
  const [schedules, setSchedules] = useState<TaskSchedule[]>([]);
  const [scheduleError, setScheduleError] = useState("");
  const [isLoadingSchedules, setIsLoadingSchedules] = useState(false);
  const [isCreatingSchedule, setIsCreatingSchedule] = useState(false);
  const [isScheduleComposerOpen, setIsScheduleComposerOpen] = useState(false);
  const [updatingScheduleIds, setUpdatingScheduleIds] = useState<Set<string>>(
    () => new Set()
  );
  const [uploadStatus, setUploadStatus] = useState("");
  const [uploadError, setUploadError] = useState("");
  const [isUploading, setIsUploading] = useState(false);
  const [isEditingTitle, setIsEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState("");
  const [conversationToDelete, setConversationToDelete] = useState<Conversation | null>(null);
  const [isSidebarOpen, setIsSidebarOpen] = useState(false);
  const [isInspectorOpen, setIsInspectorOpen] = useState(false);
  const [inspectorTab, setInspectorTab] = useState<InspectorTab>("activity");
  const [executionTraces, setExecutionTraces] = useState<Record<string, ExecutionTrace>>({});
  const [confirmationDecisions, setConfirmationDecisions] = useState<Record<string, ConfirmationDecision>>({});
  const executionTraceRef = useRef<Record<string, ExecutionTrace>>({});
  const pendingConfirmationConversationRef = useRef<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const taskStatusRef = useRef<Record<string, string>>({});
  const streamScope = useRef(new StreamScope());
  const streamStopped = useRef(false);
  const visiblePreview = useRef<string | null>(null);
  const threadEpoch = useRef(0);
  const attachmentRevision = useRef(0);
  const drafts = useChatDrafts();
  const newChatButton = useRef<HTMLButtonElement | null>(null);
  const [feedback, setFeedback] = useState<{message: string; prompt?: string} | null>(null);
  const [isSavingTitle, setIsSavingTitle] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const [cancellingApproval, setCancellingApproval] = useState(false);
  const [showJumpToLatest, setShowJumpToLatest] = useState(false);
  const desk = useWorkspaceState(currentUser?.id);
  function reconnect() {
    setIsCheckingAuth(true);
    setAuthRetry((value) => value + 1);
  }
  const localAccount = useLocalAccount(setCurrentUser, resetWorkspace, reconnect, desk.notify);
  const identity = server ? undefined : localAccount.identity;
  const compactLayout = useMediaQuery("(max-width: 1100px)");
  const sidebarRef = useModalLayer<HTMLElement>(compactLayout && isSidebarOpen, () => setIsSidebarOpen(false));
  const inspectorRef = useModalLayer<HTMLElement>(compactLayout && isInspectorOpen, () => setIsInspectorOpen(false), ".mobile-inspector-button");
  const deleteDialogRef = useModalLayer<HTMLDivElement>(Boolean(conversationToDelete), () => { if (!isDeleting) setConversationToDelete(null); });

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    writeBrowserStorage("agentdemo-theme", theme);
  }, [theme]);

  useEffect(() => () => {
    threadEpoch.current++;
    streamScope.current.invalidate();
  }, []);

  // Unrelated async actions on a single thread may run together. Their results
  // must not replace a different thread, even after switching away and back.
  function currentThread() {
    const epoch = threadEpoch.current;
    return () => threadEpoch.current === epoch;
  }

  function leaveThread() {
    drafts.leave();
    threadEpoch.current++;
    streamScope.current.invalidate();
    streamStopped.current = false;
    pendingConfirmationConversationRef.current = null;
    setIsStreaming(false);
    setFeedback(null);
    setIsSavingTitle(false);
    setIsEditingTitle(false);
    setIsCreatingTask(false);
    setIsCreatingSchedule(false);
    setIsUploading(false);
    setCancellingApproval(false);
    setCancellingTaskIds(new Set());
    setUpdatingScheduleIds(new Set());
    setTaskError("");
    setScheduleError("");
    setUploadError("");
    setIsScheduleComposerOpen(false);
    setDocuments([]);
    setTasks([]);
    setSchedules([]);
    setCitations([]);
    windowedChat.replace();
    setConfirmationDecisions({});
    taskStatusRef.current = {};
    executionTraceRef.current = {};
    setExecutionTraces({});
    followLatest.current = true;
    setShowJumpToLatest(false);
    setStatus("就绪");
    if (fileInputRef.current) fileInputRef.current.value = "";
  }

  useEffect(() => {
    const area = textareaRef.current;
    if (!area) return;
    area.style.height = "auto";
    area.style.height = `${Math.min(area.scrollHeight, 200)}px`;
  }, [input, currentUser, desk.page]);

  useEffect(() => {
    let active = true;
    setIsCheckingAuth(true);
    setBootstrapError("");
    async function restoreSession() {
      try {
        const accessStatus = await getAuthStatus();
        if (!active) return;
        setAuthStatus(accessStatus);
        // Do not forward a project token left by an earlier deployment on this origin.
        if (accessStatus.server && !accessStatus.required) clearAccessToken();
        if (accessStatus.required) {
          const isAllowed = await checkAccessToken();
          if (!active) return;
          if (!isAllowed) {
            clearAccessToken();
            setHasAccess(false);
            setCurrentUser(null);
            return;
          }
        }
        setHasAccess(true);
        if (accessStatus.local && !accessStatus.server) {
          const result = await openLocalWorkspace();
          if (active) localAccount.restore(result);
          return;
        }
        localAccount.reset();
        try {
          const user = await getCurrentUser();
          if (active) setCurrentUser(user);
        } catch (error) {
          if (!active) return;
          if (error instanceof ApiError && error.status === 401) {
            clearAuthToken();
            setCurrentUser(null);
          } else {
            throw error;
          }
        }
      } catch (error) {
        if (active) setBootstrapError(error instanceof Error ? error.message : "服务暂不可用");
      } finally {
        if (active) setIsCheckingAuth(false);
      }
    }
    void restoreSession();
    return () => { active = false; };
  }, [authRetry]);

  useEffect(() => {
    function expired() {
      resetWorkspace();
      setAuthError("登录状态已过期，请重新登录。");
    }
    function accessRequired() {
      resetWorkspace();
      clearAccessToken();
      setAuthStatus((previous) => ({ ...previous, required: true }));
      setHasAccess(false);
    }
    window.addEventListener("agent-session-expired", expired);
    window.addEventListener("agent-access-required", accessRequired);
    return () => {
      window.removeEventListener("agent-session-expired", expired);
      window.removeEventListener("agent-access-required", accessRequired);
    };
  }, []);

  // The composer is usable while the initial history request is in flight.
  // Its reply may populate the sidebar, but must never claim a new question.
  const composerInUse = useEffectEvent(() =>
    !!input || !!activeConversationId || desk.explicitOptions !== null ||
    isStreaming || isUploading || isCreatingTask || isCreatingSchedule
  );

  useEffect(() => {
    if (!currentUser) {
      return;
    }
    let active = true;
    const failed = (error: unknown) => {
      if (active && !(error instanceof DOMException && error.name === "AbortError")) {
        setStatus(error instanceof Error ? error.message : "无法加载工作区");
      }
    };
    const current = currentThread();
    getConversations().then((items) => {
      if (!active) return;
      const requested = consumeChatLink();
      if (!current() || composerInUse()) {
        setConversations(list => list.length ? list : items);
        return;
      }
      setConversations(items);
      const selected = requested ? items.find((item) => item.id === requested) : items[0];
      if (requested && !selected) desk.notify("当前工作区中找不到这段对话，请检查所用的账号。");
      setActiveConversationId(selected?.id ?? null);
      desk.setOptions(selected ? selected.last_workspace ?? freshOptions() : null);
    }).catch(failed);
    getTools().then((items) => { if (active) setTools(items); }).catch(failed);
    return () => { active = false; };
  }, [currentUser]);

  useEffect(() => {
    if (isStreaming || streamStopped.current) {
      return;
    }
    if (!activeConversationId) {
      windowedChat.replace();
      setDocuments([]);
      setCitations([]);
      setTasks([]);
      setSchedules([]);
      executionTraceRef.current = {};
      setExecutionTraces({});
      setConfirmationDecisions({});
      setUploadStatus("");
      return;
    }
    if (
      pendingConfirmationConversationRef.current === activeConversationId &&
      Object.values(executionTraceRef.current).some(hasPendingConfirmation)
    ) {
      return;
    }
    let active = true;
    const revision = attachmentRevision.current;
    Promise.all([getChatWindow(activeConversationId), getDocuments(activeConversationId)]).then(
      ([loadedWindow, loadedDocuments]) => {
        if (!active) return;
        windowedChat.replace(loadedWindow);
        const loadedMessages = loadedWindow.items;
        if (revision === attachmentRevision.current) setDocuments(loadedDocuments);
        const filteredTraces = (() => {
          const messageIds = new Set(loadedMessages.map((message) => message.id));
          return Object.fromEntries(
            Object.entries(executionTraceRef.current).filter(([messageId]) => messageIds.has(messageId))
          );
        })();
        executionTraceRef.current = filteredTraces;
        setExecutionTraces(filteredTraces);
        setConfirmationDecisions({});
        setCitations(extractLatestCitations(loadedMessages));
      }
    ).catch((error) => {
      if (active) {
        const message = error instanceof Error ? error.message : "无法加载对话";
        setFeedback({message});
        setStatus(message);
      }
    });
    return () => { active = false; };
  }, [activeConversationId, isStreaming]);

  function updateExecutionTrace(
    assistantMessageId: string,
    updater: (trace: ExecutionTrace) => ExecutionTrace
  ) {
    const nextTrace = updater(executionTraceRef.current[assistantMessageId] ?? createExecutionTrace());
    executionTraceRef.current = {
      ...executionTraceRef.current,
      [assistantMessageId]: nextTrace
    };
    setExecutionTraces((current) => ({
      ...current,
      [assistantMessageId]: nextTrace
    }));
  }

  useLayoutEffect(() => {
    const list = messageListRef.current;
    if (!list) return;
    if (followLatest.current) list.scrollTop = list.scrollHeight;
  }, [messages, executionTraces, desk.page]);

  useEffect(() => {
    if (!currentUser || !activeConversationId) {
      setTasks([]);
      setTaskError("");
      setIsLoadingTasks(false);
      setSchedules([]);
      setScheduleError("");
      setIsLoadingSchedules(false);
      return;
    }

    let isActive = true;
    async function loadConversationTasks(showLoading: boolean) {
      if (showLoading) {
        setIsLoadingTasks(true);
        setIsLoadingSchedules(true);
      }
      try {
        const [loadedTasks, loadedSchedules] = await Promise.all([
          getTasks(activeConversationId),
          getTaskSchedules(activeConversationId)
        ]);
        if (!isActive) return;
        const completedTask = loadedTasks.find((task) => {
          const previousStatus = taskStatusRef.current[task.id];
          return (
            previousStatus !== undefined &&
            previousStatus !== task.status &&
            isTaskTerminal(task.status)
          );
        });
        taskStatusRef.current = Object.fromEntries(
          loadedTasks.map((task) => [task.id, task.status])
        );
        setTasks(loadedTasks);
        setSchedules(loadedSchedules);
        setTaskError("");
        setScheduleError("");
        if (completedTask && !isStreaming) {
          setStatus(taskStatusLabel(completedTask.status));
          if (!streamStopped.current && !pendingConfirmationConversationRef.current) {
            const nextMessages = await getChatWindow(activeConversationId!);
            if (!isActive) return;
            windowedChat.replace(nextMessages);
            setCitations(extractLatestCitations(nextMessages.items));
            desk.refresh();
          }
        }
      } catch (error) {
        if (!isActive) return;
        setTaskError(error instanceof Error ? error.message : "无法加载任务");
        setScheduleError(error instanceof Error ? error.message : "无法加载计划");
      } finally {
        if (isActive) {
          setIsLoadingTasks(false);
          setIsLoadingSchedules(false);
        }
      }
    }

    void loadConversationTasks(true);
    const interval = window.setInterval(() => void loadConversationTasks(false), 5000);
    return () => {
      isActive = false;
      window.clearInterval(interval);
    };
  }, [activeConversationId, currentUser, isStreaming]);

  const activeConversation = useMemo(
    () => conversations.find((item) => item.id === activeConversationId),
    [activeConversationId, conversations]
  );

  const sync = useWorkspaceChanges(
    currentUser?.id,
    Boolean(desk.sheet || isStreaming || cancellingApproval || isUploading || isLoggingOut ||
      isCreatingTask || isCreatingSchedule || isEditingTitle || isSavingTitle || conversationToDelete ||
      isScheduleComposerOpen || windowedChat.loading),
    async (change, signal) => {
      const current = currentThread();
      const relevant = () => current() && !signal.aborted;
      if (change.chats) {
        const updated = await getConversations(signal);
        if (!relevant()) return false;
        const next = updated.find((chat) => chat.id === activeConversationId);
        if (activeConversationId && activeConversation && !next) {
          leaveThread();
          setActiveConversationId(null);
          desk.notify("这段对话已在其他窗口删除。未发送的文字保留在输入框里。");
        } else if (activeConversationId && next && !streamStopped.current) {
          const [tail, attachments] = await Promise.all([
            getChatWindow(activeConversationId, undefined, 48, signal),
            getDocuments(activeConversationId, signal),
          ]);
          if (!relevant()) return false;
          setDocuments(attachments);
          const changed = next.updated_at !== activeConversation?.updated_at ||
            tail.total !== windowedChat.offset + messages.length ||
            messages.at(-1)?.id !== tail.items.at(-1)?.id;
          const waiting = pendingConfirmationConversationRef.current === activeConversationId ||
            [...earlierTools, ...messages].some((m) => hasPendingConfirmation(traceFromMessage(m) ?? undefined));
          if (changed || waiting) {
            windowedChat.reconcile(tail);
            executionTraceRef.current = {};
            pendingConfirmationConversationRef.current = null;
            setExecutionTraces({});
            setConfirmationDecisions({});
            setCitations(extractLatestCitations(tail.items));
            const needsDecision = [...tail.earlier_tools, ...tail.items]
              .some((m) => hasPendingConfirmation(traceFromMessage(m) ?? undefined));
            setStatus(needsDecision ? "等待工具确认" : "已同步");
            if (!followLatest.current && changed) setShowJumpToLatest(true);
          }
        }
        setConversations(updated);
      }
      if (change.library) desk.refresh();
      return true;
    },
  );

  const filteredConversations = conversations;

  const { history: toolHistory, receipts } = useMemo(
    () => conversationTools(earlierTools, messages, executionTraces, confirmationDecisions),
    [executionTraces, messages, earlierTools, confirmationDecisions],
  );

  const lastReview = useRef<string | undefined>(undefined);
  const pendingReviews = toolHistory.filter(tool => isPending(tool) && tool.approval_id &&
    !["confirmed", "cancelled", "skipped"].includes(confirmationDecisions[tool.id]));
  function goToReview() {
    const cards = Array.from(messageListRef.current?.querySelectorAll<HTMLElement>("[data-approval]") ?? []);
    if (!cards.length) return;
    const last = cards.findIndex(card => card.dataset.approval === lastReview.current);
    const card = cards[(last + 1) % cards.length];
    lastReview.current = card.dataset.approval;
    const details = card.closest("details");
    if (details) details.open = true;
    // Focus the whole request for review. Never preselect the approve action.
    card.focus({preventScroll:true});
    card.scrollIntoView({block:"center"});
  }

  useEffect(() => {
    setIsEditingTitle(false);
    setTitleDraft(activeConversation?.title ?? "");
  }, [activeConversation?.id, activeConversation?.title]);

  function navigate(page: Page, id?: string) {
    setIsSidebarOpen(false);
    setIsInspectorOpen(false);
    desk.go(page, id);
  }

  function startDraft(options: Options, draft: string) {
    leaveThread();
    setActiveConversationId(null);
    setInput(draft);
    desk.setOptions(options);
    navigate("chat");
    window.requestAnimationFrame(() => textareaRef.current?.focus());
  }

  function compose(options: Options, prompt?: string) {
    // Changing the scope in the composer carries the question into the new
    // scope. An independent entry point supplies a new prompt or a blank one.
    if (prompt !== undefined) drafts.park(activeConversationId, input, desk.options);
    startDraft(options, prompt ?? input);
  }

  function handleNewConversation() {
    const next = { ...desk.options, remember: false, semantic: false };
    if (next.scope.mode === "items" || desk.unavailable) {
      next.scope = { mode: "conversation", space_ids: [], edition: "current" };
    }
    compose(desk.preferences.defaults ?? next, "");
  }

  function handleSelectConversation(conversationId: string, selected?: Conversation, deleted = false) {
    if (conversationId !== activeConversationId) {
      if (!deleted) drafts.park(activeConversationId, input, desk.options);
      leaveThread();
      const draft = drafts.take(conversationId);
      setInput(draft?.text ?? "");
      const chat = selected ?? conversations.find(c => c.id === conversationId);
      desk.setOptions(draft?.options ?? chat?.last_workspace ?? freshOptions());
    }
    setActiveConversationId(conversationId);
    navigate("chat");
  }

  // Forks and deletions can finish after navigation, edits or model changes.
  // Compare with the latest committed view before touching the composer.
  const session = currentSessionSignal();
  const viewKey = useMemo(() => Symbol(), [
    activeConversationId, desk.page, desk.sheet, desk.explicitOptions, input,
    isStreaming, isUploading, isCreatingTask, isCreatingSchedule,
  ]);
  const visibleView = useRef({ viewKey, activeConversationId });
  useLayoutEffect(() => {
    visibleView.current = { viewKey, activeConversationId };
  }, [viewKey, activeConversationId]);

  const workspace: Workspace = {
    ...desk, navigate, compose, identity, server, selectChat: handleSelectConversation,
    resume(conversation) {
      if (session.aborted) return;
      setConversations(items => [conversation, ...items.filter(c => c.id !== conversation.id)]);
      if (visibleView.current.viewKey !== viewKey) {
        desk.notify("已创建独立副本，可在最近对话中打开");
        return;
      }
      handleSelectConversation(conversation.id, conversation);
      desk.notify("已打开独立对话，原记录保留");
    },
    detach(id) {
      attachmentRevision.current++;
      setDocuments(items => items.filter(item => item.id !== id));
    },
    async refreshChats(deleted) {
      // History may have unmounted while DELETE was in flight. Remove only
      // that ID, and leave a reopened chat's newer edits in a fresh composer.
      if (deleted) {
        drafts.forget(deleted);
        setConversations(items => items.filter(item => item.id !== deleted));
        if (visibleView.current.activeConversationId === deleted) {
          leaveThread();
          setActiveConversationId(null);
          if (visibleView.current.viewKey === viewKey) {
            setInput("");
            desk.setOptions(null);
          }
        }
        return;
      }
      const current = currentThread();
      const chats = await getConversations();
      if (!current()) return;
      setConversations(chats);
    },
    usePreset(preset) {
      if (preset.kind === "persona") {
        if (desk.local || desk.options.scope.mode === "none") {
          desk.notify("请先在对话中选择对话模型和可用的记忆范围");
          return;
        }
        desk.setOptions({ ...desk.options, persona_id: preset.id ?? null });
      } else setInput(old => old ? old + "\n\n" + preset.instructions : preset.instructions);
      navigate("chat");
      window.requestAnimationFrame(() => textareaRef.current?.focus());
    }
  };

  async function handleAccessSubmit(event: FormEvent) {
    event.preventDefault();
    const token = accessTokenInput.trim();
    if (!token) return;
    setAccessError("");

    try {
      const isAllowed = await checkAccessToken(token);
      if (!isAllowed) {
        clearAccessToken();
        setAccessError("访问令牌无效");
        return;
      }
      setAccessToken(token);
      setHasAccess(true);
      setAccessTokenInput("");
      reconnect();
    } catch (error) {
      clearAccessToken();
      setAccessError(error instanceof Error ? error.message : "访问令牌无效");
    }
  }

  async function handleAuthSubmit(event: FormEvent) {
    event.preventDefault();
    const username = authUsername.trim();
    if (!username || !authPassword || isAuthenticating) return;
    setIsAuthenticating(true);
    setAuthError("");

    try {
      const response =
        authMode === "login"
          ? await login(username, authPassword)
          : await register(username, authPassword);
      setAuthToken(response.token);
      setCurrentUser(response.user);
      setAuthPassword("");
    } catch (error) {
      clearAuthToken();
      setAuthError(server && error instanceof TypeError ? "无法连接当前服务器，请检查网络后重试。"
        : error instanceof Error ? displayLabel(error.message) : "登录验证失败");
    } finally {
      setIsAuthenticating(false);
    }
  }

  async function handleLogout() {
    setIsLoggingOut(true);
    setLogoutError("");
    try {
      await logout();
      resetWorkspace();
    } catch (error) {
      setLogoutError(error instanceof Error ? error.message : "未能注销当前会话，请重试。");
    } finally {
      setIsLoggingOut(false);
    }
  }

  function resetWorkspace() {
    localAccount.reset();
    desk.clearOwner();
    setAuthMode("login");
    setAuthUsername("");
    setAuthPassword("");
    setAuthError("");
    setConversationToDelete(null);
    drafts.clear();
    setIsDeleting(false);
    setDeleteError("");
    leaveThread();
    desk.go("chat");
    clearAuthToken();
    setCurrentUser(null);
    setConversations([]);
    setActiveConversationId(null);
    setInput("");
    setTools([]);
    setLogoutError("");
    setStatus("就绪");
    setIsSidebarOpen(false);
    setIsInspectorOpen(false);
  }

  async function handleDeleteConversation() {
    if (!conversationToDelete || isDeleting || isStreaming) return;
    const deletedId = conversationToDelete.id;
    const current = currentThread();
    setDeleteError("");
    setIsDeleting(true);
    try {
      await deleteConversation(deletedId);
      if (!current()) return;
      setConversationToDelete(null);
      drafts.forget(deletedId);
      setConversations((items) => items.filter((item) => item.id !== deletedId));
      if (activeConversationId === deletedId) {
        const next = conversations.find((item) => item.id !== deletedId);
        setIsDeleting(false);
        if (next) handleSelectConversation(next.id, next, true);
        else startDraft(desk.preferences.defaults ?? freshOptions(), "");
      }
      desk.refresh();
    } catch (error) {
      if (current()) setDeleteError(error instanceof Error ? error.message : "删除失败，请重试");
    } finally {
      if (current()) setIsDeleting(false);
    }
  }

  async function handleSaveTitle(event: FormEvent) {
    event.preventDefault();
    const title = titleDraft.trim();
    if (!activeConversationId || isSavingTitle || !title) return;
    const current = currentThread();
    setIsSavingTitle(true);
    try {
      const updated = await updateConversationTitle(activeConversationId, title);
      if (!current()) return;
      setConversations((items) =>
        items.map((item) => (item.id === updated.id ? updated : item))
      );
      setIsEditingTitle(false);
    } catch (error) {
      if (current()) desk.notify(error instanceof Error ? error.message : "修改标题失败，请重试");
    } finally {
      if (current()) setIsSavingTitle(false);
    }
  }

  function handleCancelTitleEdit() {
    setTitleDraft(activeConversation?.title ?? "");
    setIsEditingTitle(false);
  }

  async function handleCancelTask(taskId: string) {
    if (cancellingTaskIds.has(taskId)) return;
    setCancellingTaskIds((current) => new Set(current).add(taskId));
    setTaskError("");
    const current = currentThread();
    try {
      const updated = await cancelTask(taskId);
      if (!current()) return;
      taskStatusRef.current = { ...taskStatusRef.current, [updated.id]: updated.status };
      setTasks((current) => current.map((task) => (task.id === updated.id ? updated : task)));
      if (!isStreaming) {
        setStatus(taskStatusLabel(updated.status));
      }
    } catch (error) {
      if (!current()) return;
      setTaskError(error instanceof Error ? error.message : "取消任务失败");
    } finally {
      if (current()) {
        setCancellingTaskIds((current) => {
          const next = new Set(current);
          next.delete(taskId);
          return next;
        });
      }
    }
  }

  async function handleCreateBackgroundTask() {
    const text = input.trim();
    if (!text || isStreaming || isCreatingTask) return;
    setIsCreatingTask(true);
    setTaskError("");
    setStatus("正在提交后台任务");
    const current = currentThread();
    try {
      let conversationId = activeConversationId;
      if (!conversationId) {
        const conversation = await createConversation(text.slice(0, 80), desk.options);
        if (!current()) return;
        conversationId = conversation.id;
        setConversations((current) => [conversation, ...current]);
        setActiveConversationId(conversation.id);
        windowedChat.replace();
        setDocuments([]);
        setCitations([]);
        executionTraceRef.current = {};
        setExecutionTraces({});
        setConfirmationDecisions({});
      }
      const task = await createAgentTask(text, conversationId, desk.options);
      if (!current()) return;
      taskStatusRef.current = { ...taskStatusRef.current, [task.id]: task.status };
      setTasks((current) => [task, ...current.filter((item) => item.id !== task.id)]);
      setInput(draft => draft === input ? "" : draft);
      setStatus("后台任务已排队");
      desk.notify("后台任务已排队，可在运行详情查看");
    } catch (error) {
      if (!current()) return;
      const message = error instanceof Error ? error.message : "创建后台任务失败";
      setTaskError(message);
      setStatus(message);
      setFeedback({message});
    } finally {
      if (current()) {
        setIsCreatingTask(false);
      }
    }
  }

  async function handleCreateSchedule(
    draft: Omit<TaskScheduleCreateInput, "prompt" | "conversation_id">
  ) {
    const text = input.trim();
    if (!text || isStreaming || isCreatingSchedule || desk.unavailable || !desk.catalog) return;
    setIsCreatingSchedule(true);
    setScheduleError("");
    setStatus("正在创建计划");
    const current = currentThread();
    try {
      let conversationId = activeConversationId;
      if (!conversationId) {
        const conversation = await createConversation(text.slice(0, 80), desk.options);
        if (!current()) return;
        conversationId = conversation.id;
        setConversations((current) => [conversation, ...current]);
        setActiveConversationId(conversation.id);
        windowedChat.replace();
        setDocuments([]);
        setCitations([]);
        setTasks([]);
        setSchedules([]);
        executionTraceRef.current = {};
        setExecutionTraces({});
        setConfirmationDecisions({});
      }
      const schedule = await createTaskSchedule({
        ...draft,
        workspace: desk.options,
        prompt: text,
        conversation_id: conversationId
      });
      if (!current()) return;
      setSchedules((current) => [
        schedule,
        ...current.filter((item) => item.id !== schedule.id)
      ]);
      setInput(draft => draft === input ? "" : draft);
      setIsScheduleComposerOpen(false);
      setStatus("计划已创建");
      desk.notify("计划已创建，可在运行详情管理");
    } catch (error) {
      if (!current()) return;
      const message = error instanceof Error ? error.message : "创建计划失败";
      setScheduleError(message);
      setStatus(message);
      setFeedback({message});
    } finally {
      if (current()) {
        setIsCreatingSchedule(false);
      }
    }
  }

  async function handleToggleSchedule(schedule: TaskSchedule, remove = false) {
    if (updatingScheduleIds.has(schedule.id)) return;
    setUpdatingScheduleIds((current) => new Set(current).add(schedule.id));
    setScheduleError("");
    const current = currentThread();
    try {
      if (remove) {
        await deleteTaskSchedule(schedule.id);
        if (!current()) return;
        setSchedules(current => current.filter(item => item.id !== schedule.id));
        setStatus("计划已删除");
        return;
      }
      const updated = await setTaskScheduleEnabled(schedule.id, !schedule.enabled);
      if (!current()) return;
      setSchedules((current) =>
        current.map((item) => (item.id === updated.id ? updated : item))
      );
      setStatus(updated.enabled ? "计划已恢复" : "计划已暂停");
    } catch (error) {
      if (!current()) return;
      const message = error instanceof Error ? error.message : "更新计划失败";
      setScheduleError(message);
      setStatus(message);
      setFeedback({message});
    } finally {
      if (current()) {
        setUpdatingScheduleIds((current) => {
          const next = new Set(current);
          next.delete(schedule.id);
          return next;
        });
      }
    }
  }

  async function handleRunScheduleNow(schedule: TaskSchedule) {
    if (updatingScheduleIds.has(schedule.id)) return;
    setUpdatingScheduleIds((current) => new Set(current).add(schedule.id));
    setScheduleError("");
    const current = currentThread();
    try {
      const task = await runTaskScheduleNow(schedule.id);
      if (!current()) return;
      taskStatusRef.current = { ...taskStatusRef.current, [task.id]: task.status };
      setTasks((current) => [task, ...current.filter((item) => item.id !== task.id)]);
      setStatus("计划任务已排队");
    } catch (error) {
      if (!current()) return;
      const message = error instanceof Error ? error.message : "运行计划失败";
      setScheduleError(message);
      setStatus(message);
      setFeedback({message});
    } finally {
      if (current()) {
        setUpdatingScheduleIds((current) => {
          const next = new Set(current);
          next.delete(schedule.id);
          return next;
        });
      }
    }
  }

  async function handleCancelTool(tool: ToolTrace) {
    if (!activeConversationId || !tool.approval_id || isStreaming || cancellingApproval) return;
    setCancellingApproval(true);
    setFeedback(null);
    const current = currentThread();
    try {
      await cancelToolApproval(activeConversationId, tool.approval_id);
      if (!current()) return;
      pendingConfirmationConversationRef.current = null;
      setConfirmationDecisions((current) => ({ ...current, [tool.id]: "cancelled" }));
      const loaded = await getChatWindow(activeConversationId);
      if (!current()) return;
      windowedChat.replace(loaded);
      executionTraceRef.current = {};
      setExecutionTraces({});
      setStatus("已取消工具审批");
    } catch (error) {
      if (!current()) return;
      const message = error instanceof Error ? error.message : "取消工具审批失败";
      setFeedback({message});
      setStatus(message);
    } finally {
      if (current()) setCancellingApproval(false);
    }
  }

  async function handleConfirmTool(assistantSourceId: string, tool: ToolTrace, finishSearch = false) {
    if (!activeConversationId || isStreaming || cancellingApproval) return;
    const originalMessage = approvalMessage(assistantSourceId, messages, earlierTools);
    if (!originalMessage) {
      setFeedback({message:"原始提问已不可用，无法继续审批。"});
      return;
    }

    setFeedback(null);
    const run = streamScope.current.begin();
    streamStopped.current = false;
    followLatest.current = true;
    pendingConfirmationConversationRef.current = null;
    const assistantMessageId = makeClientId("assistant-confirmed");
    setConfirmationDecisions((current) => ({ ...current, [tool.id]: finishSearch ? "skipped" : "confirmed" }));
    setIsStreaming(true);
    setStatus(finishSearch ? "正在根据已取得的内容回答" : `正在继续执行 ${tool.tool_name}`);
    const initialTrace = createExecutionTrace();
    executionTraceRef.current = { ...executionTraceRef.current, [assistantMessageId]: initialTrace };
    setExecutionTraces((current) => ({ ...current, [assistantMessageId]: initialTrace }));
    setMessages((current) => [
      ...current,
      { id: assistantMessageId, role: "assistant", content: "" }
    ]);

    try {
      await streamConfirmedTool(
        {
          conversationId: activeConversationId,
          approvalId: tool.approval_id,
          action: finishSearch ? "finish_search" : "execute",
          message: originalMessage,
          toolName: tool.tool_name,
          arguments: tool.arguments,
          reason: tool.reason ? `Confirmed: ${tool.reason}` : `Confirmed ${tool.tool_name}.`
        },
        (event) => handleRuntimeEvent(assistantMessageId, event, run.version), run.signal
      );
    } catch (error) {
      if (!streamScope.current.isCurrent(run.version)) return;
      // A rejected claim may still be pending. A consumed one must never be replayed.
      // Reload the persisted state, keeping a failure notice outside the message list.
      const reason = run.signal.aborted ? "已停止等待" : error instanceof Error ? displayLabel(error.message) : "继续执行工具失败";
      setMessages(current => current.map(item => item.id === assistantMessageId && item.metadata?.preview
        ? {...item, metadata: {...item.metadata, interrupted:true}} : item));
      setFeedback({message: `${reason} 请核对工具历史和审批状态。`});
      setStatus(reason);
    } finally {
      if (streamScope.current.isCurrent(run.version)) setIsStreaming(false);
    }
  }

  function handleRuntimeEvent(assistantMessageId: string, event: StreamEvent, version: number) {
    if (!streamScope.current.isCurrent(version)) return;
    if (event.event === "status") {
      if (!activeConversationId && event.data.label === "save_user_message" && event.data.conversation_id) {
        setActiveConversationId(event.data.conversation_id);
      }
      const step = event.data.comparison;
      if (step) {
        if (step.delta || step.result?.content) visiblePreview.current = assistantMessageId;
        setMessages(current => current.map(m => m.id === assistantMessageId ? {
          ...m, metadata: { ...m.metadata, preview: true, answers: mergeComparison(m.metadata?.answers, step) }
        } : m));
      }
      if (step?.delta) return;
      const label = step
        ? `并排回答 · 已返回 ${step.completed}/${step.models.length}${step.result ? " · " + step.result.name : ""}`
        : runtimeStatusLabel(event.data.label, event.data.model, event.data);
      setStatus(label);
      updateExecutionTrace(assistantMessageId, (trace) => ({
        ...trace,
        statuses: appendTraceStatus(trace.statuses, label)
      }));
    }
    if (event.event === "plan") {
      updateExecutionTrace(assistantMessageId, (trace) => ({
        ...trace,
        run: event.data.agent_run ?? trace.run,
        plans: [...trace.plans, event.data]
      }));
    }
    if (event.event === "tool_call") {
      updateExecutionTrace(assistantMessageId, (trace) => {
        const plan = [...trace.plans].reverse().find((item) => item.tool_name === event.data.tool_name);
        const toolId = `${event.data.trace_id ?? event.data.tool_name}-${trace.toolCalls.length}`;
        return {
          ...trace,
          toolCalls: [
            ...trace.toolCalls,
            {
              id: toolId,
              confirmed_approval_id: event.data.confirmed_approval_id,
              review: event.data.review,
              search_enrichment: event.data.search_enrichment,
              step: event.data.step,
              source: event.data.source,
              tool_name: event.data.tool_name,
              provider: event.data.provider,
              provider_tool_id: event.data.provider_tool_id,
              server_name: event.data.server_name,
              status: plan?.requires_confirmation ? "blocked" : "running",
              arguments: event.data.arguments,
              reason: event.data.reason ?? plan?.reason,
              trace_id: event.data.trace_id,
              requires_confirmation: event.data.requires_confirmation ?? plan?.requires_confirmation
            }
          ]
        };
      });
    }
    if (event.event === "tool_result") {
      updateExecutionTrace(assistantMessageId, (trace) => ({
        ...trace,
        toolCalls: mergeToolResult(trace.toolCalls, event.data)
      }));
    }
    if (event.event === "error") {
      throw new Error(displayLabel(event.data.message));
    }
    if (event.event === "token") {
      visiblePreview.current = assistantMessageId;
      setMessages((current) =>
        current.map((message) =>
          message.id === assistantMessageId
            ? { ...message, content: message.content + event.data.text, metadata: {...message.metadata, preview: true} }
            : message
        )
      );
    }
    if (event.event === "done") {
      const conversationId = event.data.conversation_id;
      const existingTrace = executionTraceRef.current[assistantMessageId];
      const durableTrace = traceFromDoneEvent(event.data);
      const liveTrace = existingTrace ? {
        ...existingTrace, run: durableTrace.run ?? existingTrace.run, toolCalls: durableTrace.toolCalls
      } : durableTrace;
      updateExecutionTrace(assistantMessageId, () => liveTrace);
      const awaitingConfirmation = hasPendingConfirmation(liveTrace);
      setActiveConversationId(conversationId);
      setCitations(event.data.citations);
      if (event.data.workspace?.episode_id || event.data.workspace?.memory_saved?.length) desk.refresh();
      setMessages(current => current.map(m => m.id === assistantMessageId ? {
        ...m, metadata: { ...m.metadata, preview: false, workspace: event.data.workspace,
          web_sources: event.data.web_sources, resolves_approval_id: event.data.resolves_approval_id,
          answers: event.data.answers, citations: event.data.citations, tool_calls: event.data.tool_calls, agent_run: event.data.agent_run }
      } : m));
      setStatus(awaitingConfirmation ? "等待工具确认" : "已完成");
      pendingConfirmationConversationRef.current = awaitingConfirmation ? conversationId : null;
      void getConversations().then(async (items) => {
        if (!streamScope.current.isCurrent(version)) return;
        setConversations(items);
        const loadedDocuments = await getDocuments(conversationId);
        if (!streamScope.current.isCurrent(version)) return;
        if (awaitingConfirmation) {
          setDocuments(loadedDocuments);
          void getTasks(conversationId).then((items) => { if (streamScope.current.isCurrent(version)) setTasks(items); }).catch(() => undefined);
          return;
        }
        const loadedMessages = await getChatWindow(conversationId);
        if (!streamScope.current.isCurrent(version)) return;
        // Another window may have appended an approval since this turn ended.
        // Older messages without a trace ID keep their own persisted history.
        const traceId = event.data.trace_id;
        const persistedAssistant = traceId && loadedMessages.items.find(message =>
          message.role === "assistant" && (message.metadata ?? message.metadata_)?.trace_id === traceId
        );
        if (persistedAssistant) {
          const persisted = traceFromMessage(persistedAssistant);
          const finalTrace = persisted ? { ...persisted, statuses: liveTrace.statuses }
            : hasVisibleTraceSteps(liveTrace) ? liveTrace : durableTrace;
          executionTraceRef.current = {
            ...executionTraceRef.current,
            [persistedAssistant.id]: finalTrace
          };
          setExecutionTraces((current) => ({ ...current, [persistedAssistant.id]: finalTrace }));
        }
        windowedChat.replace(loadedMessages);
        setDocuments(loadedDocuments);
        void getTasks(conversationId).then((items) => { if (streamScope.current.isCurrent(version)) setTasks(items); }).catch(() => undefined);
      }).catch((error) => {
        if (streamScope.current.isCurrent(version)) setStatus(error instanceof Error ? error.message : "无法刷新对话");
      });
    }
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const text = input.trim();
    if (!text || isStreaming || cancellingApproval || !desk.catalog || desk.unavailable || isUploading || isCreatingSchedule || isCreatingTask) return;
    setFeedback(null);
    const run = streamScope.current.begin();
    streamStopped.current = false;
    followLatest.current = true;
    setShowJumpToLatest(false);

    const assistantMessageId = makeClientId("assistant");
    setInput("");
    setIsStreaming(true);
    setStatus("准备中");
    setCitations([]);
    const initialTrace = createExecutionTrace();
    executionTraceRef.current = { ...executionTraceRef.current, [assistantMessageId]: initialTrace };
    setExecutionTraces((current) => ({ ...current, [assistantMessageId]: initialTrace }));
    setMessages((current) => [
      ...current,
      { id: makeClientId("user"), role: "user", content: text },
      { id: assistantMessageId, role: "assistant", content: "" }
    ]);

    try {
      await streamChat(text, activeConversationId, (event) => handleRuntimeEvent(assistantMessageId, event, run.version), run.signal, desk.options);
    } catch (error) {
      if (!streamScope.current.isCurrent(run.version)) return;
      streamStopped.current = run.signal.aborted || visiblePreview.current === assistantMessageId;
      setMessages(current => current.map(item => item.id === assistantMessageId && item.metadata?.preview
        ? {...item, metadata: {...item.metadata, interrupted:true}} : item));
      const message = run.signal.aborted ? "生成已停止" : error instanceof Error ? displayLabel(error.message) : "请求失败";
      setStatus(message);
      setFeedback({message, prompt:text});
      void getConversations().then(items=>{
        if (streamScope.current.isCurrent(run.version)) setConversations(items);
      }).catch(() => undefined);
      if (!run.signal.aborted) setInput(draft => draft || text);
      updateExecutionTrace(assistantMessageId, (trace) => ({ ...trace, error: message }));
      if (run.signal.aborted) {
        setMessages(current => current.map(item => item.id === assistantMessageId && !item.content
          ? {...item, content: message} : item));
      }
    } finally {
      if (streamScope.current.isCurrent(run.version)) setIsStreaming(false);
    }
  }

  function handleComposerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (
      event.key !== "Enter" ||
      event.shiftKey ||
      event.ctrlKey ||
      event.altKey ||
      event.metaKey ||
      event.nativeEvent.isComposing
    ) {
      return;
    }
    event.preventDefault();
    if (!isStreaming && input.trim()) {
      event.currentTarget.form?.requestSubmit();
    }
  }

  async function handleUploadDocument(file: File | undefined) {
    if (!file || isUploading || isStreaming) return;
    setIsUploading(true);
    setUploadError("");
    setUploadStatus(`正在导入 ${file.name}…`);
    const current = currentThread();
    try {
      let conversationId = activeConversationId;
      if (!conversationId) {
        const conversation = await createConversation(`附件 · ${file.name}`.slice(0, 180), desk.options);
        if (!current()) return;
        conversationId = conversation.id;
        setConversations((current) => [conversation, ...current]);
        setActiveConversationId(conversation.id);
        windowedChat.replace();
        setCitations([]);
        setTasks([]);
        executionTraceRef.current = {};
        setExecutionTraces({});
        setConfirmationDecisions({});
      }
      const document = await uploadDocument(file, conversationId, desk.options.semantic);
      if (!current()) return;
      attachmentRevision.current++;
      setDocuments((current) => [document, ...current.filter(item => item.id !== document.id)]);
      setUploadStatus(`${document.title} 已就绪`);
      setStatus("附件已就绪");
    } catch (error) {
      if (!current()) return;
      setUploadError(error instanceof Error ? error.message : "附件上传失败");
    } finally {
      if (current()) {
        setIsUploading(false);
        if (fileInputRef.current) {
          fileInputRef.current.value = "";
        }
      }
    }
  }

  function renderExecutionTrace(message: DraftMessage) {
    const trace = executionTraces[message.id] ?? traceFromMessage(message);
    if (!trace || !hasVisibleTraceSteps(trace)) return null;
    return (
      <ExecutionTraceCard trace={trace} decisions={confirmationDecisions}
        active={isStreaming && message.id === messages.at(-1)?.id}
        busy={isStreaming || cancellingApproval}
        onConfirm={(tool, finish) => void handleConfirmTool(message.id, tool, finish)}
        onCancel={tool => void handleCancelTool(tool)}/>
    );
  }

  if (isCheckingAuth) {
    return (
      <main className="auth-screen">
        <div className="auth-panel">
          <div className="auth-brandmark"><Mark size={37}/>AgentDemo</div>
          <h1>个人记忆工作区</h1>
          <p className="muted auth-loading"><Loader2 className="spin" size={15} aria-hidden="true" /> 正在打开工作区…</p>
        </div>
      </main>
    );
  }

  if (bootstrapError) {
    return <main className="auth-screen"><div className="auth-panel">
      <h1>工作区暂不可用</h1>
      <p className="auth-lead">请确认 AgentDemo 服务已启动，然后重试。</p>
      <p className="auth-error" role="alert">{bootstrapError}</p>
      <button className="primary-action" onClick={() => setAuthRetry((value) => value + 1)}>重新连接</button>
    </div></main>;
  }

  if (authStatus.required && !hasAccess) {
    return (
      <main className="auth-screen">
        <form className="auth-panel" onSubmit={handleAccessSubmit}>
          <div className="auth-brandmark"><Mark size={37}/>AgentDemo</div>

          <h1>个人记忆工作区</h1>
          <p className="auth-lead">请输入项目访问令牌。</p>
          <label htmlFor="access-token">访问令牌</label>
          <input
            id="access-token"
            type="password"
            value={accessTokenInput}
            onChange={(event) => setAccessTokenInput(event.target.value)}
            autoComplete="current-password"
          />
          {accessError ? <p className="auth-error">{accessError}</p> : null}
          <button className="primary-action">
            <LogIn size={18} aria-hidden="true" />
            继续
          </button>
        </form>
      </main>
    );
  }

  if (!server && localAccount.gate) {
    return <LocalGate mode={localAccount.gate} unlock={localAccount.unlock} reconnect={reconnect}/>;
  }

  if (!currentUser) {
    return (
      <main className="auth-screen">
        <form className="auth-panel" onSubmit={handleAuthSubmit}>
          <div className="auth-brandmark"><Mark size={37}/>AgentDemo</div>
          <h1>{server ? "登录服务器工作区" : authMode === "login" ? "登录工作区" : "创建本地账户"}</h1>
          {server ? <ServerInfo /> : <p className="auth-lead">{onDevice() && registration
            ? authMode === "register" ? "账号和资料保存在这台电脑上，无需邮箱。"
              : "首次使用请先注册。已有本机账号可直接登录。"
            : "在对话中查找资料，接续上一次的工作。"}</p>}
          {registration && <div className="auth-tabs" role="group" aria-label="登录方式">
            <button
              className={authMode === "login" ? "auth-tab active" : "auth-tab"}
              type="button"
              aria-pressed={authMode === "login"}
              onClick={() => {
                setAuthMode("login");
                setAuthError("");
              }}
            >
              <LogIn size={16} aria-hidden="true" />
              登录
            </button>
            <button
              className={authMode === "register" ? "auth-tab active" : "auth-tab"}
              type="button"
              aria-pressed={authMode === "register"}
              onClick={() => {
                setAuthMode("register");
                setAuthError("");
              }}
            >
              <UserPlus size={16} aria-hidden="true" />
              注册
            </button>
          </div>}
          <label htmlFor="auth-username">用户名</label>
          <input
            id="auth-username"
            required
            placeholder={authMode === "login" ? "输入用户名" : "3 至 40 个字符"}
            pattern="[A-Za-z0-9_][A-Za-z0-9_.\-]{2,39}"
            title="请用英文字母、数字或下划线开头，其余可包含点和短横线"
            type="text"
            value={authUsername}
            onChange={(event) => setAuthUsername(event.target.value)}
            autoComplete="username"
            minLength={3}
            maxLength={40}
          />
          {authMode === "register" && <p className="muted">使用英文字母、数字或下划线，首字符之后还可使用点和短横线。</p>}
          <label htmlFor="auth-password">密码</label>
          <input
            id="auth-password"
            required
            placeholder="输入密码"
            type="password"
            value={authPassword}
            onChange={(event) => setAuthPassword(event.target.value)}
            autoComplete={authMode === "register" ? "new-password" : "current-password"}
            minLength={authMode === "register" ? 15 : 4}
            maxLength={128}
          />
          {authMode === "register" ? <p className="muted">密码至少需要 15 个字符，可使用长短语。</p> : null}
          {authError ? <p className="auth-error" role="alert">{authError}</p> : null}
          <button className="primary-action" disabled={isAuthenticating}>
            {authMode === "login" ? <LogIn size={18} aria-hidden="true" /> : <UserPlus size={18} aria-hidden="true" />}
            {isAuthenticating ? "正在验证…" : authMode === "login" ? "进入工作区" : "创建账户"}
          </button>
          {!server && onDevice() && <div className="auth-device">
            <span><CircleDot size={13} aria-hidden="true" />{inClient() ? "本机客户端" : "本机网页版"}</span>
            {inClient() ? <WebEntry /> : <span>与客户端共用资料</span>}
          </div>}
        </form>
      </main>
    );
  }

  return (
    <WorkspaceContext.Provider value={workspace}>
    <main className={isInspectorOpen ? "app-shell inspector-visible" : "app-shell"}>
      <a className="skip-link" href="#chat-input">跳至输入框</a>
      <aside ref={sidebarRef} className={isSidebarOpen ? "sidebar mobile-open" : "sidebar"} aria-label="对话"
        role={compactLayout && isSidebarOpen ? "dialog" : undefined}
        aria-modal={compactLayout && isSidebarOpen ? true : undefined}
        inert={Boolean(conversationToDelete) || (compactLayout && !isSidebarOpen)}>
        <div className="brand">
          <Mark size={32}/>
          <div><h1>AgentDemo</h1></div>
          <button
            className="icon-button sidebar-close"
            type="button"
            aria-label="收起导航"
            title="关闭导航"
            onClick={() => setIsSidebarOpen(false)}
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>
        <button ref={newChatButton} className="primary-action new-chat-action" onClick={handleNewConversation}>
          <MessageSquarePlus size={18} aria-hidden="true" />新对话
        </button>
        <div className="sidebar-body">
          <ChatDrafts items={drafts.fresh}
            discard={number => {
              drafts.discard(number);
              newChatButton.current?.focus();
            }}
            resume={draft => {
              compose(draft.options, draft.text);
              drafts.edit(draft.number);
              desk.notify("已恢复草稿，尚未发送");
            }}
          />
          <WorkspaceNav/>
          <div className="sidebar-section-heading">
            <span>最近对话</span>
            <button className="icon-button" aria-label="查找最近对话" onClick={() => desk.open({ type: "search" })}><Search size={15}/></button>
          </div>
        <nav className="conversation-list" aria-label="最近对话">
          {filteredConversations.length === 0 ? (
            <p className="sidebar-empty">还没有对话记录</p>
          ) : filteredConversations.map((conversation) => (
            <div
              className={desk.page === "chat" && conversation.id === activeConversationId ? "conversation active" : "conversation"}
              key={conversation.id}
            >
              <button className="conversation-select" title={conversation.title}
                aria-current={desk.page === "chat" && conversation.id === activeConversationId ? "page" : undefined}
                onClick={() => handleSelectConversation(conversation.id)}>
                <MessageSquare size={16} aria-hidden="true" />
                <span>{conversation.title}</span>
              </button>
              <button
                className="conversation-delete"
                type="button"
                aria-label={`删除 ${conversation.title}`}
                title="删除对话"
                onClick={() => { setDeleteError(""); setConversationToDelete(conversation); }}
                disabled={isStreaming}
              >
                <Trash2 size={16} aria-hidden="true" />
              </button>
            </div>
          ))}
        </nav>
        </div>
        {logoutError && <p className="inline-error" role="alert">{logoutError}</p>}
        <div className="sidebar-footer">
          <button className="user-chip" title="工作区设置" onClick={() => navigate("settings")}>
            <span className="initial">{currentUser.username.slice(0, 1).toUpperCase()}</span>
            <strong>{currentUser.username}</strong><Settings2 size={16}/>
          </button>
          <button className="icon-button" aria-label="切换主题" title="切换主题" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
            {theme === "dark" ? <Sun size={17}/> : <Moon size={17}/>}
          </button>
          {identity?.protected && (
            <button className="icon-button" title="立即锁定" aria-label="立即锁定" disabled={identity.busy}
              onClick={() => void identity.lock().catch((error) => desk.notify(error.message || "锁定失败，请重试。"))}>
              <LockKeyhole size={17}/>
            </button>
          )}
          {!identity && <button className="icon-button" title="退出登录" aria-label="退出登录" onClick={handleLogout} disabled={isLoggingOut}><LogOut size={17}/></button>}
        </div>
      </aside>

      {desk.page !== "chat" ? <WorkspacePage showMenu={() => setIsSidebarOpen(true)} compact={compactLayout && isSidebarOpen}/> :
      <section className="workspace" aria-label="聊天工作区"
        inert={Boolean(conversationToDelete)}>
        <header className="topbar" inert={compactLayout && (isSidebarOpen || isInspectorOpen)}>
          <button
            className="icon-button mobile-menu-button"
            type="button"
            aria-label="打开导航"
            title="打开导航"
            onClick={() => {
              setIsInspectorOpen(false);
              setIsSidebarOpen(true);
            }}
          >
            <Menu size={20} aria-hidden="true" />
          </button>
          <div className="conversation-heading">
            {isEditingTitle ? (
              <form className="title-editor" onSubmit={handleSaveTitle}>
                <input
                  aria-label="对话标题"
                  value={titleDraft}
                  disabled={isSavingTitle}
                  onChange={(event) => setTitleDraft(event.target.value)}
                  maxLength={200}
                  autoFocus
                />
                <button disabled={isSavingTitle || !titleDraft.trim()} className="icon-button" aria-label="保存标题" title="保存标题">
                  <Check size={18} aria-hidden="true" />
                </button>
                <button
                  className="icon-button"
                  type="button"
                  aria-label="取消编辑"
                  title="取消编辑"
                  disabled={isSavingTitle}
                  onClick={handleCancelTitleEdit}
                >
                  <X size={18} aria-hidden="true" />
                </button>
              </form>
            ) : (
              <div className="title-row">
                <h2>{!activeConversation || activeConversation.title === "New conversation" ? "新对话" : activeConversation.title}</h2>
                {activeConversation ? (
                  <button
                    className="icon-button"
                    type="button"
                    aria-label="编辑标题"
                    title="编辑标题"
                    onClick={() => {
                      setTitleDraft(activeConversation.title);
                      setIsEditingTitle(true);
                    }}
                  >
                    <Edit2 size={18} aria-hidden="true" />
                  </button>
                ) : null}
              </div>
            )}
          </div>
          <div className="topbar-actions">
            <RemoteShortcut/>
            {!server && <WebEntry compact chat={activeConversationId} />}
            <button className="icon-button app-shortcut" title="常用应用" aria-label="打开常用应用" onClick={() => navigate("workflows")}>
              <Sparkles size={17}/>应用
            </button>
            <button
              className="icon-button mobile-inspector-button"
              type="button"
              aria-label={isInspectorOpen ? "收起运行详情" : "打开运行详情"}
              title="查看运行详情、资料来源和工具"
              aria-expanded={isInspectorOpen}
              onClick={() => {
                setIsSidebarOpen(false);
                setIsInspectorOpen((current) => !current);
              }}
            >
              <Settings2 size={18} aria-hidden="true" />
              <span className="runtime-button-label">运行详情</span>
            </button>
            {!isStreaming && pendingReviews.length > 0 ?
              <button className="review-jump" type="button" onClick={goToReview}
                aria-label={`定位待确认操作，共 ${pendingReviews.length} 项`} title="定位待确认操作，多项时可依次查看">
                <ShieldCheck size={16} aria-hidden="true"/><span>待确认</span>{pendingReviews.length}
              </button>
              : <div className={isStreaming ? "runtime-state working" : "runtime-state"} aria-live="polite">
              {isStreaming ? <Loader2 className="spin" size={16} aria-hidden="true" /> : <CircleDot size={16} />}
              {status}
            </div>}
          </div>
        </header>

        <div className="content-grid">
          <section className={`chat-panel${messages.length ? "" : " is-new"}${messages.some(m => Array.isArray(m.metadata?.answers) && m.metadata.answers.length > 1) ? " comparing" : ""}`} aria-label="对话消息" inert={compactLayout && (isSidebarOpen || isInspectorOpen)}>
            <div className="message-list" ref={messageListRef} onScroll={(event) => {
              const list = event.currentTarget;
              const nearEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 80;
              followLatest.current = nearEnd;
              setShowJumpToLatest(!nearEnd);
            }}>
              {windowedChat.offset>0 && activeConversationId && <div className="earlier-load">
                <button type="button" className="filter-chip" disabled={windowedChat.loading || isStreaming}
                  onClick={() => void windowedChat.loadEarlier(activeConversationId)}>
                  {windowedChat.loading ? "正在读取…" : `加载更早消息 · 还有 ${windowedChat.offset} 条`}
                </button>
                {windowedChat.error && <span role="alert" className="inline-error">{windowedChat.error}</span>}
              </div>}
              {messages.length === 0 ? (
                <div className="empty-state">
                  <div className="welcome-mark"><Mark size={46}/></div>
                  <h3>{desk.options.scope.mode === "none" ? "开始一次独立提问" :
                    desk.options.scope.mode === "items" ? "想从所选资料中了解什么？" :
                    desk.options.scope.mode === "spaces" ? "想了解项目的哪一部分？" :
                    desk.local ? "想记住或找回什么？" : "今天想聊点什么？"}</h3>
                  {desk.local && desk.options.scope.mode === "universal" &&
                    <p className="local-hint">{desk.preferences.memory_enabled === false ? `导入资料后，可在${server ? "服务器" : "本机"}查找原文。` : "告诉我一项决定，或导入资料。下次换个说法也能找回。"}</p>}
                  <SelectedSources/>
                </div>
              ) : (
                messages.filter(m => !receipts.has(m.id)).map((message) => (
                  <Fragment key={message.id}>
                    <article className={`message ${message.role}`}>
                      <div className="message-header">
                        <span className="message-avatar" aria-hidden="true">
                          {message.role === "assistant" ? <Mark size={24} /> : <UserIcon size={15} />}
                        </span>
                        <div className="message-role">{message.role === "assistant" ? "AgentDemo" : "你"}</div>
                      </div>
                      {message.role === "assistant" ? renderExecutionTrace(message) : null}
                      {message.content || message.metadata?.preview === true ? message.role === "assistant"
                        ? <AnswerBody message={message} conversation={activeConversationId} busy={isStreaming}/>
                        : <UserMessage message={message} busy={isStreaming}/> : null}
                    </article>
                    {message.metadata?.last_imported === true && (
                      <div className="history-break"><MessageSquare size={14} />以上为带入的对话记录</div>
                    )}
                  </Fragment>
                ))
              )}
              {windowedChat.pending.map(message => (
                <article className="message assistant earlier-approval" key={message.id}>
                  <strong>早期消息有待确认的操作</strong>
                  <p>{approvalMessage(message.id, messages, earlierTools)}</p>
                  {renderExecutionTrace(message)}
                </article>
              ))}
            </div>
            {showJumpToLatest && <div className="jump-anchor"><button className="jump-latest" type="button" onClick={() => {
              followLatest.current = true;
              if (messageListRef.current) messageListRef.current.scrollTop = messageListRef.current.scrollHeight;
              setShowJumpToLatest(false);
            }}><ArrowDown size={16} /> 回到底部</button></div>}
            {isStreaming && <div className="stream-status" role="status"><Loader2 className="spin" size={14} />{status}</div>}
            {feedback && <div className="chat-feedback" role="alert">
              <span>{feedback.message}</span>
              {feedback.prompt && feedback.prompt !== input.trim() && <button type="button" className="text-link"
                onClick={()=>{setInput(draft => draft ? draft+"\n"+feedback.prompt : feedback.prompt!); setFeedback(null); textareaRef.current?.focus();}}>
                {input.trim() ? "追加原提问" : "恢复提问"}
              </button>}
              <button className="icon-button" aria-label="关闭提示" onClick={()=>setFeedback(null)}><X size={15}/></button>
            </div>}
            <form className="composer" onSubmit={handleSubmit}>
              <label className="sr-only" htmlFor="chat-input">输入消息</label>
              <div className="composer-input-shell">
                <textarea
                  ref={textareaRef}
                  id="chat-input"
                  value={input}
                  onChange={(event) => setInput(event.target.value)}
                  onKeyDown={handleComposerKeyDown}
                  placeholder={desk.local ? (desk.preferences.memory_enabled !== false && ["spaces", "universal"].includes(desk.options.scope.mode) && desk.options.scope.space_ids.length <= 1 && desk.options.scope.edition === "current" ? "记录一项决定，或提问查找原文…" : "输入问题，查找资料原文…") : "输入问题，或从资料中寻找答案…"}
                  rows={2}
                />
              </div>
              <ScheduleComposer
                open={isScheduleComposerOpen}
                disabled={isStreaming || !input.trim() || !desk.catalog || desk.unavailable || isUploading}
                isCreating={isCreatingSchedule}
                error={scheduleError}
                onClose={() => setIsScheduleComposerOpen(false)}
                onCreate={handleCreateSchedule}
              />
              <div className="composer-toolbar">
                <input ref={fileInputRef} id="document-upload" type="file" hidden disabled={isUploading || isStreaming}
                  accept=".txt,.md,.pdf,.docx,text/plain,text/markdown,application/pdf"
                  onChange={(event) => handleUploadDocument(event.target.files?.[0])}/>
                <ChatControls conversation={activeConversationId} bound={!!messages.length || !!activeConversation?.memory_scope}
                  busy={cancellingApproval || isStreaming || isUploading || isCreatingSchedule || isCreatingTask} canTask={!isCreatingTask && !!input.trim() && !!desk.catalog && !desk.unavailable}
                  attach={() => fileInputRef.current?.click()} schedule={() => setIsScheduleComposerOpen(current => !current)}
                  background={() => void handleCreateBackgroundTask()}/>
                <div className="composer-actions">
                  {isStreaming ? <button className="send-button stop-button" type="button" aria-label="停止生成"
                    title="停止生成" onClick={() => streamScope.current.stop()}><Square size={17} fill="currentColor" /></button>
                    : <button className="send-button" aria-label="发送消息" title="发送消息" disabled={cancellingApproval || isCreatingTask || isCreatingSchedule || isUploading || !input.trim() || !desk.catalog || desk.unavailable}>
                      <ArrowUp size={21} aria-hidden="true" />
                    </button>}
                </div>
              </div>
              <div className="composer-footer">
                {isUploading ? <span role="status">{uploadStatus}</span> : <RoutingHint/>}
                {(documents.length > 0 || citations.length > 0) && <button className="text-link" type="button" onClick={() => {
                  setInspectorTab("context"); setIsInspectorOpen(true); setIsSidebarOpen(false);
                }}>来源{documents.length ? ` · ${documents.length} 份附件` : ""}<BookOpen size={14} /></button>}
              </div>
              {uploadError ? <p className="inline-error" role="alert">{uploadError}</p> : null}
            </form>
            {!messages.length && <QuickStart/>}
            {!messages.length && !conversations.length && identity && !identity.linked && (
              <button className="text-link restore-account" onClick={() => navigate("settings")}>
                已有账号？关联原有资料
              </button>
            )}
          </section>

          <aside ref={inspectorRef} className={isInspectorOpen ? "inspector mobile-open" : "inspector"} aria-label="运行详情"
            role={compactLayout && isInspectorOpen ? "dialog" : undefined}
            aria-modal={compactLayout && isInspectorOpen ? true : undefined}
            inert={!isInspectorOpen || Boolean(conversationToDelete)}>
            <div className="inspector-header">
              <div>
                <h2>运行详情</h2>
              </div>
              <button
                className="icon-button inspector-close"
                type="button"
                aria-label="收起运行详情"
                title="收起运行详情"
                onClick={() => setIsInspectorOpen(false)}
              >
                <X size={18} aria-hidden="true" />
              </button>
            </div>
            <div className="inspector-overview" aria-label="运行概况">
              <div><span>状态</span><strong>{isStreaming ? "执行中" : "就绪"}</strong></div>
              <div><span>任务</span><strong>{tasks.length}</strong></div>
              <div><span>工具</span><strong>{tools.length}</strong></div>
            </div>
            <div className="inspector-tabs" role="group" aria-label="运行视图">
              <button
                className={inspectorTab === "activity" ? "active" : ""}
                type="button"
                aria-pressed={inspectorTab === "activity"}
                onClick={() => setInspectorTab("activity")}
              >
                <Activity size={16} aria-hidden="true" /> 活动
              </button>
              <button
                className={inspectorTab === "context" ? "active" : ""}
                type="button"
                aria-pressed={inspectorTab === "context"}
                onClick={() => setInspectorTab("context")}
              >
                <BookOpen size={16} aria-hidden="true" /> 来源
              </button>
              <button
                className={inspectorTab === "tools" ? "active" : ""}
                type="button"
                aria-pressed={inspectorTab === "tools"}
                onClick={() => setInspectorTab("tools")}
              >
                <Wrench size={16} aria-hidden="true" /> 工具
              </button>
            </div>
            <section hidden={inspectorTab !== "activity"}>
              <div className="section-title">
                <CalendarClock size={18} aria-hidden="true" />
                <h3>定时计划</h3>
              </div>
              <ScheduleList
                schedules={schedules}
                error={scheduleError}
                isLoading={isLoadingSchedules}
                updatingIds={updatingScheduleIds}
                onToggle={(schedule) => void handleToggleSchedule(schedule)}
                onDelete={(schedule) => void handleToggleSchedule(schedule, true)}
                onRunNow={(schedule) => void handleRunScheduleNow(schedule)}
              />
            </section>
            <section hidden={inspectorTab !== "activity"}>
              <div className="section-title">
                <ClipboardList size={18} aria-hidden="true" />
                <h3>任务</h3>
              </div>
              <TaskList
                tasks={tasks}
                error={taskError}
                isLoading={isLoadingTasks}
                cancellingTaskIds={cancellingTaskIds}
                onCancel={(taskId) => void handleCancelTask(taskId)}
              />
            </section>
            <section hidden={inspectorTab !== "context"}>
              <div className="section-title">
                <FileUp size={18} aria-hidden="true" />
                <h3>对话附件</h3>
              </div>
              <div className="stack-list">
                {documents.length === 0 ? (
                  <p className="muted">这里显示仅附到本对话的文件。资料库文档在回答的引用中查看。</p>
                ) : (
                  documents.map((document) => (
                    <DocumentCard key={document.id} document={document}
                      onRead={() => {
                        if (!activeConversationId) return;
                        if (compactLayout) setIsInspectorOpen(false);
                        desk.open({type:"attachment", id:document.id, conversationId:activeConversationId});
                      }}
                      embeddingHost={desk.local ? null : desk.catalog?.embedding_host} onUpdated={(updated) =>
                      setDocuments((current) => current.map((item) => item.id === updated.id ? updated : item))
                    } />
                  ))
                )}
              </div>
            </section>

            {isInspectorOpen && inspectorTab === "tools" && (
              <ToolCatalog tools={tools} onTools={setTools} server={server} />
            )}

            <section hidden={inspectorTab !== "tools"}>
              <div className="section-title">
                <Settings2 size={18} aria-hidden="true" />
                <h3>工具历史</h3>
              </div>
              <div className="stack-list">
                {toolHistory.length === 0 ? (
                  <p className="muted">本对话暂无工具调用。</p>
                ) : (
                  toolHistory.map((tool, index) => (
                    <div className="mini-card tool-history-card" key={`${tool.id}-${index}`}>
                      <div className="history-card-title">
                        <strong>{tool.tool_name}</strong>
                        <span className={`status-pill ${tool.status}`}>{isPending(tool)
                          ? tool.approval_id ? "待确认" : isStreaming ? "正在保存审批请求" : "缺少审批编号"
                          : displayLabel(tool.status)}</span>
                      </div>
                      <div className="provider-row">
                        <span className="provider-pill">{providerLabel(tool.provider, tool.tool_name)}</span>
                        {tool.server_name ? <span>{tool.server_name}</span> : null}
                      </div>
                      <span>{formatDuration(tool.duration_ms)}</span>
                      <pre>{compactSummary(tool.arguments)}</pre>
                      {tool.output_summary ? <p>{displayLabel(compactToolSummary(tool.output_summary))}</p> : null}
                      {tool.error ? <p className="inline-error">{displayLabel(tool.error)}</p> : null}
                    </div>
                  ))
                )}
              </div>
            </section>

            <section hidden={inspectorTab !== "context"}>
              <div className="section-title">
                <BookOpen size={18} aria-hidden="true" />
                <h3>最近引用</h3>
              </div>
              <div className="stack-list">
                {citations.length === 0 ? (
                  <p className="muted">最近的回答未引用资料。</p>
                ) : (
                  citations.map((citation, i) => (
                    <div className="mini-card" key={`${citation.document_id}-${citation.chunk_index}-${citation.source_number ?? i + 1}`}>
                      <strong>{citation.title}</strong>
                      <span>第 {citation.chunk_index + 1} 段 · {graphCitations.get(citation) ?? retrievalLabel(citation)}</span>
                      {citation.metadata?.selection_method === "mmr" && <span>多样性筛选 · MMR</span>}
                      {citation.metadata?.reranker && <span>重排 · {citation.metadata.reranker}</span>}
                      {citation.metadata?.rerank_status === "fallback" && <span>重排服务不可用，已在{server ? "服务器" : "本机"}排序</span>}
                      {citation.metadata?.retrieval_context && <span>{citation.metadata.retrieval_context}</span>}
                      {citation.source_uri && <span>{citation.source_uri}</span>}
                      {citation.metadata?.start_char != null && citation.metadata.end_char != null && (
                        <span>原文位置 {citation.metadata.start_char + 1}–{citation.metadata.end_char}</span>
                      )}
                      <p>{citation.content}</p>
                    </div>
                  ))
                )}
              </div>
            </section>

            <section hidden={inspectorTab !== "tools"}>
              <div className="section-title">
                <Settings2 size={18} aria-hidden="true" />
                <h3>运行环境</h3>
              </div>
              <dl className="runtime-list">
                <div>
                  <dt>执行图</dt>
                  <dd>检索、规划、生成</dd>
                </div>
                <div>
                  <dt>任务</dt>
                  <dd>持久化后台队列</dd>
                </div>
                <div>
                  <dt>数据存储</dt>
                  <dd>PostgreSQL + pgvector</dd>
                </div>
              </dl>
            </section>
          </aside>
        </div>
      </section>}
      {isSidebarOpen || isInspectorOpen ? (
        <button
          className="mobile-scrim"
          type="button"
          aria-label="收起面板"
          onClick={() => {
            setIsSidebarOpen(false);
            setIsInspectorOpen(false);
          }}
        />
      ) : null}
      {conversationToDelete ? (
        <div className="confirm-backdrop" role="presentation">
          <div ref={deleteDialogRef}
            className="confirm-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-conversation-title"
          >
            <h3 id="delete-conversation-title">确定删除这条对话？</h3>
            <p>将同时删除「{conversationToDelete.title}」的消息、附件、片段和定时计划，并停止关联任务。独立副本和运行审计会保留。</p>
            {deleteError && <p className="inline-error" role="alert">{deleteError}</p>}
            <div className="confirm-actions">
              <button className="icon-button text-button" disabled={isDeleting} onClick={() => setConversationToDelete(null)}>
                取消
              </button>
              <button className="danger-action" disabled={isDeleting} onClick={handleDeleteConversation}>
                <Trash2 size={16} aria-hidden="true" />
                确认删除
              </button>
            </div>
          </div>
        </div>
      ) : null}
      {sync.offline && !desk.sheet && !conversationToDelete && (
        <div className="local-reconnect" role="status">
          {server ? "正在重新连接服务器工作区，请检查网络连接。" : "正在重新连接本机工作区，请确认 AgentDemo 已打开。"}
          <button type="button" onClick={sync.retry}>立即重试</button>
        </div>
      )}
      <Sheets/>
    </main>
    </WorkspaceContext.Provider>
  );
}
