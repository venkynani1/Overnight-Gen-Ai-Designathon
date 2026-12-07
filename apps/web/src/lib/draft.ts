// Unsaved work kept in this browser, so leaving a page (or reloading it) does not lose it.
// Drafts are cleared when they are saved, discarded, older than a week, or when the user signs out.
const PREFIX = "hexaiq:draft:";
const MAX_AGE_MS = 7 * 24 * 3600 * 1000;

export function loadDraft<T>(key: string): T | null {
  try {
    const raw = localStorage.getItem(PREFIX + key);
    if (!raw) return null;
    const { v, at } = JSON.parse(raw);
    if (!at || Date.now() - at > MAX_AGE_MS) { localStorage.removeItem(PREFIX + key); return null; }
    return v as T;
  } catch { return null; }
}

export function saveDraft(key: string, value: unknown) {
  try { localStorage.setItem(PREFIX + key, JSON.stringify({ v: value, at: Date.now() })); } catch { /* storage full or blocked: nothing to do */ }
}

export function clearDraft(key: string) {
  try { localStorage.removeItem(PREFIX + key); } catch { /* ignore */ }
}

export function clearAllDrafts() {
  try {
    for (let i = localStorage.length - 1; i >= 0; i--) { const k = localStorage.key(i); if (k?.startsWith(PREFIX)) localStorage.removeItem(k); }
  } catch { /* ignore */ }
}
