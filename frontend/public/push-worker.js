self.addEventListener("install", (event) => {
  event.waitUntil(self.skipWaiting());
});

self.addEventListener("push", (event) => {
  const message = event.data?.json();
  if (!message) return;
  event.waitUntil(Promise.all([
    self.registration.showNotification(message.title || "SC Chat", {
      body: message.body,
      data: message.url,
    }),
    (async () => {
      if (!Number.isSafeInteger(message.badge) || message.badge < 0) return;
      if (message.badge) await self.navigator.setAppBadge?.(message.badge);
      else await self.navigator.clearAppBadge?.();
    })().catch(() => {}),
  ]));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil((async () => {
    const url = new URL(event.notification.data || "/", self.location.origin);
    if (url.origin !== self.location.origin) return;
    for (const client of await self.clients.matchAll({ type: "window" })) {
      try {
        const opened = await client.navigate(url.href);
        if (opened) return opened.focus();
      } catch {
        // The window can close while the notification is being opened.
      }
    }
    return self.clients.openWindow(url.href);
  })());
});
self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});
