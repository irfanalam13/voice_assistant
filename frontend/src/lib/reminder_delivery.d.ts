export function notificationPermissionStatus(
  notificationApi: object | undefined,
): "unsupported" | "granted" | "denied" | "default";
export function withReminderLock(
  browser: object,
  key: string,
  callback: () => Promise<unknown>,
): Promise<unknown>;
export function notifyWithApi(
  notificationApi: {
    permission: NotificationPermission;
    Notification: typeof Notification;
  },
  title: string,
  options?: NotificationOptions,
): Notification;

export function runReminderDeliveryFlow(options: {
  notificationApi: {
    permission: NotificationPermission;
    Notification: typeof Notification;
  };
  reminder: { id: number; title: string; description?: string };
  claim: { claimed: boolean; claim_token: string | null };
  finalize: (id: number, token: string) => Promise<unknown>;
  release: (id: number, token: string) => Promise<unknown>;
}): Promise<{ status: string; [key: string]: unknown }>;

export function runReminderPollingCycle(options: {
  due: Array<{ id: number; title: string; description?: string }>;
  notificationApi:
    | {
        permission: NotificationPermission;
        Notification: typeof Notification;
      }
    | undefined;
  withLock: (
    key: string,
    callback: () => Promise<unknown>,
  ) => Promise<unknown>;
  claim: (id: number) => Promise<unknown>;
  finalize: (id: number, token: string) => Promise<unknown>;
  release: (id: number, token: string) => Promise<unknown>;
}): Promise<Array<{ reminderId: number; status: string }>>;
