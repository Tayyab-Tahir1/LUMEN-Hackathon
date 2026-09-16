"use client";

import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/lib/api/client";
import { useRunStatusQuery } from "@/lib/api/queries";

/** Live per-asset SoC/setpoint for the depot table (docs/briefs/S7-lumen-web.md item 5: "the run's
 * `tick.der` for live setpoints"), joined onto the static `GET /depots/{city}` rows by asset id.
 * `null` runId (no linked console session) means every row falls back to its static mean SoC. */
export function useLatestDepotTick(runId: string | null) {
  const status = useRunStatusQuery(runId, true);
  const latestTick = status.data && status.data.ticks_completed > 0 ? status.data.ticks_completed - 1 : null;

  return useQuery({
    queryKey: ["depot-tick", runId, latestTick],
    queryFn: async () => {
      const { data, error, response } = await apiClient.GET("/runs/{run_id}/ticks/{tick}", {
        params: { path: { run_id: runId!, tick: latestTick! } },
      });
      if (error) {
        if (response.status === 425) return null;
        throw error;
      }
      return data;
    },
    enabled: Boolean(runId) && latestTick != null,
    retry: false,
    refetchInterval: 10_000,
  });
}
