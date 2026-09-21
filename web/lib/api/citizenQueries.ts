"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "./client";
import { useRunStatusQuery } from "./queries";
import type { components } from "./types";
import { riskStateFromOrdinal } from "@/lib/risk";
import type { RiskState } from "@/lib/colors";

type CheckinKind = components["schemas"]["CheckinRequest"]["kind"];

/** Synthetic PWA persona data (`sim/lumen_sim/api/personas.py`) — outage group/share ring,
 * consumption/price curves, EV session, PV production, CO2 avoided. Used both for the "try as ..."
 * demo shortcuts and to resolve a real onboarded profile's outage group/cell for the three known
 * demo persona ids (see lib/citizen/profile.ts's DEMO_PERSONA_SEEDS). */
export function useConsumerPersonaQuery(persona: string | null) {
  return useQuery({
    queryKey: ["consumer-persona", persona],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/consumers/{persona}", { params: { path: { persona: persona! } } });
      if (error) throw error;
      return data;
    },
    enabled: Boolean(persona),
    staleTime: 60_000,
  });
}

/** Alert inbox (`GET /alerts`) — every alert the console's AlertsPublisher has sent via
 * `POST /alerts`, optionally filtered to one segment. Polled while the citizen home screen is
 * open so a freshly-published console alert shows up without a manual refresh. */
export function useAlertsInboxQuery(segment: string | null) {
  return useQuery({
    queryKey: ["alerts-inbox", segment],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/alerts", { params: { query: segment ? { segment } : {} } });
      if (error) throw error;
      return data;
    },
    refetchInterval: 15_000,
  });
}

export function useCreateCheckinMutation() {
  return useMutation({
    mutationFn: async (vars: {
      persona?: string | null;
      profile_id?: string | null;
      cell_id: string;
      kind: CheckinKind;
      note?: string | null;
      hub_id?: string | null;
      car_kwh?: number | null;
      /** Required by the API whenever `profile_id` is set (S8 bug fix, Opus review CRITICAL #2) --
       * sent as the `X-Profile-Token` header, not part of the JSON body. */
      profileToken?: string | null;
    }) => {
      const { profileToken, ...body } = vars;
      const { data, error } = await apiClient.POST("/citizen/checkins", {
        body,
        params: { header: { "x-profile-token": profileToken ?? null } },
      });
      if (error) throw error;
      return data;
    },
  });
}

export function useDepotsQuery(cityId: string) {
  return useQuery({
    queryKey: ["depots", cityId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/depots/{city_id}", { params: { path: { city_id: cityId } } });
      if (error) throw error;
      return data;
    },
    staleTime: Infinity,
  });
}

export function useWelfareQuery(runId: string | null) {
  return useQuery({
    queryKey: ["welfare", runId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/runs/{run_id}/welfare", { params: { path: { run_id: runId! } } });
      if (error) throw error;
      return data;
    },
    enabled: Boolean(runId),
    refetchInterval: 5000,
  });
}

export interface CityRiskInfo {
  riskState: RiskState;
  /** `false` only when a run IS linked but the API couldn't be reached for it -- distinct from "no
   * run linked" (S7 fix round item 18): the earlier version silently fell back to `"normal"` on a
   * fetch error, which looks identical in the UI to a genuinely calm city. */
  reachable: boolean;
  /** `true` when the cell is not in the latest tick's `forced_off_cell_ids` and not a `dark_cell_ids`
   * member of any island -- an approximation of "has essential power right now", reusing the same
   * fields the console's own `cellStateSelector` reads. `null` when there's no tick to check
   * against yet (S7 fix round item 13, feeds `nearestHub`'s `powered` field). */
  isCellPowered: ((cellId: string) => boolean) | null;
}

/** The citizen home screen's auto-crisis trigger: the given run's latest computed tick's risk
 * state, read the same way the console does (`tick.risk.state` ordinal, `lib/risk.ts`'s
 * `riskStateFromOrdinal`). `null` runId (no console session linked) is a legitimate "everyday"
 * state, not an error -- everyday mode, manual toggle still available. */
export function useCityRiskState(runId: string | null): CityRiskInfo {
  const status = useRunStatusQuery(runId, true);
  const latestTick = status.data && status.data.ticks_completed > 0 ? status.data.ticks_completed - 1 : null;

  const tick = useQuery({
    queryKey: ["citizen-risk-tick", runId, latestTick],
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

  if (!runId) return { riskState: "normal", reachable: true, isCellPowered: null };

  const isCellPowered = tick.data
    ? (cellId: string) =>
        !tick.data!.forced_off_cell_ids.includes(cellId) &&
        !tick.data!.islands.some((island) => island.dark_cell_ids.includes(cellId))
    : null;

  return {
    riskState: riskStateFromOrdinal(tick.data?.risk?.state),
    reachable: !tick.isError && !status.isError,
    isCellPowered,
  };
}

/** The citizen assistant box in crisis mode (`POST /agent/citizen`, docs/API.md) — answers are
 * only ever grounded in Lumen's own state; the response's `grounded` flag drives the "offline
 * answer" copy when the API says it couldn't ground the reply. */
export function useAskCitizenAgentMutation() {
  return useMutation({
    mutationFn: async (body: { run_id: string; cell_id: string; question: string }) => {
      const { data, error } = await apiClient.POST("/agent/citizen", { body });
      if (error) throw error;
      return data;
    },
  });
}

export function useCreateCitizenProfileMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: components["schemas"]["CitizenProfileRequest"]) => {
      const { data, error } = await apiClient.POST("/citizen/profiles", { body });
      if (error) throw error;
      return data;
    },
    onSuccess: (data) => {
      queryClient.setQueryData(["citizen-profile", data.profile_id], data);
    },
  });
}
