let request = 0;

export async function syncAppBadge(): Promise<void> {
  if (!("setAppBadge" in navigator) || !window.matchMedia("(display-mode: standalone)").matches) return;
  const version = ++request;
  try {
    const response = await fetch("/api/push/badge", { cache: "no-store" });
    if (!response.ok || version !== request) return;
    const { count } = await response.json();
    if (version !== request || !Number.isSafeInteger(count) || count < 0) return;
    if (count) await navigator.setAppBadge(count);
    else await navigator.clearAppBadge();
  } catch {
    // Badging is optional and does not affect the app's read state.
  }
}

export function clearAppBadge(): void {
  request += 1;
  if (typeof navigator !== "undefined") void navigator.clearAppBadge?.().catch(() => {});
}
