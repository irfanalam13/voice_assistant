export function notificationPermissionStatus(notificationApi) {
  if (!notificationApi) return "unsupported";
  if (notificationApi.permission === "granted") return "granted";
  if (notificationApi.permission === "denied") return "denied";
  return "default";
}

export async function withReminderLock(browser, key, callback) {
  if (browser?.navigator?.locks?.request) {
    return browser.navigator.locks.request(key, callback);
  }

  const storageKey = `irru-lock-${key}`;
  const token = `${Date.now()}-${Math.random()}`;
  let channel = null;
  let contested = false;
  try {
    if (typeof browser.BroadcastChannel === "function") {
      channel = new browser.BroadcastChannel(`irru-locks-${key}`);
      channel.onmessage = (event) => {
        if (event.data?.token && event.data.token !== token) {
          if (event.data.action === "acquired") contested = true;
          if (
            event.data.action === "request" &&
            browser.localStorage?.getItem(storageKey) === token
          ) {
            channel.postMessage({ token, action: "acquired" });
          }
        }
      };
      channel.postMessage({ token, action: "request" });
      await new Promise((resolve) =>
        (browser.setTimeout ?? setTimeout)(resolve, 20),
      );
    }
  } catch {
    channel = null;
  }
  if (contested) {
    channel?.close();
    return { skipped: true };
  }
  let existing = null;
  try {
    existing = browser.localStorage?.getItem(storageKey);
  } catch {
    existing = null;
  }
  if (existing) {
    channel?.close();
    return { skipped: true };
  }

  try {
    browser.localStorage?.setItem(storageKey, token);
  } catch {
    channel?.close();
    return { skipped: true };
  }
  if (browser.localStorage?.getItem(storageKey) !== token) {
    channel?.close();
    return { skipped: true };
  }
  if (channel) {
    channel.postMessage({ token, action: "acquired" });
  }
  try {
    return await callback();
  } finally {
    try {
      if (browser.localStorage?.getItem(storageKey) === token) {
        browser.localStorage.removeItem(storageKey);
      }
    } catch {
      // Best-effort fallback cleanup.
    }
    channel?.close();
  }
}

export function notifyWithApi(notificationApi, title, options) {
  if (!notificationApi) throw new Error("Notifications are unsupported.");
  if (notificationApi.permission !== "granted") {
    throw new Error("Notification permission is not granted.");
  }
  if (typeof notificationApi.Notification !== "function") {
    throw new Error("Notification API is unavailable.");
  }
  return new notificationApi.Notification(title, options);
}
