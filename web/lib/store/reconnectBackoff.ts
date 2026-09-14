const BASE_DELAY_MS = 500;
const MAX_DELAY_MS = 10_000;

/** Capped exponential backoff: 500ms, 1s, 2s, 4s, 8s, 10s, 10s, ... (attempt is 0-indexed). */
export function nextBackoffDelayMs(attempt: number): number {
  const delay = BASE_DELAY_MS * 2 ** Math.max(0, attempt);
  return Math.min(delay, MAX_DELAY_MS);
}
