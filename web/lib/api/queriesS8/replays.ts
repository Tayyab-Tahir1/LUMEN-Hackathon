"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { apiClient } from "@/lib/api/client";
import { REPLAY_FIXTURES, REPLAY_LIST_FIXTURE, type ReplayResponse, type ReplayListEntry, type ReplayCreatedResponse } from "@/lib/api/fixtures/s8/replays";

const TIMEOUT_MS = 6000;
// While a preset's replay hasn't completed yet (still `pending`/`running`, or no job has ever been
// started for it), keep polling at this cadence so the view upgrades from the fixture to the real
// result on its own once `sim/scripts/generate_replays.py`'s cache lands or a background compute
// finishes — no manual refresh needed.
const POLL_WHILE_PENDING_MS = 5000;

function isCompletedReplay(data: unknown): data is ReplayResponse {
  return typeof data === "object" && data !== null && "deltas" in data && "narrative" in data && "as_happened" in data;
}

/**
 * `GET /replays/{id}`, live on port 8000. Per `get_replay`'s own docstring it never solves
 * synchronously: 404 (never requested), 202 (job pending/running) or 200 (completed) — this hook
 * kicks off `POST /replays` on a 404 so a preset the cache doesn't have yet starts computing on
 * first view, and falls back to the fixture (with polling) for every non-200 case, including a
 * genuine network failure or a slow/unresponsive server (bounded timeout).
 */
export function useReplayQuery(presetId: string | null) {
  return useQuery({
    queryKey: ["s8-replay", presetId],
    queryFn: async (): Promise<ReplayResponse> => {
      try {
        const { data, response } = await apiClient.GET("/replays/{preset_id}", {
          params: { path: { preset_id: presetId! } },
          signal: AbortSignal.timeout(TIMEOUT_MS),
        });
        if (response.status === 200 && isCompletedReplay(data)) {
          return data;
        }
        if (response.status === 404) {
          await apiClient.POST("/replays", { body: { preset_id: presetId! } }).catch(() => {});
        }
      } catch {
        // network failure or timeout -- fall through to the fixture below
      }
      const fixture = REPLAY_FIXTURES[presetId!];
      if (!fixture) throw new Error(`No replay fixture for preset "${presetId}"`);
      return fixture;
    },
    enabled: Boolean(presetId),
    staleTime: 60_000,
    refetchInterval: (query) => (isCompletedReplay(query.state.data) ? false : POLL_WHILE_PENDING_MS),
  });
}

/** `GET /replays` — which of the 8 presets are cached. Fixture fallback marks all 8 cached, matching
 * the real endpoint's expected steady state once `sim/scripts/generate_replays.py` has run. */
export function useReplaysListQuery() {
  return useQuery({
    queryKey: ["s8-replays-list"],
    queryFn: async (): Promise<ReplayListEntry[]> => {
      try {
        const { data, error } = await apiClient.GET("/replays", { signal: AbortSignal.timeout(TIMEOUT_MS) });
        if (error) throw error;
        return data;
      } catch {
        return REPLAY_LIST_FIXTURE;
      }
    },
    staleTime: 60_000,
  });
}

/** `POST /replays {preset_id}` — computes the replay if it isn't cached yet. Safe to call even if
 * the endpoint were ever unreachable: a failure here just means the view keeps reading the fixture
 * via `useReplayQuery`'s own poll-and-fallback, so callers don't need to special-case it. */
export function useTriggerReplayMutation() {
  return useMutation({
    mutationFn: async (presetId: string): Promise<ReplayCreatedResponse> => {
      try {
        const { data, error } = await apiClient.POST("/replays", {
          body: { preset_id: presetId },
          signal: AbortSignal.timeout(TIMEOUT_MS),
        });
        if (error) throw error;
        return data;
      } catch {
        return { replay_id: presetId, status: "pending" };
      }
    },
  });
}
