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

/** Every committed city pack (`GET /cities`) -- the city picker's own source list. Discovered fresh
 * server-side from `sim/data/<city_id>/city.json` each call (docs/API.md), so this never hardcodes which
 * cities exist beyond a `["tallinn"]` bootstrap fallback for the brief window before the first
 * response lands. */
export function useCitiesQuery() {
  return useQuery({
    queryKey: ["cities"],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/cities", {});
      if (error) throw error;
      return data;
    },
    staleTime: Infinity,
  });
}

/**
 * `city_id` is required, not optional (S8 pilot round 3, "cold snap is not true for Valencia"):
 * `applicable`/`reason` and `title` are only meaningful for a specific city -- the id changes which
 * presets are marked applicable and how `title` reads (e.g. "Cold snap (−26 °C)" for Helsinki vs
 * "Cold snap (−25 °C)" for Tallinn), so every caller must pass the console's actual selected city
 * rather than relying on the server's own "tallinn" default and risking a stale picker after a city
 * switch. */
export function useScenariosQuery(cityId: string) {
  return useQuery({
    queryKey: ["scenarios", cityId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/scenarios", { params: { query: { city_id: cityId } } });
      if (error) throw error;
      return data;
    },
    staleTime: Infinity,
  });
}

export function useCreateRunMutation() {
  return useMutation({
    // `force` (S8 pilot round 3, scenario applicability) bypasses the new 422 the server returns
    // for a non-applicable (scenario_id, city_id) pair -- optional here since the console never asks
    // for that bypass itself (its scenario picker only offers applicable presets; see
    // `TopBar.tsx`'s `disabled`/`reason` option handling), defaulted to `false` so ordinary run
    // creation is unaffected by the field becoming required on the wire.
    mutationFn: async (body: { scenario_id: string; controller_name: string; max_ticks?: number; city_id: string; baseline: boolean; force?: boolean }) => {
      const { data, error } = await apiClient.POST("/runs", { body: { force: false, ...body } });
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
    // A 404 (unknown run id, S9 attach mode) is definitive, not transient -- the default 3-attempt
    // retry only delayed `isError` by several seconds for no benefit, since this query already
    // polls every 1s on its own and would pick a real run back up on the very next cycle anyway.
    retry: false,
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

/** One already-computed tick, fetched directly rather than waited-for on the WS stream (S9: attach
 * mode uses this to show an already-finished run's final tick immediately instead of waiting on the
 * WS to replay the whole run at normal playback pace — see console/page.tsx's attach effect). 425
 * (not computed yet) is treated as "no data", same convention as `usePowerflowQuery` above. */
export function useTickQuery(runId: string | null, tick: number | null) {
  return useQuery({
    queryKey: ["tick", runId, tick],
    queryFn: async () => {
      const { data, error, response } = await apiClient.GET("/runs/{run_id}/ticks/{tick}", {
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

/** Per-city grid-live wrapper (`GET /cities/{city_id}/grid-live`) -- `grid_live` is a real Elering
 * snapshot for `tallinn`, `null` with an explanatory `tso`/`note` for every other city (no
 * Fingrid/REE client integrated yet). Distinct from `useGridLiveQuery` above, which stays
 * Tallinn-only and untouched for existing callers. */
export function useCityGridLiveQuery(cityId: string) {
  return useQuery({
    queryKey: ["city-grid-live", cityId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/cities/{city_id}/grid-live", { params: { path: { city_id: cityId } } });
      if (error) throw error;
      return data;
    },
    staleTime: 60_000,
  });
}

/** No live caller today (`ReplayPage`'s own docstring: the S6 `/compare` shell is unused since the
 * S8 replay rebuild, kept only in case something else still wants a live compare run -- ask before
 * deleting). `city_id` is now required on the wire (S8 pilot fixes round 2: `/compare` used to
 * silently run against Tallinn regardless of body; a non-applicable scenario/city pair now 422s
 * with the reason instead of ignoring `city_id` and 500ing) -- kept required here rather than
 * defaulted, so a future caller can't reintroduce the old "always Tallinn" bug by omitting it. */
export function useCreateCompareMutation() {
  return useMutation({
    mutationFn: async (body: { scenario_id: string; city_id: string; max_ticks?: number }) => {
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
