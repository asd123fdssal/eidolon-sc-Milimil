"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { useDirectory } from "@/components/conversations/ConversationDirectory";
import { PlayShell, PlaySubpageHeader } from "@/components/play/PlayShell";
import { Button } from "@/components/ui/button";
import { useWhileVisible } from "@/hooks/useWhileVisible";
import { copy } from "@/i18n";
import { api } from "@/lib/api";

const statuses = ["pending", "fulfilled", "cancelled"] as const;
type Entry = {
  id: number;
  character_id: string;
  label: string;
  due_at: string;
  status: (typeof statuses)[number];
};

export function PromisesSubpage() {
  const { characters } = useDirectory();
  const [entries, setEntries] = useState<Entry[] | null>(null);
  const [error, setError] = useState("");
  const [cancelling, setCancelling] = useState<number | null>(null);
  const version = useRef(0);
  const refresh = useCallback(async () => {
    const request = ++version.current;
    try {
      const response = await api("/api/promises", { cache: "no-store" });
      if (!response.ok) throw new Error();
      const list: Entry[] = await response.json();
      if (version.current === request) {
        setEntries(list);
        setError((previous) => previous === copy.promises.loadFailed ? "" : previous);
      }
    } catch {
      if (version.current === request) setError(copy.promises.loadFailed);
    }
  }, []);

  useEffect(() => {
    void refresh();
    return () => { version.current += 1; };
  }, [refresh]);
  useWhileVisible(() => { void refresh(); }, 10_000, { atOnceWhenShown: true });

  async function cancel(id: number) {
    setCancelling(id);
    setError("");
    try {
      const response = await api(`/api/promises/${id}`, { method: "DELETE" });
      if (!response.ok) throw new Error();
      version.current += 1;
      setEntries((previous) => previous?.map((entry) =>
        entry.id === id ? { ...entry, status: "cancelled" } : entry,
      ) ?? null);
    } catch {
      setError(copy.promises.cancelFailed);
    } finally {
      await refresh();
      setCancelling(null);
    }
  }

  return (
    <PlayShell header={<PlaySubpageHeader title={copy.promises.title} />}>
      {error && <p className="mt-4 text-destructive" role="alert">{error}</p>}
      {entries === null && !error && <p className="mt-4" role="status">{copy.promises.loading}</p>}
      {entries?.length === 0 && <p className="mt-4 text-muted-foreground">{copy.promises.empty}</p>}
      {entries && statuses.map((status) => {
        const list = entries.filter((entry) => entry.status === status);
        if (!list.length) return null;
        return (
          <section key={status} className="mt-6" aria-labelledby={`promises-${status}`}>
            <h2 id={`promises-${status}`} className="font-medium">{copy.promises[status]}</h2>
            <ul className="mt-2 divide-y rounded-lg border">
              {list.map((entry) => (
                <li key={entry.id} className="flex items-center justify-between gap-3 p-3">
                  <div>
                    <p>{entry.label}</p>
                    <p className="text-meta text-muted-foreground">
                      {characters?.find((character) => character.id === entry.character_id)?.name ?? entry.character_id}
                      {" · "}
                      <time dateTime={entry.due_at}>
                        {new Date(entry.due_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
                      </time>
                    </p>
                  </div>
                  {status === "pending" && (
                    <Button
                      variant="outline"
                      size="sm"
                      aria-label={copy.promises.cancelLabel(entry.label)}
                      disabled={cancelling !== null}
                      onClick={() => { void cancel(entry.id); }}
                    >
                      {copy.promises.cancel}
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </PlayShell>
  );
}
