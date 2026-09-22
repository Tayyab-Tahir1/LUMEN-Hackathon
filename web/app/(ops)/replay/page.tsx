"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { PlaybackBar } from "@/components/console/PlaybackBar";
import { SurvivalRunwayChart } from "@/components/charts/SurvivalRunwayChart";
import { PresetPicker } from "@/components/replay/PresetPicker";
import { ReplayNarrativeStrip } from "@/components/replay/ReplayNarrativeStrip";
import { ReplayDeltaCard } from "@/components/replay/ReplayDeltaCard";
import { ReplayPanel } from "@/components/replay/ReplayPanel";
import { useReplayQuery, useReplaysListQuery } from "@/lib/api/queriesS8/replays";
import { deltaCardText, survivalRunwayRows, seriesToCapacityPoints } from "@/lib/replay/replayView";
import { REPLAY_LIST_FIXTURE } from "@/lib/api/fixtures/s8/replays";
import { useUrlParam } from "@/lib/console/useUrlParam";

/**
 * Replay compare view (`/replay`), rebuilt against `GET /replays/{id}` per
 * docs/briefs/S8-lumen-web.md item 1, replacing the S6 shell that drove `POST /compare` live (kept
 * at `lib/console/compareView.ts`/`ComparePanel.tsx`/`CompareDeltaTable.tsx`, now unused here --
 * their shape doesn't carry narrative/deltas/a cached-and-instant result, so this view needed new
 * components rather than reusing them; ask the team before deleting the old ones in case something
 * else still wants a live `/compare` run).
 */
export default function ReplayPage() {
  const { data: presetList } = useReplaysListQuery();
  const presets = presetList ?? REPLAY_LIST_FIXTURE;
  // URL-persisted like console's city/scenario/controller (S9: "the URL with query params that
  // opens it pre-configured", docs/DEMO_SCRIPT.md) -- falls back to the first cached preset, same
  // default as before this param existed.
  const [presetId, setPresetId] = useUrlParam("preset", presets[0]?.preset_id ?? "tallinn_coldsnap");
  const { data: replay, isLoading } = useReplayQuery(presetId);

  const horizonHours = replay ? replay.as_happened.series.at(-1)!.tick / 4 : 0;
  const [nowHour, setNowHour] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(4);

  const baselineSurvival = useMemo(() => (replay ? survivalRunwayRows(replay.as_happened, replay.with_lumen, horizonHours) : []), [replay, horizonHours]);
  const baselineCapacity = useMemo(() => (replay ? seriesToCapacityPoints(replay.as_happened.series) : []), [replay]);
  const lumenCapacity = useMemo(() => (replay ? seriesToCapacityPoints(replay.with_lumen.series) : []), [replay]);
  const headline = useMemo(
    () => (replay ? deltaCardText(replay.deltas, replay.as_happened.kpis, replay.with_lumen.kpis) : null),
    [replay],
  );

  const maxTick = replay ? replay.as_happened.series.length - 1 : 0;
  const nowTickIndex = replay ? Math.min(maxTick, Math.round((nowHour / (horizonHours || 1)) * maxTick)) : 0;
  const riskAtNow = (result: "as_happened" | "with_lumen") => replay?.[result].series[nowTickIndex]?.risk_state;

  function onSelectPreset(id: string) {
    setPresetId(id);
    setNowHour(0);
    setPlaying(false);
  }

  return (
    <div className="flex min-h-screen flex-col gap-4 bg-console-bg p-6 text-console-ink">
      <div className="flex items-center gap-3">
        <Link href="/console" className="text-console-ink-3 hover:text-console-ink">
          ← Console
        </Link>
        <h1 className="text-[15px] font-semibold">Replay — current practice vs Lumen</h1>
        <span className="text-[10px] uppercase tracking-wide text-console-ink-3">Tallinn only — every case-library preset runs on the Tallinn twin</span>
      </div>

      <PresetPicker presets={presets} selected={presetId} onSelect={onSelectPreset} />

      {isLoading || !replay ? (
        <p className="text-[12px] text-console-ink-3">Loading replay…</p>
      ) : (
        <>
          <ReplayNarrativeStrip narrative={replay.narrative} />
          {headline && <ReplayDeltaCard eventName={replay.narrative.event_name} text={headline} />}

          <PlaybackBar
            playing={playing}
            speed={speed}
            tick={nowTickIndex}
            maxTick={maxTick}
            onTogglePlay={() => setPlaying((p) => !p)}
            onSpeedChange={setSpeed}
            onSeek={(tick) => setNowHour((tick / (maxTick || 1)) * horizonHours)}
          />

          <div className="rounded-[var(--radius-md)] border border-console-line bg-console-panel p-3">
            <p className="mb-1 text-[10px] uppercase tracking-wide text-console-ink-3">Survival runway — Lumen vs current practice</p>
            <SurvivalRunwayChart rows={baselineSurvival} horizonHours={horizonHours} />
            {/* Supervisor follow-up: survival hours is a step function on a materiality threshold
                (storm_multiday's T0-D figure jumped 5.75h -> 84h from a re-tiering that barely moved
                the physical shortfall) -- this footnote is the honesty check for that discontinuity,
                same spirit as the headline card leading on essential MWh instead. */}
            <p className="mt-1.5 text-[10px] text-console-ink-3">Survival = hours until the first material shortfall (&gt; 1% of tier demand).</p>
          </div>

          <div className="grid grid-cols-2 gap-4">
            <ReplayPanel
              title={`Current practice — ${replay.narrative.current_practice_baseline}`}
              controllerName={replay.as_happened.controller_name}
              capacityPoints={baselineCapacity}
              nowHour={nowHour}
              riskStateAtNow={riskAtNow("as_happened")}
            />
            <ReplayPanel
              title="Lumen (coordinated MILP)"
              controllerName={replay.with_lumen.controller_name}
              capacityPoints={lumenCapacity}
              nowHour={nowHour}
              riskStateAtNow={riskAtNow("with_lumen")}
            />
          </div>
        </>
      )}
    </div>
  );
}
