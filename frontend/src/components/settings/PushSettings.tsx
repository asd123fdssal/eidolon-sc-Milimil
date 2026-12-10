"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { syncAppBadge } from "@/lib/appBadge";

type FeedMode = "instant" | "daily" | "off";
type Preferences = { chat: boolean; feed: FeedMode };

type Ready = {
  registration: ServiceWorkerRegistration;
  key: string;
};

const subscriptionUrl = "/api/push/subscription";

export function PushSettings() {
  const [ready, setReady] = useState<Ready>();
  const [enabled, setEnabled] = useState(false);
  const [preferences, setPreferences] = useState<Preferences>({ chat: true, feed: "instant" });
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("아이폰 홈 화면 앱에서 채팅 답변과 새 피드 글 알림을 받을 수 있어요.");

  useEffect(() => {
    if (!window.matchMedia("(display-mode: standalone)").matches ||
        !window.isSecureContext || !("serviceWorker" in navigator) ||
        !("PushManager" in window) || !("Notification" in window)) return;
    let mounted = true;
    async function load() {
      const response = await fetch("/api/push/key", { cache: "no-store" });
      if (!response.ok) throw new Error("push key");
      const { key, registered, preferences } = await response.json();
      await navigator.serviceWorker.register("/push-worker.js");
      const registration = await navigator.serviceWorker.ready;
      const subscription = await registration.pushManager.getSubscription();
      if (!mounted) return;
      const active = Boolean(subscription && registered && Notification.permission === "granted");
      setEnabled(active);
      setPreferences(preferences);
      setReady({ registration, key });
      setStatus(active ? "이 기기의 알림을 설정할 수 있어요." : "푸시 알림을 켤 수 있어요.");
    }
    void load().catch(() => {
      if (mounted) setStatus("알림 설정을 불러오지 못했어요. 설정 화면을 다시 열어 주세요.");
    });
    return () => { mounted = false; };
  }, []);

  async function toggle() {
    if (!ready || busy) return;
    setBusy(true);
    try {
      if (enabled) {
        const response = await fetch(subscriptionUrl, { method: "DELETE" });
        if (!response.ok) throw new Error("unsubscribe");
        setEnabled(false);
        setStatus("이 기기의 알림을 껐어요.");
        const subscription = await ready.registration.pushManager.getSubscription();
        await subscription?.unsubscribe().catch(() => {});
        return;
      }
      // iOS requires the permission request to start during the button gesture.
      const permission = await Notification.requestPermission();
      if (permission !== "granted") {
        setStatus("알림을 받으려면 아이폰 설정에서 이 앱의 알림을 허용해 주세요.");
        return;
      }
      const key = Uint8Array.from(atob(ready.key.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
      let subscription = await ready.registration.pushManager.getSubscription();
      const existingKey = subscription?.options.applicationServerKey;
      if (subscription && existingKey && !new Uint8Array(existingKey).every((byte, i) => byte === key[i])) {
        await subscription.unsubscribe();
        subscription = null;
      }
      subscription ??= await ready.registration.pushManager.subscribe({
        userVisibleOnly: true, applicationServerKey: key,
      });
      const response = await fetch(subscriptionUrl, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(subscription),
      });
      if (!response.ok) throw new Error("subscribe");
      setEnabled(true);
      setStatus("이 기기의 알림을 켰어요.");
      void syncAppBadge();
    } catch {
      setStatus("알림 설정을 변경하지 못했어요. 다시 시도해 주세요.");
    } finally {
      setBusy(false);
    }
  }

  async function save(next: Preferences) {
    if (busy) return;
    setBusy(true);
    try {
      const response = await fetch("/api/push/preferences", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(next),
      });
      if (!response.ok) throw new Error("preferences");
      setPreferences(next);
      setStatus("알림 설정을 저장했어요.");
    } catch {
      setStatus("알림 설정을 저장하지 못했어요. 다시 시도해 주세요.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="space-y-2 px-4 py-3" aria-label="푸시 알림">
      <h2 className="text-body">푸시 알림</h2>
      <p className="text-meta text-muted-foreground" aria-live="polite">{status}</p>
      {ready && enabled && (
        <div className="space-y-3 py-1">
          <label className="flex items-center justify-between gap-2 text-body">
            채팅 답변
            <Switch checked={preferences.chat} disabled={busy}
              onCheckedChange={(chat) => void save({ ...preferences, chat })} />
          </label>
          <label className="flex items-center justify-between gap-2 text-body">
            새 피드 글
            <select className="max-w-44 rounded-md border bg-background px-2 py-1 text-meta"
              value={preferences.feed} disabled={busy}
              onChange={(event) => void save({ ...preferences, feed: event.target.value as FeedMode })}>
              <option value="instant">바로 받기</option>
              <option value="daily">매일 오후 8시 (한국 시간)</option>
              <option value="off">끄기</option>
            </select>
          </label>
        </div>
      )}
      {ready && (
        <Button type="button" variant="outline" disabled={busy} onClick={() => void toggle()}>
          {enabled ? "알림 끄기" : "알림 켜기"}
        </Button>
      )}
    </section>
  );
}
