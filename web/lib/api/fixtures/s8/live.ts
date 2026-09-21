/**
 * Fixtures for `GET /live/status` / `POST /live/refresh`, now live on port 8000 — types come from
 * the generated `components["schemas"]` (see `queriesS8/live.ts`). Kept only as the offline/timeout
 * fallback (each `queriesS8/*.ts` hook wraps its `apiClient` call in an `AbortSignal.timeout`) and
 * for `liveToggle.test.ts`.
 *
 * `stale` (server-computed, added alongside the S8 pilot round 3 scenario-applicability shape) is
 * NOT consumed by the client -- `liveToggle.ts`'s own `isFeedStale(ageS)` threshold check already
 * covers this and stays the source of truth here, so these fixtures just mirror the field's
 * presence for type compatibility. Same value as the client's own read (fresh vs the stale fixture
 * below) so the two never visibly disagree even though only one of them actually gets read. */
import type { components } from "@/lib/api/types";

type LiveStatusResponse = components["schemas"]["LiveStatusResponse"];
type LiveRefreshResponse = components["schemas"]["LiveRefreshResponse"];

export const LIVE_STATUS_FIXTURE: LiveStatusResponse = {
  elering: { last_fetch: "2026-09-20T10:00:00Z", age_s: 187, ok: true, stale: false, live_mode: false },
  weather: { last_fetch: "2026-09-20T09:58:00Z", age_s: 305, ok: true, stale: false },
};

/** Both feeds past the 15-minute staleness threshold (`isFeedStale`'s default) — exercises the
 * stale styling path without a live API. */
export const LIVE_STATUS_STALE_FIXTURE: LiveStatusResponse = {
  elering: { last_fetch: "2026-09-20T09:10:00Z", age_s: 3_542, ok: true, stale: true, live_mode: false },
  weather: { last_fetch: "2026-09-20T09:05:00Z", age_s: 3_842, ok: false, stale: true },
};

export const LIVE_REFRESH_FIXTURE: LiveRefreshResponse = {
  elering: { ok: true, stale: false },
  weather: { ok: true, stale: false },
  live_mode: false,
};
