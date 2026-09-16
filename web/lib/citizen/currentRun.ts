/** The citizen PWA has no console session of its own -- crisis mode needs *some* run to read a
 * risk state from (docs/briefs/S7-lumen-web.md item 3: "entered automatically when the run's risk
 * state >= Warning"). The console (or a `?run=` link shared from it) is the only source of a real
 * run id, so it's captured once from the URL and persisted; absent that, everyday mode has no
 * live risk state to auto-escalate from and relies entirely on the manual crisis toggle. */

const KEY = "lumen.citizen.runId";

export function saveCurrentRunId(runId: string): void {
  try {
    localStorage.setItem(KEY, runId);
  } catch {
    // Ignored.
  }
}

export function loadCurrentRunId(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}
