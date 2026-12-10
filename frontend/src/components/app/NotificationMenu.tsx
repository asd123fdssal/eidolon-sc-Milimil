"use client";

import { Bell } from "lucide-react";
import { useEffect, useState } from "react";

import { ShellLink } from "@/components/app/ShellLink";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTitle, PopoverTrigger } from "@/components/ui/popover";
import { api, json } from "@/lib/api";

type Notification = {
  id: string;
  title: string;
  body: string | null;
  href: string;
  at: number;
};

const dateTime = new Intl.DateTimeFormat("ko-KR", { dateStyle: "medium", timeStyle: "short" });

export function NotificationMenu() {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<Notification[] | "error" | null>(null);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    api("/api/notifications", { cache: "no-store", signal: controller.signal })
      .then((response) => json<Notification[]>(response))
      .then(
        (notifications) => {
          if (!controller.signal.aborted) setItems(notifications);
        },
        () => {
          if (!controller.signal.aborted) setItems("error");
        },
      );
    return () => controller.abort();
  }, [open]);

  return (
    <Popover open={open} onOpenChange={(next) => {
      if (next) setItems(null);
      setOpen(next);
    }}>
      <PopoverTrigger render={<Button variant="ghost" size="icon-call" aria-label="알림 목록" />}>
        <Bell aria-hidden="true" />
      </PopoverTrigger>
      <PopoverContent align="end" className="max-h-[min(28rem,65dvh)]">
        <PopoverTitle>알림</PopoverTitle>
        {items === null || items === "error" || items.length === 0 ? (
          <p role="status" className="text-muted-foreground">
            {items === null ? "알림을 불러오는 중이에요."
              : items === "error" ? "알림을 불러오지 못했어요. 잠시 후 다시 열어 주세요."
              : "아직 알림이 없어요."}
          </p>
        ) : (
          <ul className="min-h-0 divide-y overflow-y-auto">
            {items.map((item) => {
              const date = new Date(item.at * 1000);
              return (
                <li key={item.id}>
                  <ShellLink href={item.href} isStandalone className="flex min-w-0 flex-col gap-1 p-2"
                    onNavigate={() => setOpen(false)}>
                    <span>{item.title}</span>
                    {item.body && <span className="line-clamp-2 wrap-break-word font-normal">{item.body}</span>}
                    <time dateTime={date.toISOString()} className="text-meta font-normal text-muted-foreground">
                      {dateTime.format(date)}
                    </time>
                  </ShellLink>
                </li>
              );
            })}
          </ul>
        )}
      </PopoverContent>
    </Popover>
  );
}
