"use client";

import {
  type FormEvent,
  type KeyboardEvent,
  type ReactNode,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import {
  ApiError,
  type Conversation,
  type ConversationMessage,
  createConversation,
  deleteConversation,
  getHealth,
  listConversations,
  listMessages,
  renameConversation,
  sendMessage,
  sendVoiceMessage,
  listTasks,
  createTask,
  completeTask,
  deleteTask,
  getConfiguredTimezone,
  updateTask,
  listReminders,
  listDueReminders,
  cancelReminder,
  claimReminderDelivery,
  finalizeReminderDelivery,
  releaseReminderDelivery,
  createReminder,
  updateReminder,
  getDailyBriefing,
  getDesktopStatus,
  stopDesktopControl,
  type AssistantTask,
  type AssistantReminder,
  type DailyBriefing,
} from "@/lib/api";
import { formatUtcForZone, zonedDateTimeToUtc } from "@/lib/timezone";
import {
  notificationPermissionStatus,
  runReminderPollingCycle,
  withReminderLock,
} from "@/lib/reminder_delivery";

type ConnectionState = "checking" | "online" | "offline";

function Icon({
  name,
  size = 18,
}: {
  name: "plus" | "chat" | "edit" | "trash" | "send" | "menu" | "close" | "mic";
  size?: number;
}) {
  const paths = {
    plus: <path d="M12 5v14M5 12h14" />,
    chat: (
      <path d="M20 11.5a7.5 7.5 0 0 1-7.5 7.5H6l-3 2v-5.5A7.5 7.5 0 1 1 20 11.5Z" />
    ),
    edit: (
      <>
        <path d="m14.5 6.5 3 3M4 20l4.2-.8L19 8.4a2.1 2.1 0 0 0-3-3L5.2 16.2 4 20Z" />
      </>
    ),
    trash: (
      <>
        <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" />
      </>
    ),
    send: <path d="m21 3-7.2 18-3.4-7.4L3 10.2 21 3Zm-10.6 10.6L21 3" />,
    menu: <path d="M4 6h16M4 12h16M4 18h16" />,
    close: <path d="m6 6 12 12M18 6 6 18" />,
    mic: (
      <>
        <rect x="9" y="3" width="6" height="12" rx="3" />
        <path d="M5 11a7 7 0 0 0 14 0M12 18v3M8 21h8" />
      </>
    ),
  } satisfies Record<typeof name, ReactNode>;

  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {paths[name]}
    </svg>
  );
}

function getErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return "Something went wrong. Please try again.";
}

