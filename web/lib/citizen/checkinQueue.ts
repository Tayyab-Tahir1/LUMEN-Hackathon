/** Offline queue for `POST /citizen/checkins` (S7 fix round item 7): "I need help" must not fail
 * silently when the resident is offline -- that's the exact moment this button matters most. A
 * failed or offline check-in is queued here and replayed once the app is back online. Same
 * try/catch-everywhere convention as `lib/citizen/profile.ts`. */

export interface QueuedCheckin {
  persona?: string | null;
  profile_id?: string | null;
  cell_id: string;
  kind: "ok" | "need_help" | "outage" | "volunteer_ev";
  note?: string | null;
  hub_id?: string | null;
  car_kwh?: number | null;
  /** Sent as the `X-Profile-Token` header, not part of the JSON body -- required whenever
   * `profile_id` is set (S8 bug fix, Opus review CRITICAL #2). Queued alongside the rest of the
   * payload so a check-in made offline still authenticates correctly once replayed. */
  profileToken?: string | null;
}

const QUEUE_KEY = "lumen.citizen.checkin-queue";

function readQueue(): QueuedCheckin[] {
  try {
    const raw = localStorage.getItem(QUEUE_KEY);
    if (raw === null) return [];
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as QueuedCheckin[]) : [];
  } catch {
    return [];
  }
}

function writeQueue(queue: QueuedCheckin[]): void {
  try {
    localStorage.setItem(QUEUE_KEY, JSON.stringify(queue));
  } catch {
    // Ignored -- see module docstring.
  }
}

export function enqueueCheckin(checkin: QueuedCheckin): void {
  writeQueue([...readQueue(), checkin]);
}

export function peekQueue(): QueuedCheckin[] {
  return readQueue();
}

/** Removes and returns every queued check-in, so the caller can attempt to resend each one. On a
 * renewed failure the caller should re-`enqueueCheckin` it -- this module only stores and hands
 * back, it never retries on its own. */
export function drainQueue(): QueuedCheckin[] {
  const queue = readQueue();
  writeQueue([]);
  return queue;
}
