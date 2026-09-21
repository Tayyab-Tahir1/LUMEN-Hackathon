"use client";

import { useMemo, useState } from "react";
import { Tabs } from "@/components/ui/Tabs";
import { PlaybackBar } from "./PlaybackBar";
import { EventLogTable } from "./EventLogTable";
import { IslandsTable } from "./IslandsTable";
import { DispatchTab } from "./bottom/DispatchTab";
import { PowerFlowTab } from "./bottom/PowerFlowTab";
import { FeedersTab } from "./bottom/FeedersTab";
import { ActionsTab } from "./bottom/ActionsTab";
import { ReadinessChecklistTab } from "./bottom/ReadinessChecklistTab";
import { WatchlistTab } from "./bottom/WatchlistTab";
import { SmartChargingTab } from "./bottom/SmartChargingTab";
import { EleringLiveTab } from "./bottom/EleringLiveTab";
import { WeatherTab } from "./bottom/WeatherTab";
import { AgentAuditTab } from "./agent/AgentAuditTab";
import { WelfareTab } from "./bottom/WelfareTab";
import { HubsTab } from "./bottom/HubsTab";
import { OutagesTab } from "./bottom/OutagesTab";
import { islandsTableFromTick, eventLogFromTicks } from "@/lib/console/islandsAndEvents";
import { dispatchRowsFromTick, districtPowerflowRows } from "@/lib/console/dispatchTable";
import { lineLoadingRows } from "@/lib/console/telemetry";
import { watchlistRowsFromTick } from "@/lib/console/watchlist";
import { usePowerflowQuery, useCityQuery, useCityGridLiveQuery } from "@/lib/api/queries";
import type { PlaybackState } from "@/lib/store/playbackReducer";
import type { TickRecord } from "@/lib/store/ringBuffer";

const EMERGENCY_TABS = ["Event log", "Islands", "Dispatch", "Power flow", "Feeders · pandapower", "Actions", "Welfare", "Hubs", "Outages", "Agent audit"];
// Welfare in both tab sets (S7 fix round 2, item 1): operators need resident check-ins visible in
// Watch/Warning too, not only once a run is fully in Emergency -- a `need_help` check-in doesn't
// wait for the risk state to catch up. "Elering live" is appended conditionally below (S8
// city-picker follow-up item 2) -- a city with no grid feed at all has nothing for that tab to show.
const NORMAL_TABS_BASE = ["Readiness checklist", "Watchlist", "Smart charging", "Weather", "Welfare", "Agent audit"];

interface BottomTabsProps {
  mode: "emergency" | "normal";
  playback: PlaybackState;
  tick: TickRecord | undefined;
  bufferedTicks: TickRecord[];
  onTogglePlay: () => void;
  onSpeedChange: (speed: number) => void;
  onSeek: (tick: number) => void;
  runId: string | null;
  cityId: string;
  weatherHourIndex: number;
  onWeatherHourChange: (hour: number) => void;
}

/** Event log and Islands render real tick data since S5; every other tab shipped in S6 (see
 * docs/briefs/S6-lumen-web.md item 3). */
export function BottomTabs({
  mode,
  playback,
  tick,
  bufferedTicks,
  onTogglePlay,
  onSpeedChange,
  onSeek,
  runId,
  cityId,
  weatherHourIndex,
  onWeatherHourChange,
}: BottomTabsProps) {
  const { data: cityGridLive } = useCityGridLiveQuery(cityId);
  const cityHasGridFeed = cityGridLive?.grid_live != null;
  const normalTabs = cityHasGridFeed
    ? ["Readiness checklist", "Watchlist", "Smart charging", "Elering live", "Weather", "Welfare", "Agent audit"]
    : NORMAL_TABS_BASE;
  const tabs = mode === "emergency" ? EMERGENCY_TABS : normalTabs;
  const [active, setActive] = useState(tabs[0]);
  const activeTab = tabs.includes(active) ? active : tabs[0];

  const { data: city } = useCityQuery(cityId);
  const { data: powerflow } = usePowerflowQuery(runId, tick?.tick ?? null);

  const islandRows = useMemo(() => islandsTableFromTick(tick), [tick]);
  const eventRows = useMemo(() => eventLogFromTicks(bufferedTicks), [bufferedTicks]);
  const dispatchRows = useMemo(() => dispatchRowsFromTick(tick), [tick]);
  const cellDistrictById = useMemo(() => new Map((city?.cells ?? []).map((c) => [c.id, c.district_id])), [city]);
  const districtRows = useMemo(() => districtPowerflowRows(powerflow?.bus_voltages_pu, cellDistrictById), [powerflow, cellDistrictById]);
  const feederRows = useMemo(() => lineLoadingRows(powerflow), [powerflow]);
  const watchlistRows = useMemo(() => watchlistRowsFromTick(tick), [tick]);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <Tabs
        tabs={tabs}
        active={activeTab}
        onChange={setActive}
        trailing={
          <PlaybackBar
            playing={playback.playing}
            speed={playback.speed}
            tick={playback.tick}
            maxTick={playback.maxTick}
            onTogglePlay={onTogglePlay}
            onSpeedChange={onSpeedChange}
            onSeek={onSeek}
          />
        }
      />
      <div className="min-h-0 flex-1 overflow-auto">
        {activeTab === "Event log" && <EventLogTable rows={eventRows} />}
        {activeTab === "Islands" && <IslandsTable rows={islandRows} />}
        {activeTab === "Dispatch" && <DispatchTab rows={dispatchRows} />}
        {activeTab === "Power flow" && <PowerFlowTab rows={districtRows} violations={powerflow?.violations ?? []} converged={powerflow?.converged} />}
        {activeTab === "Feeders · pandapower" && <FeedersTab rows={feederRows} />}
        {activeTab === "Actions" && <ActionsTab runId={runId} tick={tick?.tick ?? 0} />}
        {activeTab === "Welfare" && <WelfareTab runId={runId} />}
        {activeTab === "Hubs" && <HubsTab runId={runId} />}
        {activeTab === "Outages" && <OutagesTab runId={runId} />}
        {activeTab === "Readiness checklist" && <ReadinessChecklistTab runId={runId} />}
        {activeTab === "Watchlist" && <WatchlistTab rows={watchlistRows} />}
        {activeTab === "Smart charging" && <SmartChargingTab tick={tick} />}
        {activeTab === "Elering live" && <EleringLiveTab cityId={cityId} />}
        {activeTab === "Weather" && <WeatherTab cityId={cityId} hourIndex={weatherHourIndex} onHourChange={onWeatherHourChange} />}
        {activeTab === "Agent audit" && <AgentAuditTab runId={runId} />}
      </div>
    </div>
  );
}
