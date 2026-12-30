export type Conversation = {
  id: number;
  title: string;
  created_at: string;
  updated_at: string;
};

export type ConversationMessage = {
  id: number;
  conversation_id: number;
  role: "user" | "assistant";
  content: string;
  created_at: string;
};

export type ConversationChatResponse = {
  status: string;
  response: string;
  user_message_id: number;
  assistant_message_id: number;
  conversation_id: number;
};

export type AssistantTask = {
  id: number;
  title: string;
  description: string;
  status: "pending" | "in_progress" | "completed" | "cancelled";
  priority: "low" | "medium" | "high" | "urgent";
  due_at: string | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
};

export type AssistantReminder = {
  id: number;
  title: string;
  description: string;
  due_at: string;
  status: "pending" | "delivered" | "cancelled";
  created_at: string;
  updated_at: string;
  delivered_at: string | null;
};

export type DailyBriefing = {
  local_date: string;
  timezone: string;
  overdue_tasks: AssistantTask[];
  today_tasks: AssistantTask[];
  upcoming_tasks: AssistantTask[];
  tasks_without_deadlines: AssistantTask[];
  completed_today: AssistantTask[];
  today_reminders: AssistantReminder[];
  upcoming_reminders: AssistantReminder[];
  recommended_priorities: Array<{
    task: AssistantTask;
    score: number;
    reason: string;
  }>;
  counts: Record<string, number>;
};

type ErrorBody = {
  detail?: string | Array<{ msg?: string }>;
};

const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000"
).replace(/\/+$/, "");
const PAGE_SIZE = 100;

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...init?.headers,
      },
      cache: "no-store",
    });
  } catch {
    throw new ApiError(
      `Cannot connect to the assistant API at ${API_BASE_URL}. Check that the backend is running.`,
      0,
    );
  }

  const bodyText = await response.text();
  let body: unknown;
  if (bodyText) {
    try {
      body = JSON.parse(bodyText);
    } catch {
      body = undefined;
    }
  }

  if (!response.ok) {
    const detail = (body as ErrorBody | undefined)?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((item) => item.msg ?? "Invalid request").join("; ")
          : `The request failed with status ${response.status}.`;
    throw new ApiError(message, response.status);
  }

  if (!bodyText) {
    return undefined as T;
  }
  if (body === undefined) {
    throw new ApiError("The assistant API returned an invalid response.", response.status);
  }
  return body as T;
}

export async function getHealth(): Promise<{ status: string; service: string }> {
  return request("/health");
}

export async function listConversations(): Promise<Conversation[]> {
  const conversations: Conversation[] = [];
  for (let offset = 0; ; offset += PAGE_SIZE) {
    const page = await request<Conversation[]>(
      `/api/v1/conversations?limit=${PAGE_SIZE}&offset=${offset}`,
    );
    conversations.push(...page);
    if (page.length < PAGE_SIZE) {
      return conversations;
    }
  }
}

export function createConversation(title?: string): Promise<Conversation> {
  return request("/api/v1/conversations", {
    method: "POST",
    body: JSON.stringify(title ? { title } : {}),
  });
}

export function renameConversation(
  conversationId: number,
  title: string,
): Promise<Conversation> {
  return request(`/api/v1/conversations/${conversationId}`, {
    method: "PATCH",
    body: JSON.stringify({ title }),
  });
}

export async function deleteConversation(conversationId: number): Promise<void> {
  await request<void>(`/api/v1/conversations/${conversationId}`, {
    method: "DELETE",
  });
}

export async function listMessages(
  conversationId: number,
): Promise<ConversationMessage[]> {
  const messages: ConversationMessage[] = [];
  for (let offset = 0; ; offset += PAGE_SIZE) {
    const page = await request<ConversationMessage[]>(
      `/api/v1/conversations/${conversationId}/messages?limit=${PAGE_SIZE}&offset=${offset}`,
    );
    messages.push(...page);
    if (page.length < PAGE_SIZE) {
      return messages;
    }
  }
}

export function sendMessage(
  conversationId: number,
  message: string,
): Promise<ConversationChatResponse> {
  return request(`/api/v1/conversations/${conversationId}/messages`, {
    method: "POST",
    body: JSON.stringify({ message }),
  });
}

export async function sendVoiceMessage(
  conversationId: number,
  wav: Blob,
): Promise<ConversationChatResponse> {
  const bytes = new Uint8Array(await wav.arrayBuffer());
  let binary = "";
  for (const byte of bytes) {
    binary += String.fromCharCode(byte);
  }
  const audioBase64 = btoa(binary);
  return request(`/api/v1/conversations/${conversationId}/voice`, {
    method: "POST",
    body: JSON.stringify({ audio_base64: audioBase64 }),
  });
}

