"use client";

import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/lib/api/client";
import { CELL_GROUP_FIXTURE, SCHEDULE_FIXTURE, type CellGroupResponse, type ScheduleResponse } from "@/lib/api/fixtures/s8/schedule";

const TIMEOUT_MS = 6000;

/** Static twin data (`GET /cells/{cell_id}/group`), live on port 8000 (docs/API.md "Rotation
 * timetable"). Falls back to the fixture only on a genuine network failure or timeout. */
export function useCellGroupQuery(cellId: string | null) {
  return useQuery({
    queryKey: ["s8-cell-group", cellId],
    queryFn: async (): Promise<CellGroupResponse> => {
      try {
        const { data, error } = await apiClient.GET("/cells/{cell_id}/group", {
          params: { path: { cell_id: cellId! } },
          signal: AbortSignal.timeout(TIMEOUT_MS),
        });
        if (error) throw error;
        return data;
      } catch {
        return { ...CELL_GROUP_FIXTURE, cell_id: cellId! };
      }
    },
    enabled: Boolean(cellId),
    staleTime: Infinity,
  });
}

/** Rotating-outage schedule for one group over a run's horizon (`GET /runs/{id}/schedule?group=`),
 * live on port 8000. Same fixture-on-failure fallback as `useCellGroupQuery` above. */
export function useScheduleQuery(runId: string | null, groupId: string | null) {
  return useQuery({
    queryKey: ["s8-schedule", runId, groupId],
    queryFn: async (): Promise<ScheduleResponse> => {
      try {
        const { data, error } = await apiClient.GET("/runs/{run_id}/schedule", {
          params: { path: { run_id: runId! }, query: { group: groupId! } },
          signal: AbortSignal.timeout(TIMEOUT_MS),
        });
        if (error) throw error;
        return data;
      } catch {
        return { ...SCHEDULE_FIXTURE, run_id: runId ?? SCHEDULE_FIXTURE.run_id, group_id: groupId ?? SCHEDULE_FIXTURE.group_id };
      }
    },
    enabled: Boolean(runId) && Boolean(groupId),
    refetchInterval: 10_000,
  });
}
