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
