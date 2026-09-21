"use client";

import { useMemo } from "react";
import { useScheduleQuery } from "@/lib/api/queriesS8/schedule";
import { blockAtTick, blocksToHourlyStrip, nextTransition, scheduleStateNoun } from "@/lib/citizen/rotationSchedule";
import type { ScheduleBlockState } from "@/lib/api/fixtures/s8/schedule";
import { Card } from "../ui/Card";

const STATE_COLOR: Record<ScheduleBlockState, string> = { on: "#2fa84f", reduced: "#d9a441", off: "#e7e1d6" };
const STATE_LABEL: Record<ScheduleBlockState, string> = { on: "On now", reduced: "Reduced now", off: "Off now" };

interface OutageStripProps {
  outageGroup: string;
  runId: string | null;
}

const STRIP_HOURS = 24;
const TICK_MINUTES = 5;
const TICKS_PER_HOUR = 60 / TICK_MINUTES;

function formatClock(iso: string): string {
  return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

/**
 * My outage group + 24h rotation strip (citizen-crisis.png). S8: the block schedule now comes
 * from the rotating scheduler's real on/off history (`GET /runs/{id}/schedule?group=`) when a run
 * is linked — see docs/API.md "S8 additions · Rotation timetable". The "illustrative" label from
 * S7 (`docs/PROGRESS.md`'s carry-over note: "no per-citizen rotation feed exists yet") only shows
 * again for the genuine no-run-linked case, where there is nothing real to show at all.
 */
export function OutageStrip({ outageGroup, runId }: OutageStripProps) {
  const { data } = useScheduleQuery(runId, outageGroup);

  const latestTick = data && data.ticks_completed > 0 ? data.ticks_completed - 1 : 0;
  const current = data ? blockAtTick(data.blocks, latestTick) : null;
  const next = data ? nextTransition(data.blocks, latestTick) : null;
  const windowStartTick = Math.max(0, latestTick - (latestTick % TICKS_PER_HOUR));
  const stripStates = useMemo(
    (): ScheduleBlockState[] =>
      data ? blocksToHourlyStrip(data.blocks, STRIP_HOURS, windowStartTick).map((h) => h.state) : Array(STRIP_HOURS).fill("on"),
    [data, windowStartTick],
  );

  const onUntilLabel = current ? STATE_LABEL[current.state] : "Illustrative";
  const nextOnLabel = !runId
    ? "Illustrative rotation — not your exact schedule. Lumen doesn't yet publish a per-address feed."
    : next
      ? `Next ${scheduleStateNoun(next.toState)} around ${formatClock(data!.blocks.find((b) => b.start_tick === next.tick)!.start_time)}`
      : "No further changes scheduled yet.";

  return (
    <Card>
      <div className="flex items-center justify-between">
        <span className="text-[15px] font-semibold text-citizen-ink">Your street · group {outageGroup}</span>
        <span className="rounded-full border border-[#bfe3c9] bg-[#eef8f0] px-2.5 py-1 text-[12px] font-medium text-[#1c6b34]">{onUntilLabel}</span>
      </div>
      <div className="mt-3 flex gap-[3px]">
        {stripStates.map((state, i) => (
          <span key={i} className="h-6 flex-1 rounded-sm" style={{ background: STATE_COLOR[state] }} />
        ))}
      </div>
      <div className="mt-1 flex justify-between font-mono-tabular text-[10.5px] text-citizen-ink/40">
        <span>h0</span>
        <span>h6</span>
        <span>h12</span>
        <span>h18</span>
        <span>h23</span>
      </div>
      <p className="mt-3 text-[13px] text-citizen-ink/65">{nextOnLabel}</p>
    </Card>
  );
}
