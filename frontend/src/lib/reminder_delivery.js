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
  const now = Date.now();
  let channel = null;
  let contested = false;
  try {
    const existingLock = browser.localStorage?.getItem(storageKey);
    if (existingLock) {
      const timestamp = Number(existingLock.split("|")[1]);
      if (
        Number.isFinite(timestamp) &&
        now - timestamp < 30_000
      ) {
        channel?.close();
        return { skipped: true };
      }
      browser.localStorage?.removeItem(storageKey);
    }
  } catch {
    // Continue with the in-tab coordination mechanisms.
  }
  try {
    if (typeof browser.BroadcastChannel === "function") {
      channel = new browser.BroadcastChannel(`irru-locks-${key}`);
      channel.onmessage = (event) => {
        if (event.data?.token && event.data.token !== token) {
          if (event.data.action === "acquired") contested = true;
          if (
            event.data.action === "request" &&
            browser.localStorage?.getItem(storageKey)?.startsWith(`${token}|`)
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
    browser.localStorage?.setItem(storageKey, `${token}|${now}`);
  } catch {
    channel?.close();
    return { skipped: true };
  }
  if (!browser.localStorage?.getItem(storageKey)?.startsWith(`${token}|`)) {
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
      if (browser.localStorage?.getItem(storageKey)?.startsWith(`${token}|`)) {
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

export async function runReminderDeliveryFlow({
  notificationApi,
  reminder,
  claim,
  finalize,
  release,
}) {
  if (notificationPermissionStatus(notificationApi) !== "granted") {
    return { status: "permission-not-granted" };
  }
  if (!claim.claimed || !claim.claim_token) {
    return { status: "not-acquired" };
  }
  try {
    notifyWithApi(
      notificationApi,
      reminder.title,
      { body: reminder.description || "IRRU reminder" },
    );
  } catch (error) {
    try {
      await release(reminder.id, claim.claim_token);
    } catch {
      // Leave the backend lease to expire.
    }
    return { status: "notification-failed", error };
  }
  try {
    const result = await finalize(reminder.id, claim.claim_token);
    return result?.success
      ? { status: "delivered" }
      : { status: "finalization-failed", result };
  } catch (error) {
    return { status: "finalization-error", error };
  }
}

export async function runReminderPollingCycle({
  due,
  notificationApi,
  withLock,
  claim,
  finalize,
  release,
}) {
  const results = [];
  for (const reminder of due) {
    await withLock(`reminder-${reminder.id}`, async () => {
      if (
        notificationPermissionStatus(notificationApi) !== "granted"
      ) {
        results.push({ reminderId: reminder.id, status: "permission-not-granted" });
        return;
      }
      let claimResult;
      try {
        claimResult = await claim(reminder.id);
      } catch (error) {
        results.push({ reminderId: reminder.id, status: "claim-error", error });
        return;
      }
      const result = await runReminderDeliveryFlow({
        notificationApi,
        reminder: claimResult.reminder ?? reminder,
        claim: claimResult,
        finalize,
        release,
      });
      results.push({ reminderId: reminder.id, ...result });
    });
  }
  return results;
}