function formatTime(value: string): string {
  return new Intl.DateTimeFormat(undefined, {
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(value));
}

function encodeWav(samples: Float32Array, sampleRate: number): Blob {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);
  const writeString = (offset: number, value: string) => {
    for (let index = 0; index < value.length; index += 1) {
      view.setUint8(offset + index, value.charCodeAt(index));
    }
  };

  writeString(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  writeString(8, "WAVE");
  writeString(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeString(36, "data");
  view.setUint32(40, samples.length * 2, true);

  let offset = 44;
  for (const sample of samples) {
    const clamped = Math.max(-1, Math.min(1, sample));
    view.setInt16(
      offset,
      clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff,
      true,
    );
    offset += 2;
  }
  return new Blob([buffer], { type: "audio/wav" });
}

async function convertRecordingTo16kWav(blob: Blob): Promise<Blob> {
  const audioContext = new AudioContext();
  try {
    const decoded = await audioContext.decodeAudioData(await blob.arrayBuffer());
    const targetLength = Math.max(
      1,
      Math.ceil(decoded.duration * 16000),
    );
    const offlineContext = new OfflineAudioContext(
      1,
      targetLength,
      16000,
    );
    const resampledBuffer = offlineContext.createBuffer(
      1,
      decoded.length,
      decoded.sampleRate,
    );
    const sourceSamples = resampledBuffer.getChannelData(0);
    const channels = Array.from(
      { length: decoded.numberOfChannels },
      (_, channel) => decoded.getChannelData(channel),
    );
    for (let index = 0; index < decoded.length; index += 1) {
      let mixed = 0;
      for (const channel of channels) {
        mixed += channel[index] ?? 0;
      }
      sourceSamples[index] = mixed / channels.length;
    }
    const source = offlineContext.createBufferSource();
    source.buffer = resampledBuffer;
    source.connect(offlineContext.destination);
    source.start();
    const rendered = await offlineContext.startRendering();
    return encodeWav(rendered.getChannelData(0), 16000);
  } finally {
    await audioContext.close();
  }
}

export default function AssistantWorkspace() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<number | null>(
    null,
  );
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [connectionState, setConnectionState] =
    useState<ConnectionState>("checking");
  const [isStarting, setIsStarting] = useState(true);
  const [isLoadingMessages, setIsLoadingMessages] = useState(false);
  const [isSending, setIsSending] = useState(false);
  const [isCreating, setIsCreating] = useState(false);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [busyConversationId, setBusyConversationId] = useState<number | null>(
    null,
  );
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [isRecordingVoice, setIsRecordingVoice] = useState(false);
  const [tasks, setTasks] = useState<AssistantTask[]>([]);
  const [showTasks, setShowTasks] = useState(false);
  const [taskFilter, setTaskFilter] = useState<
    "all" | "pending" | "completed"
  >("all");
  const [isTaskBusy, setIsTaskBusy] = useState(false);
  const [irruTimezone, setIrruTimezone] = useState("Asia/Kathmandu");
  const [editingTaskId, setEditingTaskId] = useState<number | null>(null);
  const [editingTaskDraft, setEditingTaskDraft] = useState<{
    title: string;
    description: string;
    priority: AssistantTask["priority"];
    status: AssistantTask["status"];
    dueAt: string;
  } | null>(null);
  const [showReminders, setShowReminders] = useState(false);
  const [reminders, setReminders] = useState<AssistantReminder[]>([]);
  const [reminderFilter, setReminderFilter] = useState<
    "upcoming" | "due" | "delivered"
  >("upcoming");
  const [showBriefing, setShowBriefing] = useState(false);
  const [briefing, setBriefing] = useState<DailyBriefing | null>(null);
  const [briefingLoading, setBriefingLoading] = useState(false);
  const [briefingError, setBriefingError] = useState<string | null>(null);
  const [isOffline, setIsOffline] = useState(false);
  const [desktopActive, setDesktopActive] = useState(false);
  const [notificationStatus, setNotificationStatus] =
    useState("unsupported");
  const reminderPollInProgressRef = useRef(false);

  const activeConversationRef = useRef<number | null>(null);
  const workspaceRequestRef = useRef(0);
  const messageRequestRef = useRef(0);
  const sendLockRef = useRef(false);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const voiceChunksRef = useRef<Blob[]>([]);
  const voiceStreamRef = useRef<MediaStream | null>(null);

  const setActiveConversation = useCallback((conversationId: number | null) => {
    if (activeConversationRef.current !== conversationId) {
      setMessages([]);
      setIsLoadingMessages(false);
      messageRequestRef.current += 1;
    }
    activeConversationRef.current = conversationId;
    setActiveConversationId(conversationId);
    setError(null);
    setMobileSidebarOpen(false);
  }, []);

  const refreshConversations = useCallback(async () => {
    setIsRefreshing(true);
    try {
      const nextConversations = await listConversations();
      setConversations(nextConversations);
      setConnectionState("online");
      return nextConversations;
    } catch (requestError) {
      setConnectionState("offline");
      setError(getErrorMessage(requestError));
      return null;
    } finally {
      setIsRefreshing(false);
    }
  }, []);

  const loadMessages = useCallback(async (conversationId: number) => {
    const requestNumber = ++messageRequestRef.current;
    setIsLoadingMessages(true);
    try {
      const nextMessages = await listMessages(conversationId);
      if (
        requestNumber === messageRequestRef.current &&
        activeConversationRef.current === conversationId
      ) {
        setMessages(nextMessages);
        setError(null);
      }
      return nextMessages;
    } catch (requestError) {
      if (
        requestNumber === messageRequestRef.current &&
        activeConversationRef.current === conversationId
      ) {
        setError(getErrorMessage(requestError));
      }
      return null;
    } finally {
      if (
        requestNumber === messageRequestRef.current &&
        activeConversationRef.current === conversationId
      ) {
        setIsLoadingMessages(false);
      }
    }
  }, []);

  const initializeWorkspace = useCallback(async () => {
    const requestNumber = ++workspaceRequestRef.current;
    try {
      await getHealth();
      if (requestNumber !== workspaceRequestRef.current) {
        return;
      }
      setConnectionState("online");
      const initialConversations = await listConversations();
      if (requestNumber !== workspaceRequestRef.current) {
        return;
      }
      setConversations(initialConversations);
      const firstConversation = initialConversations[0];
      setActiveConversation(firstConversation?.id ?? null);
    } catch (requestError) {
      if (requestNumber !== workspaceRequestRef.current) {
        return;
      }
      setConnectionState("offline");
      setError(getErrorMessage(requestError));
    } finally {
      if (requestNumber === workspaceRequestRef.current) {
        setIsStarting(false);
      }
    }
  }, [setActiveConversation]);

  useEffect(() => {
    let isCurrent = true;
    queueMicrotask(() => {
      if (isCurrent) {
        void initializeWorkspace();
      }
    });
    return () => {
      isCurrent = false;
      workspaceRequestRef.current += 1;
    };
  }, [initializeWorkspace]);

  useEffect(() => {
    let isCurrent = true;
    void getConfiguredTimezone()
      .then((timezone) => {
        if (isCurrent) setIrruTimezone(timezone);
      })
      .catch(() => {
        // Keep the backend default while the API is unavailable.
      });
    return () => {
      isCurrent = false;
    };
  }, []);

  useEffect(() => {
    if (!("serviceWorker" in navigator)) return;
    void (async () => {
      try {
        const registration = await navigator.serviceWorker.register("/sw.js");
        await navigator.serviceWorker.ready;
        const apiBase = (
          process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000"
        ).replace(/\/+$/, "");
        navigator.serviceWorker.controller?.postMessage({
          type: "IRRU_CONFIG",
          apiBase,
        });
        registration.active?.postMessage({ type: "IRRU_CONFIG", apiBase });

        const periodicSync = (
          registration as ServiceWorkerRegistration & {
            periodicSync?: {
              register(tag: string, options: { minInterval: number }): Promise<void>;
            };
          }
        ).periodicSync;
        if (periodicSync) {
          await periodicSync.register("irru-reminder-poll", {
            minInterval: 15 * 60 * 1000,
          }).catch(() => undefined);
        }

        const syncManager = (
          registration as ServiceWorkerRegistration & {
            sync?: {
              register(tag: string): Promise<void>;
            };
          }
        ).sync;
        if (syncManager) {
          await syncManager.register("irru-reminder-poll").catch(() => undefined);
        }
      } catch {
        // Service-worker delivery is an optional enhancement.
      }
    })();
  }, []);

  useEffect(() => {
    const updateOffline = () => setIsOffline(!navigator.onLine);
    updateOffline();
    window.addEventListener("online", updateOffline);
    window.addEventListener("offline", updateOffline);
    return () => {
      window.removeEventListener("online", updateOffline);
      window.removeEventListener("offline", updateOffline);
    };
  }, []);

  useEffect(() => {
    let isCurrent = true;
    const refreshDesktopStatus = () => {
      void getDesktopStatus()
        .then((status) => {
          if (isCurrent) setDesktopActive(status.active);
        })
        .catch(() => {
          if (isCurrent) setDesktopActive(false);
        });
    };
    refreshDesktopStatus();
    const interval = window.setInterval(refreshDesktopStatus, 2000);
    return () => {
      isCurrent = false;
      window.clearInterval(interval);
    };
  }, []);

  useEffect(() => {
    if (activeConversationId === null) {
      messageRequestRef.current += 1;
      return;
    }
    let isCurrent = true;
    queueMicrotask(() => {
      if (isCurrent) {
        void loadMessages(activeConversationId);
      }
    });
    return () => {
      isCurrent = false;
      messageRequestRef.current += 1;
    };
  }, [activeConversationId, loadMessages]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isLoadingMessages]);

  const refreshTasks = useCallback(async () => {
    try {
      setTasks(
        await listTasks(
          taskFilter === "all" ? undefined : taskFilter,
        ),
      );
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    }
  }, [taskFilter]);

  useEffect(() => {
    if (showTasks) {
      queueMicrotask(() => {
        void refreshTasks();
      });
    }
  }, [showTasks, refreshTasks]);

  const refreshReminders = useCallback(async () => {
    try {
      if (reminderFilter === "due") {
        setReminders(await listDueReminders());
      } else if (reminderFilter === "delivered") {
        setReminders(await listReminders("delivered"));
      } else {
        setReminders(await listReminders("pending"));
      }
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    }
  }, [reminderFilter]);

  useEffect(() => {
    if (!showReminders) return;
    queueMicrotask(() => {
      void refreshReminders();
    });
  }, [showReminders, refreshReminders]);

  const refreshBriefing = useCallback(async () => {
    setBriefingLoading(true);
    setBriefingError(null);
    setBriefing(null);
    try {
      setBriefing(await getDailyBriefing());
    } catch (requestError) {
      setBriefingError(getErrorMessage(requestError));
    } finally {
      setBriefingLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!showBriefing) return;
    queueMicrotask(() => {
      void refreshBriefing();
    });
  }, [showBriefing, refreshBriefing]);

  useEffect(() => {
    const notificationApi =
      typeof window.Notification === "function" ? window.Notification : undefined;
    queueMicrotask(() => {
      setNotificationStatus(
        notificationPermissionStatus(
          notificationApi
            ? { permission: notificationApi.permission, Notification: notificationApi }
            : undefined,
        ),
      );
    });

    const pollDue = async () => {
      if (reminderPollInProgressRef.current) return;
      reminderPollInProgressRef.current = true;
      const status = notificationPermissionStatus(
        notificationApi
          ? { permission: notificationApi.permission, Notification: notificationApi }
          : undefined,
      );
      queueMicrotask(() => setNotificationStatus(status));
      if (status !== "granted") {
        reminderPollInProgressRef.current = false;
        return;
      }
      try {
        const due = await listDueReminders();
        await runReminderPollingCycle({
          due,
          notificationApi: notificationApi
            ? {
                permission: notificationApi.permission,
                Notification: notificationApi,
              }
            : undefined,
          withLock: (key, callback) =>
            withReminderLock(window, key, callback),
          claim: claimReminderDelivery,
          finalize: finalizeReminderDelivery,
          release: releaseReminderDelivery,
        });
        await refreshReminders();
      } catch (requestError) {
        setError(getErrorMessage(requestError));
      } finally {
        reminderPollInProgressRef.current = false;
      }
    };
    queueMicrotask(() => {
      void pollDue();
    });
    const poll = window.setInterval(() => {
      void pollDue();
    }, 30000);
    return () => window.clearInterval(poll);
  }, [refreshReminders]);

  const activeConversation = conversations.find(
    (conversation) => conversation.id === activeConversationId,
  );

  async function handleCreateConversation() {
    if (isCreating) {
      return;
    }
    setIsCreating(true);
    setError(null);
    try {
      const conversation = await createConversation();
      setConversations((current) => [
        conversation,
        ...current.filter((item) => item.id !== conversation.id),
      ]);
      setActiveConversation(conversation.id);
      await refreshConversations();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setIsCreating(false);
    }
  }

  async function handleRenameConversation(conversation: Conversation) {
    const title = window.prompt("Rename conversation", conversation.title);
    if (title === null) {
      return;
    }
    setBusyConversationId(conversation.id);
    setError(null);
    try {
      await renameConversation(conversation.id, title);
      await refreshConversations();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setBusyConversationId(null);
    }
  }

  async function handleDeleteConversation(conversation: Conversation) {
    if (
      !window.confirm(
        `Delete “${conversation.title}”? Its messages will also be deleted.`,
      )
    ) {
      return;
    }
    setBusyConversationId(conversation.id);
    setError(null);
    try {
      await deleteConversation(conversation.id);
      const remaining = conversations.filter(
        (item) => item.id !== conversation.id,
      );
      setConversations(remaining);
      if (activeConversationRef.current === conversation.id) {
        setActiveConversation(remaining[0]?.id ?? null);
      }
      await refreshConversations();
      await refreshTasks();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setBusyConversationId(null);
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const message = draft.trim();
    const conversationId = activeConversationRef.current;
    if (!message || conversationId === null || sendLockRef.current) {
      return;
    }

    sendLockRef.current = true;
    setIsSending(true);
    setDraft("");
    setError(null);
    try {
      const response = await sendMessage(conversationId, message);
      if (activeConversationRef.current !== conversationId) {
        return;
      }
      const refreshedMessages = await loadMessages(conversationId);
      if (refreshedMessages === null) {
        const timestamp = new Date().toISOString();
        setMessages((current) => [
          ...current,
          {
            id: response.user_message_id,
            conversation_id: conversationId,
            role: "user",
            content: message,
            created_at: timestamp,
          },
          {
            id: response.assistant_message_id,
            conversation_id: conversationId,
            role: "assistant",
            content: response.response,
            created_at: timestamp,
          },
        ]);
      }
      await refreshConversations();
      await refreshTasks();
    } catch (requestError) {
      if (activeConversationRef.current === conversationId) {
        setDraft(message);
        setError(getErrorMessage(requestError));
      }
    } finally {
      sendLockRef.current = false;
      setIsSending(false);
    }
  }

  async function handleRecordedVoice(blob: Blob) {
    const conversationId = activeConversationRef.current;
    if (conversationId === null || sendLockRef.current) {
      return;
    }
    sendLockRef.current = true;
    setIsSending(true);
    setError(null);
    try {
      const wav = await convertRecordingTo16kWav(blob);
      await sendVoiceMessage(conversationId, wav);
      if (activeConversationRef.current !== conversationId) {
        return;
      }
      await loadMessages(conversationId);
      await refreshConversations();
      await refreshTasks();
    } catch (requestError) {
      if (activeConversationRef.current === conversationId) {
        setError(getErrorMessage(requestError));
      }
    } finally {
      sendLockRef.current = false;
      setIsSending(false);
    }
  }

  async function handleToggleVoice() {
    if (isRecordingVoice) {
      mediaRecorderRef.current?.stop();
      setIsRecordingVoice(false);
      return;
    }

    if (
      activeConversationRef.current === null ||
      typeof navigator === "undefined" ||
      !navigator.mediaDevices?.getUserMedia ||
      typeof MediaRecorder === "undefined"
    ) {
      setError(
        "Voice recording is unavailable in this browser. Use text chat instead.",
      );
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
        },
      });
      voiceStreamRef.current = stream;
      voiceChunksRef.current = [];
      const preferredTypes = [
        "audio/webm;codecs=opus",
        "audio/webm",
        "audio/mp4",
      ];
      const mimeType = preferredTypes.find((type) =>
        MediaRecorder.isTypeSupported(type),
      );
      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);
      mediaRecorderRef.current = recorder;
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) {
          voiceChunksRef.current.push(event.data);
        }
      };
      recorder.onstop = () => {
        const blob = new Blob(voiceChunksRef.current, {
          type: recorder.mimeType,
        });
        voiceChunksRef.current = [];
        voiceStreamRef.current?.getTracks().forEach((track) => track.stop());
        voiceStreamRef.current = null;
        mediaRecorderRef.current = null;
        void handleRecordedVoice(blob);
      };
      recorder.start();
      setIsRecordingVoice(true);
    } catch (requestError) {
      voiceStreamRef.current?.getTracks().forEach((track) => track.stop());
      voiceStreamRef.current = null;
      setError(getErrorMessage(requestError));
    }
  }

  async function handleCreateTask() {
    const title = window.prompt("New task title");
    if (!title?.trim()) {
      return;
    }
    setIsTaskBusy(true);
    try {
      await createTask(title.trim());
      await refreshTasks();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setIsTaskBusy(false);
    }
  }

  async function handleCompleteTask(taskId: number) {
    setIsTaskBusy(true);
    try {
      await completeTask(taskId);
      await refreshTasks();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setIsTaskBusy(false);
    }
  }

  function handleEditTask(task: AssistantTask) {
    let dueAt = "";
    if (task.due_at) {
      dueAt = formatUtcForZone(task.due_at, irruTimezone);
    }
    setEditingTaskId(task.id);
    setEditingTaskDraft({
      title: task.title,
      description: task.description,
      priority: task.priority,
      status: task.status,
      dueAt,
    });
  }

  function handleCancelTaskEdit() {
    setEditingTaskId(null);
    setEditingTaskDraft(null);
  }

  async function handleSaveTaskEdit(taskId: number) {
    if (!editingTaskDraft) return;
    if (!editingTaskDraft.title.trim()) {
      setError("Task title cannot be empty.");
      return;
    }
    setIsTaskBusy(true);
    try {
      await updateTask(taskId, {
        title: editingTaskDraft.title.trim(),
        description: editingTaskDraft.description,
        priority: editingTaskDraft.priority,
        status: editingTaskDraft.status,
        due_at: editingTaskDraft.dueAt
          ? zonedDateTimeToUtc(editingTaskDraft.dueAt, irruTimezone)
          : null,
      });
      setEditingTaskId(null);
      setEditingTaskDraft(null);
      await refreshTasks();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setIsTaskBusy(false);
    }
  }

  async function handleDeleteTask(task: AssistantTask) {
    if (!window.confirm(`Delete task "${task.title}"?`)) {
      return;
    }
    setIsTaskBusy(true);
    try {
      await deleteTask(task.id);
      await refreshTasks();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setIsTaskBusy(false);
    }
  }

  function handleComposerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (
      event.key === "Enter" &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  return (
    <main className="assistant-app">
      <button
        aria-label="Close conversation sidebar"
        className={`sidebar-backdrop ${mobileSidebarOpen ? "is-visible" : ""}`}
        onClick={() => setMobileSidebarOpen(false)}
        tabIndex={mobileSidebarOpen ? 0 : -1}
        type="button"
      />
      <aside className={`conversation-sidebar ${mobileSidebarOpen ? "is-open" : ""}`}>
        <div className="sidebar-brand">
          <div className="brand-mark" aria-hidden="true">
            <span />
            <span />
            <span />
          </div>
          <div>
            <p className="brand-name">IRRU</p>
            <p className="brand-caption">PERSONAL ASSISTANT</p>
          </div>
          <button
            aria-label="Close sidebar"
            className="icon-button sidebar-close"
            onClick={() => setMobileSidebarOpen(false)}
            type="button"
          >
            <Icon name="close" />
          </button>
        </div>

        <button
          className="new-conversation-button"
          disabled={isCreating}
          onClick={() => void handleCreateConversation()}
          type="button"
        >
          <Icon name="plus" />
          <span>{isCreating ? "Creating…" : "New conversation"}</span>
        </button>

        <div className="conversation-list-heading">
          <span>YOUR CONVERSATIONS</span>
          <button
            aria-label="Refresh conversations"
            className={`icon-button refresh-button ${isRefreshing ? "is-spinning" : ""}`}
            disabled={isRefreshing}
            onClick={() => void refreshConversations()}
            type="button"
          >
            <svg
              aria-hidden="true"
              width="15"
              height="15"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M20 7v5h-5M4 17v-5h5" />
              <path d="M5.6 9a7 7 0 0 1 11.6-2L20 12M4 12l2.8 5a7 7 0 0 0 11.6-2" />
            </svg>
          </button>
        </div>

        <nav aria-label="Conversations" className="conversation-list">
          {conversations.length === 0 && !isStarting ? (
            <div className="sidebar-empty">
              <Icon name="chat" size={17} />
              <p>No conversations yet.</p>
              <span>Create one to get started.</span>
            </div>
          ) : (
            conversations.map((conversation) => {
              const active = conversation.id === activeConversationId;
              const busy = busyConversationId === conversation.id;
              return (
                <div
                  className={`conversation-row ${active ? "is-active" : ""}`}
                  key={conversation.id}
                >
                  <button
                    aria-current={active ? "page" : undefined}
                    className="conversation-select"
                    onClick={() => setActiveConversation(conversation.id)}
                    type="button"
                  >
                    <Icon name="chat" size={16} />
                    <span className="conversation-title">{conversation.title}</span>
                  </button>
                  <div className="conversation-actions">
                    <button
                      aria-label={`Rename ${conversation.title}`}
                      className="icon-button"
                      disabled={busy}
                      onClick={() => void handleRenameConversation(conversation)}
                      type="button"
                    >
                      <Icon name="edit" size={15} />
                    </button>
                    <button
                      aria-label={`Delete ${conversation.title}`}
                      className="icon-button danger-action"
                      disabled={busy}
                      onClick={() => void handleDeleteConversation(conversation)}
                      type="button"
                    >
                      <Icon name="trash" size={15} />
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </nav>

        <div className="sidebar-footer">
          <span className={`connection-dot ${connectionState}`} />
          <span>
            {connectionState === "online"
              ? "Local assistant connected"
              : connectionState === "checking"
                ? "Connecting to assistant…"
                : "Assistant unavailable"}
          </span>
        </div>
      </aside>

      <section aria-label="Chat" className="chat-panel">
        <header className="chat-header">
          <button
            aria-label="Open conversations"
            className="icon-button mobile-menu-button"
            onClick={() => setMobileSidebarOpen(true)}
            type="button"
          >
            <Icon name="menu" />
          </button>
          <div className="chat-heading">
            <p className="eyebrow">YOUR PRIVATE WORKSPACE</p>
            <h1>{activeConversation?.title ?? "Personal AI Assistant"}</h1>
          </div>
          <div className={`header-status ${connectionState}`}>
            <span className={`connection-dot ${connectionState}`} />
            {connectionState === "online"
              ? "Local & ready"
              : connectionState === "checking"
                ? "Connecting"
                : "Offline"}
          </div>
          <button
            className="task-panel-button"
            onClick={() => setShowTasks((current) => !current)}
            type="button"
          >
            Tasks
          </button>
          <button
            className="task-panel-button"
            onClick={() => setShowReminders((current) => !current)}
            type="button"
          >
            Reminders
          </button>
          <button
            className="task-panel-button"
            onClick={() => setShowBriefing((current) => !current)}
            type="button"
          >
            Briefing
          </button>
          {desktopActive && (
            <button
              className="task-panel-button danger-action"
              type="button"
              onClick={async () => {
                try {
                  await stopDesktopControl();
                  setDesktopActive(false);
                } catch (requestError) {
                  setError(getErrorMessage(requestError));
                }
              }}
            >
              Stop desktop control
            </button>
          )}
        </header>

        <div aria-live="polite" className="chat-content">
          {isOffline && (
            <div className="offline-banner" role="status">
              Offline — cached interface is available; changes require a connection.
            </div>
          )}
          {showBriefing && (
            <section className="task-panel" aria-label="Daily briefing">
              <div className="task-panel-heading">
                <h2>Daily Briefing</h2>
                <button type="button" onClick={() => void refreshBriefing()}>
                  Refresh
                </button>
              </div>
              {briefingLoading && (
                <div className="briefing-loading" role="status" aria-label="Loading briefing" />
              )}
              {briefingError && (
                <p className="task-empty" role="alert">
                  Could not refresh briefing: {briefingError}
                </p>
              )}
              {!briefingLoading && !briefingError && !briefing && (
                <p className="task-empty">No briefing data available.</p>
              )}
              {briefing && (
                <div className="briefing-grid">
                  <div>
                    <strong>{briefing.local_date}</strong>
                    <span>{briefing.timezone}</span>
                  </div>
                  <div>
                    <h3>Top priorities</h3>
                    {briefing.recommended_priorities.length === 0 && (
                      <p className="task-empty">No active recommendations.</p>
                    )}
                    {briefing.recommended_priorities.map((item) => (
                      <p key={item.task.id}>
                        {item.task.title} — {item.reason}
                      </p>
                    ))}
                  </div>
                  <div>
                    <h3>Overdue</h3>
                    {briefing.overdue_tasks.map((task) => <p key={task.id}>{task.title}</p>)}
                    {briefing.overdue_tasks.length === 0 && <p className="task-empty">None</p>}
                  </div>
                  <div>
                    <h3>Today</h3>
                    {briefing.today_tasks.map((task) => <p key={task.id}>{task.title}</p>)}
                    {briefing.today_tasks.length === 0 && <p className="task-empty">Nothing scheduled</p>}
                  </div>
                  <div>
                    <h3>Upcoming</h3>
                    {briefing.upcoming_tasks.map((task) => <p key={task.id}>{task.title}</p>)}
                    {briefing.upcoming_tasks.length === 0 && <p className="task-empty">None</p>}
                  </div>
                  <div>
                    <h3>Reminders today</h3>
                    {briefing.today_reminders.map((reminder) => <p key={reminder.id}>{reminder.title}</p>)}
                    {briefing.today_reminders.length === 0 && <p className="task-empty">None</p>}
                  </div>
                  <p>Completed today: {briefing.counts.completed_today}</p>
                </div>
              )}
            </section>
          )}
          {showReminders && (
            <section className="task-panel" aria-label="Reminders">
              <div className="task-panel-heading">
                <h2>Reminders</h2>
                <button
                  type="button"
                  onClick={async () => {
                    const title = window.prompt("Reminder title");
                    if (!title?.trim()) return;
                    const localDue = window.prompt("Deadline (configured-zone YYYY-MM-DDTHH:mm)");
                    if (!localDue) return;
                    try {
                      await createReminder(title.trim(), zonedDateTimeToUtc(localDue, irruTimezone));
                      await refreshReminders();
                    } catch (requestError) {
                      setError(getErrorMessage(requestError));
                    }
                  }}
                >
                  New reminder
                </button>
                <button
                  type="button"
                  disabled={notificationStatus !== "default"}
                  onClick={async () => {
                    if (
                      notificationStatus === "default" &&
                      typeof window.Notification?.requestPermission === "function"
                    ) {
                      await Notification.requestPermission();
                      setNotificationStatus(
                        notificationPermissionStatus({
                          permission: Notification.permission,
                          Notification,
                        }),
                      );
                    }
                  }}
                >
                  {notificationStatus === "granted"
                    ? "Notifications enabled"
                    : notificationStatus === "denied"
                      ? "Notifications denied"
                      : notificationStatus === "unsupported"
                        ? "Notifications unsupported"
                        : "Enable notifications"}
                </button>
                <small>Notification status: {notificationStatus}</small>
              </div>
              <div className="task-filter">
                {(["upcoming", "due", "delivered"] as const).map((filter) => (
                  <button
                    className={reminderFilter === filter ? "is-active" : ""}
                    key={filter}
                    onClick={() => setReminderFilter(filter)}
                    type="button"
                  >
                    {filter}
                  </button>
                ))}
              </div>
              <div className="task-items">
                {reminders.map((reminder) => (
                  <article className="task-item" key={reminder.id}>
                    <div>
                      <strong>{reminder.title}</strong>
                      <span>{reminder.status} · {formatUtcForZone(reminder.due_at, irruTimezone)}</span>
                    </div>
                    {reminder.status === "pending" && (
                      <div className="task-actions">
                        <button
                          type="button"
                          onClick={async () => {
                            const title = window.prompt("Edit reminder title", reminder.title);
                            if (title === null) return;
                            const localDue = window.prompt(
                              "Edit deadline (YYYY-MM-DDTHH:mm)",
                              formatUtcForZone(reminder.due_at, irruTimezone),
                            );
                            if (localDue === null) return;
                            if (!localDue.trim()) {
                              setError("Reminder deadline cannot be cleared.");
                              return;
                            }
                            try {
                              await updateReminder(reminder.id, {
                                title: title.trim(),
                                due_at: zonedDateTimeToUtc(localDue, irruTimezone),
                              });
                              await refreshReminders();
                            } catch (requestError) {
                              setError(getErrorMessage(requestError));
                            }
                          }}
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            try {
                              await cancelReminder(reminder.id);
                              await refreshReminders();
                            } catch (requestError) {
                              setError(getErrorMessage(requestError));
                            }
                          }}
                        >
                          Cancel
                        </button>
                      </div>
                    )}
                  </article>
                ))}
                {reminders.length === 0 && (
                  <p className="task-empty">No reminders match this view.</p>
                )}
              </div>
            </section>
          )}
          {showTasks && (
            <section className="task-panel" aria-label="Tasks">
              <div className="task-panel-heading">
                <h2>Tasks</h2>
                <button
                  disabled={isTaskBusy}
                  onClick={() => void handleCreateTask()}
                  type="button"
                >
                  New task
                </button>
              </div>
              <div className="task-filter">
                {(["all", "pending", "completed"] as const).map((filter) => (
                  <button
                    className={taskFilter === filter ? "is-active" : ""}
                    key={filter}
                    onClick={() => setTaskFilter(filter)}
                    type="button"
                  >
                    {filter}
                  </button>
                ))}
              </div>
              <div className="task-items">
                {tasks.map((task) => (
                  <article className="task-item" key={task.id}>
                    {editingTaskId === task.id && editingTaskDraft ? (
                      <div className="task-edit-form">
                        <input aria-label="Task title" value={editingTaskDraft.title}
                          onChange={(event) => setEditingTaskDraft({ ...editingTaskDraft, title: event.target.value })} />
                        <textarea aria-label="Task description" value={editingTaskDraft.description}
                          onChange={(event) => setEditingTaskDraft({ ...editingTaskDraft, description: event.target.value })} />
                        <select aria-label="Task priority" value={editingTaskDraft.priority}
                          onChange={(event) => setEditingTaskDraft({ ...editingTaskDraft, priority: event.target.value as AssistantTask["priority"] })}>
                          {["low", "medium", "high", "urgent"].map((priority) => <option key={priority} value={priority}>{priority}</option>)}
                        </select>
                        <select aria-label="Task status" value={editingTaskDraft.status}
                          onChange={(event) => setEditingTaskDraft({ ...editingTaskDraft, status: event.target.value as AssistantTask["status"] })}>
                          {["pending", "in_progress", "completed", "cancelled"].map((status) => <option key={status} value={status}>{status}</option>)}
                        </select>
                        <input aria-label="Task deadline" type="datetime-local" value={editingTaskDraft.dueAt}
                          onChange={(event) => setEditingTaskDraft({ ...editingTaskDraft, dueAt: event.target.value })} />
                        <div className="task-actions">
                          <button disabled={isTaskBusy} onClick={() => void handleSaveTaskEdit(task.id)} type="button">Save</button>
                          <button disabled={isTaskBusy} onClick={() => setEditingTaskDraft({ ...editingTaskDraft, dueAt: "" })} type="button">Clear deadline</button>
                          <button disabled={isTaskBusy} onClick={handleCancelTaskEdit} type="button">Cancel</button>
                        </div>
                      </div>
                    ) : (
                      <>
                        <div>
                          <strong>{task.title}</strong>
                          <span>{task.priority} · {task.status}{task.due_at ? ` · ${task.due_at}` : ""}</span>
                        </div>
                        <div className="task-actions">
                          <button disabled={isTaskBusy} onClick={() => handleEditTask(task)} type="button">Edit</button>
                          {task.status !== "completed" && (
                            <button disabled={isTaskBusy} onClick={() => void handleCompleteTask(task.id)} type="button">Complete</button>
                          )}
                          <button disabled={isTaskBusy} onClick={() => void handleDeleteTask(task)} type="button">Delete</button>
                        </div>
                      </>
                    )}
                  </article>
                ))}
                {tasks.length === 0 && (
                  <p className="task-empty">No tasks match this filter.</p>
                )}
              </div>
            </section>
          )}
          {error && (
            <div className="error-banner" role="alert">
              <span>{error}</span>
              <button
                className="error-retry"
                onClick={() => {
                  setError(null);
                  setConnectionState("checking");
                  setIsStarting(true);
                  void initializeWorkspace();
                }}
                type="button"
              >
                Retry connection
              </button>
              <button
                aria-label="Dismiss error"
                className="icon-button"
                onClick={() => setError(null)}
                type="button"
              >
                <Icon name="close" size={16} />
              </button>
            </div>
          )}

          {isStarting ? (
            <div className="center-state">
              <span className="loader large" />
              <p>Connecting to your assistant…</p>
            </div>
          ) : activeConversationId === null ? (
            <div className="welcome-state">
              <div className="welcome-orbit">
                <div className="welcome-core">J</div>
              </div>
              <p className="eyebrow">LOCAL. PRIVATE. YOURS.</p>
              <h2>A little more clarity,<br />whenever you need it.</h2>
              <p className="welcome-description">
                Start a conversation with your personal assistant. Your chats
                stay in your local workspace.
              </p>
              <button
                className="welcome-action"
                disabled={isCreating}
                onClick={() => void handleCreateConversation()}
                type="button"
              >
                <Icon name="plus" size={17} />
                Start a conversation
              </button>
            </div>
          ) : isLoadingMessages && messages.length === 0 ? (
            <div className="center-state">
              <span className="loader large" />
              <p>Loading conversation…</p>
            </div>
          ) : messages.length === 0 ? (
            <div className="welcome-state conversation-empty">
              <div className="welcome-orbit">
                <div className="welcome-core">J</div>
              </div>
              <p className="eyebrow">A FRESH PAGE</p>
              <h2>What would you like<br />to work through?</h2>
              <p className="welcome-description">
                Ask a question, explore an idea, or simply pick up where you
                want to begin.
              </p>
            </div>
          ) : (
            <div className="message-list">
              <div className="conversation-date">
                <span>Conversation history</span>
              </div>
              {messages.map((message) => (
                <article
                  className={`message-row ${message.role}`}
                  key={message.id}
                >
                  {message.role === "assistant" && (
                    <div className="assistant-avatar" aria-hidden="true">
                      J
                    </div>
                  )}
                  <div className="message-content">
                    <div className="message-meta">
                      <span>{message.role === "user" ? "You" : "IRRU"}</span>
                      <time dateTime={message.created_at}>
                        {formatTime(message.created_at)}
                      </time>
                    </div>
                    <div className="message-bubble">{message.content}</div>
                  </div>
                </article>
              ))}
              {isSending && (
                <div className="message-row assistant">
                  <div className="assistant-avatar" aria-hidden="true">
                    J
                  </div>
                  <div className="message-content">
                    <div className="message-meta">
                      <span>IRRU</span>
                      <span className="thinking-label">THINKING</span>
                    </div>
                    <div className="message-bubble thinking-bubble">
                      <span className="thinking-dots">
                        <i />
                        <i />
                        <i />
                      </span>
                    </div>
                  </div>
                </div>
              )}
              <div ref={messagesEndRef} />
            </div>
          )}
        </div>

        <footer className="composer-area">
          <form className="composer" onSubmit={(event) => void handleSubmit(event)}>
            <textarea
              aria-label="Message IRRU"
              disabled={
                activeConversationId === null ||
                connectionState !== "online" ||
                isSending
              }
              maxLength={10000}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={handleComposerKeyDown}
              placeholder={
                connectionState === "online"
                  ? "Message your assistant…"
                  : "Connect to the backend to start chatting"
              }
              rows={1}
              value={draft}
            />
            <div className="composer-bottom">
              <span className="composer-hint">
                <kbd>Enter</kbd> to send <span>·</span> <kbd>Shift + Enter</kbd>{" "}
                for a new line
              </span>
              <button
                aria-label="Send message"
                className="send-button"
                disabled={
                  !draft.trim() ||
                  activeConversationId === null ||
                  connectionState !== "online" ||
                  isSending
                }
                type="submit"
              >
                {isSending ? <span className="loader" /> : <Icon name="send" size={17} />}
              </button>
              <button
                aria-label={isRecordingVoice ? "Stop voice recording" : "Start voice recording"}
                className={`voice-button ${isRecordingVoice ? "is-recording" : ""}`}
                disabled={
                  activeConversationId === null ||
                  connectionState !== "online" ||
                  isSending
                }
                onClick={() => void handleToggleVoice()}
                type="button"
              >
                <Icon name="mic" size={17} />
                <span>{isRecordingVoice ? "Stop" : "Voice"}</span>
              </button>
            </div>
          </form>
          <p className="privacy-note">
            Your assistant runs locally. Responses may take a moment.
          </p>
        </footer>
      </section>
    </main>
  );
}