export function listTasks(
  status?: "pending" | "in_progress" | "completed" | "cancelled",
): Promise<AssistantTask[]> {
  const query = status ? `?status=${status}` : "";
  return request(`/api/v1/tasks${query}`);
}

export function createTask(
  title: string,
  priority: "low" | "medium" | "high" | "urgent" = "medium",
): Promise<AssistantTask> {
  return request("/api/v1/tasks", {
    method: "POST",
    body: JSON.stringify({ title, priority }),
  });
}

export function completeTask(taskId: number): Promise<AssistantTask> {
  return request(`/api/v1/tasks/${taskId}/complete`, {
    method: "POST",
  });
}

export function updateTask(
  taskId: number,
  updates: {
    title?: string;
    description?: string;
    priority?: "low" | "medium" | "high" | "urgent";
    due_at?: string | null;
    status?: "pending" | "in_progress" | "completed" | "cancelled";
  },
): Promise<AssistantTask> {
  return request(`/api/v1/tasks/${taskId}`, {
    method: "PATCH",
    body: JSON.stringify(updates),
  });
}

export function deleteTask(taskId: number): Promise<void> {
  return request(`/api/v1/tasks/${taskId}?confirm=true`, {
    method: "DELETE",
  });
}

export function getConfiguredTimezone(): Promise<string> {
  return request<{ timezone: string }>("/api/v1/config/timezone").then(
    ({ timezone }) => timezone,
  );
}

export function getDailyBriefing(date?: string): Promise<DailyBriefing> {
  const query = date ? `?date=${encodeURIComponent(date)}` : "";
  return request(`/api/v1/planning/briefing${query}`);
}

export function getDesktopCapabilities(): Promise<Record<string, unknown>> {
  return request("/api/v1/desktop/capabilities");
}

export function getDesktopStatus(): Promise<{
  active: boolean;
  stopped: boolean;
}> {
  return request("/api/v1/desktop/status");
}

export function stopDesktopControl(): Promise<Record<string, unknown>> {
  return request("/api/v1/desktop/stop", { method: "POST" });
}

export function listReminders(
  status?: "pending" | "delivered" | "cancelled",
): Promise<AssistantReminder[]> {
  const query = status ? `?status=${status}` : "";
  return request(`/api/v1/reminders${query}`);
}

export function listDueReminders(): Promise<AssistantReminder[]> {
  return request("/api/v1/reminders/due");
}

export function createReminder(
  title: string,
  dueAt: string,
  description = "",
): Promise<AssistantReminder> {
  return request("/api/v1/reminders", {
    method: "POST",
    body: JSON.stringify({ title, description, due_at: dueAt }),
  });
}

export function updateReminder(
  reminderId: number,
  updates: {
    title?: string;
    description?: string;
    due_at?: string | null;
    status?: "pending" | "delivered" | "cancelled";
  },
): Promise<AssistantReminder> {
  return request(`/api/v1/reminders/${reminderId}`, {
    method: "PATCH",
    body: JSON.stringify(updates),
  });
}

export function cancelReminder(reminderId: number): Promise<AssistantReminder> {
  return request(`/api/v1/reminders/${reminderId}/cancel`, {
    method: "POST",
  });
}

export function markReminderDelivered(
  reminderId: number,
): Promise<AssistantReminder> {
  return request(`/api/v1/reminders/${reminderId}/delivered`, {
    method: "POST",
  });
}

export type ReminderClaim = {
  reminder: AssistantReminder;
  claimed: boolean;
  reason: string | null;
  claim_token: string | null;
};

export function claimReminderDelivery(
  reminderId: number,
): Promise<ReminderClaim> {
  return request(`/api/v1/reminders/${reminderId}/claim`, {
    method: "POST",
  });
}

export function retryReminderDelivery(
  reminderId: number,
  deliveredAt: string,
): Promise<AssistantReminder> {
  return request(`/api/v1/reminders/${reminderId}/retry`, {
    method: "POST",
    body: JSON.stringify({ delivered_at: deliveredAt }),
  });
}

export type ReminderDeliveryResult = {
  success: boolean;
  reason: string | null;
  reminder: AssistantReminder | null;
};

export function finalizeReminderDelivery(
  reminderId: number,
  claimToken: string,
): Promise<ReminderDeliveryResult> {
  return request(`/api/v1/reminders/${reminderId}/finalize`, {
    method: "POST",
    body: JSON.stringify({ claim_token: claimToken }),
  });
}

export function releaseReminderDelivery(
  reminderId: number,
  claimToken: string,
): Promise<ReminderDeliveryResult> {
  return request(`/api/v1/reminders/${reminderId}/release`, {
    method: "POST",
    body: JSON.stringify({ claim_token: claimToken }),
  });
}
