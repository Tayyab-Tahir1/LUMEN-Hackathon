"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { apiClient } from "./client";

export function useCityQuery(cityId: string) {
  return useQuery({
    queryKey: ["city", cityId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/cities/{city_id}", { params: { path: { city_id: cityId } } });
      if (error) throw error;
      return data;
    },
    staleTime: Infinity,
  });
}

export function useScenariosQuery() {
  return useQuery({
    queryKey: ["scenarios"],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/scenarios", {});
      if (error) throw error;
      return data;
    },
    staleTime: Infinity,
  });
}

export function useCreateRunMutation() {
  return useMutation({
    mutationFn: async (body: { scenario_id: string; controller_name: string; max_ticks?: number }) => {
      const { data, error } = await apiClient.POST("/runs", { body });
      if (error) throw error;
      return data;
    },
  });
}

export function useRunStatusQuery(runId: string | null, enabled = true) {
  return useQuery({
    queryKey: ["run", runId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/runs/{run_id}", { params: { path: { run_id: runId! } } });
      if (error) throw error;
      return data;
    },
    enabled: Boolean(runId) && enabled,
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "completed" || status === "failed" ? false : 1000;
    },
  });
}

export function useCapacityGapQuery(runId: string | null) {
  return useQuery({
    queryKey: ["capacity-gap", runId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/runs/{run_id}/capacity-gap", {
        params: { path: { run_id: runId! } },
      });
      if (error) throw error;
      return data;
    },
    enabled: Boolean(runId),
  });
}

/** Run-invariant DER inventory (n_vehicles, capacity_kwh, v2g_share, fleet_type per cluster + fleet
 * totals) — the fields `fleetStripSelector` previously couldn't compute without fabricating numbers. */
export function useDersQuery(cityId: string, scenarioId: string) {
  return useQuery({
    queryKey: ["ders", cityId, scenarioId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/cities/{city_id}/ders", {
        params: { path: { city_id: cityId }, query: { scenario_id: scenarioId } },
      });
      if (error) throw error;
      return data;
    },
    staleTime: Infinity,
  });
}

/** Releases a run's `MAX_CONCURRENT_RUNS` slot immediately instead of waiting on the 30-minute reaper
 * — call when the scenario or controller changes and the previous run is no longer wanted. */
export function useDeleteRunMutation() {
  return useMutation({
    mutationFn: async (runId: string) => {
      const { error } = await apiClient.DELETE("/runs/{run_id}", { params: { path: { run_id: runId } } });
      if (error) throw error;
    },
  });
}

/** Voltage/loading validation for one already-dispatched tick — the Telemetry and Power flow drawer
 * tabs and the "Feeders · pandapower" bottom tab all read this one endpoint. 425 (tick not computed
 * yet) is treated as "no data" rather than an error — the same convention `useRunStatusQuery` polling
 * already relies on to avoid a flash of an error state while a run is still streaming. */
export function usePowerflowQuery(runId: string | null, tick: number | null) {
  return useQuery({
    queryKey: ["powerflow", runId, tick],
    queryFn: async () => {
      const { data, error, response } = await apiClient.GET("/runs/{run_id}/powerflow/{tick}", {
        params: { path: { run_id: runId!, tick: tick! } },
      });
      if (error) {
        if (response.status === 425) return null;
        throw error;
      }
      return data;
    },
    enabled: Boolean(runId) && tick != null && tick >= 0,
    retry: false,
  });
}

export function useActionsQuery(runId: string | null) {
  return useQuery({
    queryKey: ["actions", runId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/runs/{run_id}/actions", { params: { path: { run_id: runId! } } });
      if (error) throw error;
      return data;
    },
    enabled: Boolean(runId),
    refetchInterval: 5000,
  });
}

export function useDecideActionMutation(runId: string | null) {
  return useMutation({
    mutationFn: async (body: { action_id: string; decision: "approved" | "rejected"; tick: number; note?: string }) => {
      const { data, error } = await apiClient.POST("/runs/{run_id}/actions", { params: { path: { run_id: runId! } }, body });
      if (error) throw error;
      return data;
    },
  });
}

/** Operator cell shed/restore overrides — audit-logged only, does not re-simulate (docs/API.md's
 * "Known limitations"). The Actions drawer tab asks for a second confirmation before calling either. */
export function useCellOverrideMutation(runId: string | null) {
  return useMutation({
    mutationFn: async ({ cellId, op, tick }: { cellId: string; op: "shed" | "restore"; tick: number }) => {
      const path = op === "shed" ? ("/runs/{run_id}/cells/{cell_id}/shed" as const) : ("/runs/{run_id}/cells/{cell_id}/restore" as const);
      const { data, error } = await apiClient.POST(path, {
        params: { path: { run_id: runId!, cell_id: cellId }, query: { tick } },
      });
      if (error) throw error;
      return data;
    },
  });
}

export function useAlertMutation() {
  return useMutation({
    mutationFn: async (body: { segment: string; text: string; channel: "pwa_push" | "sms" | "cell_broadcast" | "radio" }) => {
      const { data, error } = await apiClient.POST("/alerts", { body });
      if (error) throw error;
      return data;
    },
  });
}

export function useWeatherQuery(cityId: string) {
  return useQuery({
    queryKey: ["weather", cityId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/weather/{city_id}", { params: { path: { city_id: cityId } } });
      if (error) throw error;
      return data;
    },
    staleTime: Infinity,
  });
}

export function useGridLiveQuery() {
  return useQuery({
    queryKey: ["grid-live"],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/grid/live", {});
      if (error) throw error;
      return data;
    },
    staleTime: 60_000,
  });
}

export function useCreateCompareMutation() {
  return useMutation({
    mutationFn: async (body: { scenario_id: string; max_ticks?: number }) => {
      const { data, error } = await apiClient.POST("/compare", { body });
      if (error) throw error;
      return data;
    },
  });
}

export function useCompareStatusQuery(compareId: string | null) {
  return useQuery({
    queryKey: ["compare", compareId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/compare/{compare_id}", { params: { path: { compare_id: compareId! } } });
      if (error) throw error;
      return data;
    },
    enabled: Boolean(compareId),
    refetchInterval: (query) => (query.state.data?.status === "completed" || query.state.data?.status === "failed" ? false : 1500),
  });
}
