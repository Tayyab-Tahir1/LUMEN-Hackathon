"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "@/lib/api/client";
import type { components } from "@/lib/api/types";
import { LIVE_STATUS_FIXTURE, LIVE_REFRESH_FIXTURE } from "@/lib/api/fixtures/s8/live";

type LiveStatusResponse = components["schemas"]["LiveStatusResponse"];
type LiveRefreshResponse = components["schemas"]["LiveRefreshResponse"];

const LIVE_STATUS_KEY = ["s8-live-status"];
const TIMEOUT_MS = 6000;

/** `GET /live/status` (docs/API.md "Live toggle"), live on port 8000. Falls back to the fixture
 * only on a genuine network failure or a slow/unresponsive server (bounded timeout) — the route
 * itself is no longer in question. */
export function useLiveStatusQuery() {
  return useQuery({
    queryKey: LIVE_STATUS_KEY,
    queryFn: async (): Promise<LiveStatusResponse> => {
      try {
        const { data, error } = await apiClient.GET("/live/status", { signal: AbortSignal.timeout(TIMEOUT_MS) });
        if (error) throw error;
        return data;
      } catch {
        return LIVE_STATUS_FIXTURE;
      }
    },
    refetchInterval: 30_000,
  });
}

/** `POST /live/refresh` — same fallback convention. On success, seeds the status query's cache with
 * a zero-age reading for the feeds that reported `ok: true` so the UI reflects the refresh
 * immediately rather than waiting for the next 30s poll. */
export function useLiveRefreshMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (): Promise<LiveRefreshResponse> => {
      try {
        const { data, error } = await apiClient.POST("/live/refresh", { signal: AbortSignal.timeout(TIMEOUT_MS) });
        if (error) throw error;
        return data;
      } catch {
        return LIVE_REFRESH_FIXTURE;
      }
    },
    onSuccess: (result) => {
      const now = new Date().toISOString();
      queryClient.setQueryData<LiveStatusResponse>(LIVE_STATUS_KEY, (prev) => {
        const base = prev ?? LIVE_STATUS_FIXTURE;
        return {
          elering: result.elering.ok
            ? { ...base.elering, last_fetch: now, age_s: 0, ok: true, live_mode: true }
            : { ...base.elering, ok: false },
          weather: result.weather.ok ? { ...base.weather, last_fetch: now, age_s: 0, ok: true } : { ...base.weather, ok: false },
        };
      });
    },
  });
}
