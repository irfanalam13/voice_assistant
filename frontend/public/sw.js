const DEFAULT_API_BASE = "http://127.0.0.1:8000";
let apiBase = DEFAULT_API_BASE;
const APP_SHELL_CACHE = "irru-app-shell-v1";

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((response) => {
          const copy = response.clone();
          caches.open(APP_SHELL_CACHE).then((cache) => cache.put("/", copy));
          return response;
        })
        .catch(async () =>
          (await caches.match("/", { cacheName: APP_SHELL_CACHE })) ||
          (await caches.match(request)) ||
          Response.error(),
        ),
    );
    return;
  }

  if (
    url.origin === self.location.origin &&
    (
      ["/", "/manifest.webmanifest"].includes(url.pathname) ||
      url.pathname.startsWith("/_next/static/")
    )
  ) {
    event.respondWith(
      caches.match(request).then(async (cached) => {
        if (cached) return cached;
        const response = await fetch(request);
        if (response.ok) {
          const copy = response.clone();
          const cache = await caches.open(APP_SHELL_CACHE);
          await cache.put(request, copy);
        }
        return response;
      }),
    );
  }
});

async function loadApiBase() {
  try {
    const cache = await caches.open("irru-reminder-config");
    const response = await cache.match("/api-base");
    if (response) {
      const config = await response.json();
      if (config.apiBase) apiBase = String(config.apiBase).replace(/\/+$/, "");
    }
  } catch {
    // Keep the default API base.
  }
}

async function saveApiBase(base) {
  apiBase = base;
  try {
    const cache = await caches.open("irru-reminder-config");
    await cache.put(
      "/api-base",
      new Response(JSON.stringify({ apiBase: base }), {
        headers: { "Content-Type": "application/json" },
      }),
    );
  } catch {
    // The in-memory value remains usable while this worker stays active.
  }
}

self.addEventListener("activate", (event) => {
  event.waitUntil(Promise.all([loadApiBase(), self.clients.claim()]));
});

async function pollReminders() {
  await loadApiBase();
  if (Notification.permission !== "granted") return;

  let due;
  try {
    const response = await fetch(`${apiBase}/api/v1/reminders/due`, {
      cache: "no-store",
    });
    if (!response.ok) return;
    due = await response.json();
  } catch {
    return;
  }

  for (const reminder of due) {
    let claim;
    try {
      const response = await fetch(
        `${apiBase}/api/v1/reminders/${reminder.id}/claim`,
        { method: "POST" },
      );
      if (!response.ok) continue;
      claim = await response.json();
    } catch {
      continue;
    }
    if (!claim.claimed || !claim.claim_token) continue;

    try {
      await self.registration.showNotification(claim.reminder.title, {
        body: claim.reminder.description || "IRRU reminder",
        tag: `irru-reminder-${reminder.id}`,
        data: { reminderId: reminder.id, claimToken: claim.claim_token },
      });
    } catch {
      try {
        await fetch(`${apiBase}/api/v1/reminders/${reminder.id}/release`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ claim_token: claim.claim_token }),
        });
      } catch {
        // The backend lease expires naturally.
      }
      continue;
    }

    try {
      const finalizeResponse = await fetch(`${apiBase}/api/v1/reminders/${reminder.id}/finalize`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ claim_token: claim.claim_token }),
      });
      if (finalizeResponse.ok) {
        const finalizeResult = await finalizeResponse.json();
        if (!finalizeResult.success) {
          // Notification was constructed; do not release after construction.
        }
      }
    } catch {
      // The backend lease expires naturally.
    }
  }
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(APP_SHELL_CACHE);
      try {
        await cache.add("/");
        await cache.add("/manifest.webmanifest");
      } catch {
        // Offline shell caching is best-effort.
      }
      await self.skipWaiting();
    })(),
  );
});

self.addEventListener("message", (event) => {
  if (event.data?.type === "IRRU_CONFIG" && event.data.apiBase) {
    event.waitUntil(
      saveApiBase(String(event.data.apiBase).replace(/\/+$/, "")),
    );
  }
  if (event.data?.type === "IRRU_POLL") {
    event.waitUntil(pollReminders());
  }
});

self.addEventListener("periodicsync", (event) => {
  if (event.tag === "irru-reminder-poll") {
    event.waitUntil(pollReminders());
  }
});

self.addEventListener("sync", (event) => {
  if (event.tag === "irru-reminder-poll") {
    event.waitUntil(pollReminders());
  }
});
