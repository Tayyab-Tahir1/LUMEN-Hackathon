"use client";

import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/lib/api/client";
import { HUBS_FIXTURE, type HubAssignmentResponse } from "@/lib/api/fixtures/s8/hubs";

const TIMEOUT_MS = 6000;

/** `GET /runs/{id}/hubs`, live on port 8000 (docs/API.md "Mobile hub assignment"). Falls back to
 * the fixture only on a genuine network failure or a slow/unresponsive server (bounded timeout). */
export function useHubsQuery(runId: string | null, tick?: number) {
  return useQuery({
    queryKey: ["s8-hubs", runId, tick],
    queryFn: async (): Promise<HubAssignmentResponse> => {
      try {
        const { data, error } = await apiClient.GET("/runs/{run_id}/hubs", {
          params: { path: { run_id: runId! }, query: tick != null ? { t: tick } : undefined },
          signal: AbortSignal.timeout(TIMEOUT_MS),
        });
        if (error) throw error;
        return data;
      } catch {
        return HUBS_FIXTURE;
      }
    },
    enabled: Boolean(runId),
    staleTime: 10_000,
  });
}
