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
