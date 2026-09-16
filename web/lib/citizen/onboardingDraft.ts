import type { CitizenProfile } from "./profile";

/** Persists the in-progress onboarding draft separately from the finished profile
 * (lib/citizen/profile.ts's STORAGE_KEY) so a resident can close the tab mid-flow and resume
 * later (docs/briefs/S7-lumen-web.md addendum item 8: "resumable"). Same try/catch convention as
 * profile.ts -- a storage failure must never break the wizard. */

const DRAFT_KEY = "lumen.citizen.onboarding-draft";

export function saveDraft(draft: Partial<CitizenProfile>): void {
  try {
    localStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
  } catch {
    // Ignored.
  }
}

export function loadDraft(): Partial<CitizenProfile> | null {
  try {
    const raw = localStorage.getItem(DRAFT_KEY);
    if (raw === null) return null;
    const parsed: unknown = JSON.parse(raw);
    // A draft is intentionally partial (any subset of fields, mid-flow), so there's no fixed shape
    // to check field-by-field -- but it must at least be a plain object, not some other JSON value
    // (S7 fix round item 20: boundary-check localStorage content instead of trusting `JSON.parse`).
    if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) return null;
    return parsed as Partial<CitizenProfile>;
  } catch {
    return null;
  }
}

export function clearDraft(): void {
  try {
    localStorage.removeItem(DRAFT_KEY);
  } catch {
    // Ignored.
  }
}
