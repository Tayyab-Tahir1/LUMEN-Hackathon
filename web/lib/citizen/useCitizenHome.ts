"use client";

import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useCityQuery, useGridLiveQuery, useWeatherQuery } from "@/lib/api/queries";
import { useAlertsInboxQuery, useConsumerPersonaQuery, useCityRiskState } from "@/lib/api/citizenQueries";
import { EV_MODELS } from "./evModels";
import { buildEnergyModelForProfile, energyModelFromPersonaResponse, type EverydayEnergyModel } from "./energyModel";
import { loadCachedPersona, saveCachedPersona } from "./offlineCache";
import { loadProfile, type CitizenProfile } from "./profile";
import { loadCurrentRunId, saveCurrentRunId } from "./currentRun";
import { matchingSegmentsForProfile } from "./matchingSegments";
import { nearestHub, type NearestHub } from "./nearestHub";
import type { RiskState } from "@/lib/colors";

export interface CitizenHomeData {
  profile: CitizenProfile | null;
  energyModel: EverydayEnergyModel | null;
  riskState: RiskState;
  /** `false` when a run is linked but unreachable (S7 fix round item 18) -- the caller must show
   * this distinctly from a genuinely calm city, not silently render "normal". */
  riskReachable: boolean;
  lastUpdatedIso: string | null;
  isOffline: boolean;
  hub: NearestHub | null;
  alerts: { alert_id: string; text: string; channel: string; segment: string; created_at: string }[];
  runId: string | null;
}

/** Everything the everyday/crisis screens read (docs/briefs/S7-lumen-web.md addendum: "one profile
 * object the home/crisis/welfare screens read from"). Demo personas prefer the server-authoritative
 * `GET /consumers/{persona}` payload; any other onboarded profile gets a client-computed estimate
 * (`energyModel.ts`) from the same live price/weather snapshots. */
export function useCitizenHome(): CitizenHomeData {
  const [profile] = useState<CitizenProfile | null>(() => loadProfile());
  const searchParams = useSearchParams();
  const fromUrl = searchParams.get("run");
  const [storedRunId] = useState<string | null>(() => loadCurrentRunId());
  const runId = fromUrl ?? storedRunId;

  useEffect(() => {
    if (fromUrl) saveCurrentRunId(fromUrl);
  }, [fromUrl]);

  const persona = profile?.demoPersonaId ?? null;
  const personaQuery = useConsumerPersonaQuery(persona);
  const gridLive = useGridLiveQuery();
  const weather = useWeatherQuery("tallinn");
  const city = useCityQuery("tallinn");
  const { riskState, reachable: riskReachable, isCellPowered } = useCityRiskState(runId);
  const alertsInbox = useAlertsInboxQuery(null);

  useEffect(() => {
    if (persona && personaQuery.data) saveCachedPersona(persona, personaQuery.data);
  }, [persona, personaQuery.data]);

  const evModel = useMemo(
    () => (profile?.vehicle ? (EV_MODELS.find((m) => m.id === profile.vehicle!.modelId) ?? null) : null),
    [profile],
  );

  const { energyModel, lastUpdatedIso, isOffline } = useMemo(() => {
    if (!profile) return { energyModel: null, lastUpdatedIso: null, isOffline: false };

    if (persona) {
      if (personaQuery.data) {
        // `dataUpdatedAt` (item 15) is TanStack Query's own "when did this response land" clock --
        // reading it instead of `new Date()` in render means the timestamp reflects when the data
        // actually arrived, not whenever this component happened to re-render.
        const iso = personaQuery.dataUpdatedAt ? new Date(personaQuery.dataUpdatedAt).toISOString() : null;
        return { energyModel: energyModelFromPersonaResponse(personaQuery.data), lastUpdatedIso: iso, isOffline: false };
      }
      if (personaQuery.isError) {
        const cached = loadCachedPersona<typeof personaQuery.data>(persona);
        if (cached) {
          return { energyModel: energyModelFromPersonaResponse(cached.payload!), lastUpdatedIso: cached.savedAtIso, isOffline: true };
        }
      }
      return { energyModel: null, lastUpdatedIso: null, isOffline: personaQuery.isError };
    }

    const irradiance = weather.data?.points[0]?.shortwave_radiation ?? null;
    const model = buildEnergyModelForProfile(profile, gridLive.data?.nps_price_eur_per_mwh ?? null, evModel, irradiance);
    const iso = gridLive.dataUpdatedAt ? new Date(gridLive.dataUpdatedAt).toISOString() : null;
    return { energyModel: model, lastUpdatedIso: iso, isOffline: gridLive.isError };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- destructured fields already listed are what change; `personaQuery`/`gridLive` themselves are new objects every render
  }, [profile, persona, personaQuery.data, personaQuery.isError, personaQuery.dataUpdatedAt, gridLive.data, gridLive.isError, gridLive.dataUpdatedAt, weather.data, evModel]);

  const hub = useMemo(
    () => (city.data && profile ? nearestHub(city.data, profile.cellId, isCellPowered) : null),
    [city.data, profile, isCellPowered],
  );

  const alerts = useMemo(() => {
    if (!profile || !alertsInbox.data) return [];
    const matching = new Set(matchingSegmentsForProfile(profile));
    return alertsInbox.data.filter((a) => matching.has(a.segment));
  }, [profile, alertsInbox.data]);

  return { profile, energyModel, riskState, riskReachable, lastUpdatedIso, isOffline, hub, alerts, runId };
}
