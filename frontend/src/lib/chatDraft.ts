/** Drafts belong to this device, account and chat. */
export function chatDraft(user: string, kind: "direct" | "group", chat: string) {
  const key = `eidolon.chat-draft.${encodeURIComponent(user)}.${kind}.${encodeURIComponent(chat)}`;
  return {
    load(): string {
      try {
        return localStorage.getItem(key) ?? "";
      } catch {
        return "";
      }
    },
    save(text: string): void {
      try {
        if (text) localStorage.setItem(key, text);
        else localStorage.removeItem(key);
      } catch {
        // The open composer still holds the draft if storage is unavailable.
      }
    },
  };
}
