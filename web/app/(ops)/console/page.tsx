"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { TopBar } from "@/components/console/TopBar";
import { FleetStrip } from "@/components/console/FleetStrip";
import { BottomTabs } from "@/components/console/BottomTabs";
import { Inspector } from "@/components/console/Inspector";
import { DegradedBanner } from "@/components/console/DegradedBanner";
import { AlertsPublisher } from "@/components/console/alerts/AlertsPublisher";
import { usePauseAgentMutation } from "@/lib/api/agentQueries";
import { isDegraded } from "@/lib/console/degraded";
import { selectionKey, type Selection } from "@/lib/console/selection";

// maplibre-gl + deck.gl are ~1.1MB uncompressed — dynamically imported so they only load on this
// route, off the SSR path (both libraries touch `window` at import time).
const MapPanel = dynamic(() => import("@/components/map/MapPanel").then((m) => m.MapPanel), {
  ssr: false,
  loading: () => <div className="h-full w-full bg-console-bg" />,
});

// echarts is ~1MB uncompressed — kept out of the console page's initial chunk.
const RightColumn = dynamic(() => import("@/components/console/RightColumn").then((m) => m.RightColumn), {
  ssr: false,
});
import {
  useCreateRunMutation,
  useRunStatusQuery,
  useCapacityGapQuery,
  useScenariosQuery,
  useDersQuery,
  useDeleteRunMutation,
  useCityQuery,
} from "@/lib/api/queries";
import { useRunStore, selectCurrentTick } from "@/lib/store/runStore";
import { useRunStream } from "@/lib/store/useRunStream";
import { fleetStripSelector, gensetFleetSelector, essentialServedSelector } from "@/lib/store/selectors";
import { riskStateFromOrdinal, modeForRiskState, riskStateLabel } from "@/lib/risk";
import { survivalRowsFromKpis, capacityRunwayFromBuffer, sourceRowsFromBuffer } from "@/lib/console/deriveConsoleData";
import { resolveRunCreationRace } from "@/lib/console/runRace";

const CITY_ID = "tallinn";
const DEFAULT_SCENARIO = "tallinn_coldsnap";
const DEFAULT_CONTROLLER = "lumen_milp";
const CONTROLLERS = [
  { id: "lumen_milp", label: "lumen_milp" },
  { id: "tallinn_line_rotation", label: "tallinn_line_rotation" },
  { id: "valencia_gensets_only", label: "valencia_gensets_only" },
  { id: "lviv_groups_diesel", label: "lviv_groups_diesel" },
];

function useUrlParam(key: string, fallback: string) {
  const [value, setValue] = useState(() => {
    if (typeof window === "undefined") return fallback;
    return new URLSearchParams(window.location.search).get(key) ?? fallback;
  });
  const update = (next: string) => {
    setValue(next);
    const params = new URLSearchParams(window.location.search);
    params.set(key, next);
    window.history.replaceState(null, "", `?${params.toString()}`);
  };
  return [value, update] as const;
}

