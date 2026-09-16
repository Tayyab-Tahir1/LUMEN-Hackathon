/** Caches the last successful `GET /consumers/{persona}` payload per persona in localStorage, so
 * the everyday home screen can render something (with a "last updated" line) when the API is
 * unreachable (docs/briefs/S7-lumen-web.md item 6). Wrapped in try/catch throughout, matching
 * lib/citizen/profile.ts's convention -- a storage failure must never break rendering. */

const KEY_PREFIX = "lumen.citizen.persona-cache.";

export interface CachedPersona<T> {
  payload: T;
  savedAtIso: string;
}

export function saveCachedPersona<T>(persona: string, payload: T): void {
  try {
    const entry: CachedPersona<T> = { payload, savedAtIso: new Date().toISOString() };
    localStorage.setItem(KEY_PREFIX + persona, JSON.stringify(entry));
  } catch {
    // Ignored: private browsing, quota exceeded, or localStorage unavailable.
  }
}

export function loadCachedPersona<T>(persona: string): CachedPersona<T> | null {
  try {
    const raw = localStorage.getItem(KEY_PREFIX + persona);
    if (raw === null) return null;
    const parsed: unknown = JSON.parse(raw);
    // Boundary-check the envelope shape (S7 fix round item 20) -- `payload`'s own shape is the
    // caller's `T`, not checked further here (same trust level `energyModelFromPersonaResponse`
    // already applies to a live `GET /consumers/{persona}` response).
    if (
      typeof parsed !== "object" ||
      parsed === null ||
      !("payload" in parsed) ||
      typeof (parsed as { savedAtIso?: unknown }).savedAtIso !== "string"
    ) {
      return null;
    }
    return parsed as CachedPersona<T>;
  } catch {
    return null;
  }
}
