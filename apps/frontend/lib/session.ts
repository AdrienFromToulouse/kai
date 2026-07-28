const STORAGE_KEY = 'kai.session-id';

/**
 * A stable id for the conversation. The agent keys its history off this, so it
 * survives reloads and resets only when the user starts a new chat.
 */
export function getSessionId(): string {
  if (typeof window === 'undefined') return 'server';

  const existing = window.localStorage.getItem(STORAGE_KEY);
  if (existing) return existing;

  const created = crypto.randomUUID();
  window.localStorage.setItem(STORAGE_KEY, created);
  return created;
}

export function resetSessionId(): string {
  const created = crypto.randomUUID();
  if (typeof window !== 'undefined') {
    window.localStorage.setItem(STORAGE_KEY, created);
  }
  return created;
}