export default function ConsolePage() {
  const [scenarioId, setScenarioId] = useUrlParam("scenario", DEFAULT_SCENARIO);
  const [controllerName, setControllerName] = useUrlParam("controller", DEFAULT_CONTROLLER);
  const [expanded, setExpanded] = useState(false);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [weatherHourIndex, setWeatherHourIndex] = useState(0);
  const [alertsOpen, setAlertsOpen] = useState(false);
  // No read endpoint exists for the agent's own paused state (see usePauseAgentMutation's docstring)
  // — tracked optimistically here, reset to false on scenario/controller change along with the run.
  const [agentPaused, setAgentPaused] = useState(false);

  const { data: city } = useCityQuery(CITY_ID);
  const { data: scenarios } = useScenariosQuery();
  const { data: ders } = useDersQuery(CITY_ID, scenarioId);
  const createRun = useCreateRunMutation();
  const deleteRun = useDeleteRunMutation();
  const runId = useRunStore((s) => s.runId);
  const playback = useRunStore((s) => s.playback);
  const dispatchPlayback = useRunStore((s) => s.dispatchPlayback);
  const setRun = useRunStore((s) => s.setRun);
  const currentTick = useRunStore(selectCurrentTick);

  const { data: runStatus } = useRunStatusQuery(runId);
  const { data: capacityGap } = useCapacityGapQuery(runId);
  const { seek } = useRunStream(runId);
  const pauseAgentMutation = usePauseAgentMutation(runId);

  // Dedupe run creation: a StrictMode double-mount (or a fast scenario/controller flip before the
  // first request lands) must not fire two 288-tick MILP runs, and a slow response for an OLD
  // scenario/controller combo must not clobber a newer one that already resolved. Keyed by combo,
  // guarded by a request id so only the latest in-flight request's onSuccess is ever applied.
  const lastRequestedKeyRef = useRef<string | null>(null);
  const latestRequestIdRef = useRef(0);

  useEffect(() => {
    const key = `${scenarioId}:${controllerName}`;
    if (lastRequestedKeyRef.current === key) return;
    const isFirstRun = lastRequestedKeyRef.current === null;
    lastRequestedKeyRef.current = key;
    const requestId = ++latestRequestIdRef.current;

    // Free the abandoned run's MAX_CONCURRENT_RUNS slot immediately (S5 round-4 brief) instead of
    // waiting on the 30-minute reaper — the S5 fix-round report flagged the slot exhaustion this
    // guards against as a real operational finding, not a hypothetical one.
    const previousRunId = useRunStore.getState().runId;
    if (!isFirstRun && previousRunId) deleteRun.mutate(previousRunId);

    const maxTicksParam = new URLSearchParams(window.location.search).get("maxTicks");
    const max_ticks = maxTicksParam ? Number(maxTicksParam) : undefined;
    createRun.mutate(
      { scenario_id: scenarioId, controller_name: controllerName, max_ticks },
      {
        onSuccess: (data) => {
          const outcome = resolveRunCreationRace(requestId, latestRequestIdRef.current, data.run_id);
          if (!outcome.adopt) {
            if (outcome.releaseRunId) deleteRun.mutate(outcome.releaseRunId);
            return;
          }
          setRun({ runId: data.run_id, scenarioId, controllerName, nTicks: data.n_ticks });
        },
      },
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scenarioId, controllerName]);

  const riskState = riskStateFromOrdinal(currentTick?.risk?.state);
  const mode = modeForRiskState(riskState);
  const fleet = useMemo(() => fleetStripSelector(currentTick, ders), [currentTick, ders]);
  const gensets = useMemo(() => gensetFleetSelector(currentTick, ders), [currentTick, ders]);
  const essential = useMemo(() => essentialServedSelector(currentTick), [currentTick]);

  const buffer = useRunStore((s) => s.buffer);
  const bufferedTicks = useMemo(() => buffer.order.map((t) => buffer.byTick[t]), [buffer]);
  const kpis = runStatus?.kpis ?? null;
  const runCompleted = runStatus?.status === "completed";
  const horizonHours = ((runStatus?.n_ticks ?? 288) * 15) / 60;

  const scenarioLabel = scenarios?.find((s) => s.id === scenarioId)?.event_name ?? scenarioId;
  const degraded = isDegraded(currentTick);

  return (
    <div className="flex h-screen flex-col overflow-hidden">
      {degraded && <DegradedBanner />}
      <TopBar
        scenarioLabel={scenarioLabel}
        islandingLabel={controllerName === "lumen_milp" ? "coordinated" : "site-local"}
        riskState={riskState}
        riskLabel={riskStateLabel(riskState)}
        tick={playback.tick}
        maxTick={playback.maxTick}
        live={playback.playing}
        agentAutonomy="L1"
        scenarios={(scenarios ?? []).map((s) => ({ id: s.id, label: s.event_name }))}
        scenarioId={scenarioId}
        onScenarioChange={setScenarioId}
        controllers={CONTROLLERS}
        controllerId={controllerName}
        onControllerChange={setControllerName}
        agentPaused={agentPaused}
        onToggleAgentPaused={() => {
          const next = !agentPaused;
          pauseAgentMutation.mutate(next, { onSuccess: () => setAgentPaused(next) });
        }}
        onOpenAlerts={() => setAlertsOpen(true)}
      />
      {alertsOpen && <AlertsPublisher runId={runId} onClose={() => setAlertsOpen(false)} />}
      <FleetStrip
        fleet={fleet}
        gensets={gensets}
        essential={essential}
        gridImportKw={currentTick?.grid_import_kw ?? 0}
        pvKw={currentTick?.pv_kw ?? 0}
      />
      <div className="flex min-h-0 flex-1">
        <div className="relative min-w-0 flex-[3]">
          <MapPanel
            cityId={CITY_ID}
            mode={mode}
            tick={currentTick}
            runId={runId}
            weatherHourIndex={weatherHourIndex}
            expanded={expanded}
            onToggleExpand={() => setExpanded((v) => !v)}
            onSelect={setSelection}
            selection={selection}
            degraded={degraded}
            inspector={
              selection && city ? (
                <Inspector key={selectionKey(selection)} selection={selection} city={city} tick={currentTick} runId={runId} mode={mode} degraded={degraded} onClose={() => setSelection(null)} />
              ) : undefined
            }
          />
        </div>
        <RightColumn
          survivalRows={survivalRowsFromKpis(kpis, horizonHours, bufferedTicks, runCompleted)}
          horizonHours={horizonHours}
          capacityPoints={capacityRunwayFromBuffer(bufferedTicks, ders)}
          nowHour={playback.tick * 0.25}
          showShortfall={mode === "emergency"}
          sourceRows={sourceRowsFromBuffer(bufferedTicks)}
          gapKw={capacityGap?.gap_kw ?? 0}
          demandKw={capacityGap?.demand_kw ?? 0}
          derKw={(capacityGap?.gensets_kw ?? 0) + (capacityGap?.v2g_kw ?? 0) + (capacityGap?.backup_packs_kw ?? 0)}
          worstHourLabel={capacityGap ? `T+${capacityGap.worst_hour}h at peak` : "—"}
          levers={(capacityGap?.levers ?? []).map((l) => ({ label: l.label, addedKw: l.added_kw }))}
        />
      </div>
      <div className="h-[240px] shrink-0 border-t border-console-line bg-console-panel">
        <BottomTabs
          mode={mode}
          playback={playback}
          tick={currentTick}
          bufferedTicks={bufferedTicks}
          onTogglePlay={() => dispatchPlayback({ type: "toggle" })}
          onSpeedChange={(speed) => dispatchPlayback({ type: "setSpeed", speed })}
          onSeek={(tick) => {
            dispatchPlayback({ type: "seek", tick });
            seek(tick);
          }}
          runId={runId}
          cityId={CITY_ID}
          weatherHourIndex={weatherHourIndex}
          onWeatherHourChange={setWeatherHourIndex}
        />
      </div>
    </div>
  );
}
