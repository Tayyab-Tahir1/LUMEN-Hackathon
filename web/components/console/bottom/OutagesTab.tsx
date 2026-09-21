"use client";

import { useMemo, useState } from "react";
import { useScheduleQuery } from "@/lib/api/queriesS8/schedule";
import { blocksToHourlyStrip, nextTransition } from "@/lib/citizen/rotationSchedule";
import { Badge } from "@/components/ui/Badge";
import type { ScheduleBlockState } from "@/lib/api/fixtures/s8/schedule";

const DEFAULT_GROUP = "3.2";
const STRIP_HOURS = 24;
// "reduced" (S8 sim fix round 2: essential tiers still served, comfort tiers cut, e.g. a Lviv
// `tier_exempt` cell) is a real third state, not a fully "off" cell -- kept visually and textually
// distinct rather than collapsed into either end, same concern as `rotationSchedule.ts`'s own
// `blocksToHourlyStrip` doc comment.
const STATE_COLOR: Record<ScheduleBlockState, string> = { on: "var(--status-good)", reduced: "var(--status-warn)", off: "var(--console-line-2)" };
const STATE_TONE: Record<ScheduleBlockState, "good" | "warn" | "crit"> = { on: "good", reduced: "warn", off: "crit" };

/**
 * "Outages" bottom tab (S8 item 5): the rotating-outage schedule's real on/off blocks for one
 * group over the run's horizon (`GET /runs/{id}/schedule?group=`), replacing the previously
 * illustrative rotation copy. Self-sufficient — takes only `runId`, resolves its own schedule
 * query, so `BottomTabs.tsx` needs a one-line tab registration and nothing else.
 */
export function OutagesTab({ runId }: { runId: string | null }) {
  const [groupId, setGroupId] = useState(DEFAULT_GROUP);
  const { data, isLoading } = useScheduleQuery(runId, groupId);

  const strip = useMemo(() => (data ? blocksToHourlyStrip(data.blocks, STRIP_HOURS) : []), [data]);
  const upcoming = useMemo(() => {
    if (!data || data.blocks.length === 0) return null;
    const latestTick = data.ticks_completed > 0 ? data.ticks_completed - 1 : 0;
    return nextTransition(data.blocks, latestTick);
  }, [data]);

  if (!runId) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">No run selected.</p>;
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 p-3">
      <div className="flex items-center gap-2">
        <label className="text-[10px] uppercase tracking-wide text-console-ink-3" htmlFor="outages-group">
          Group
        </label>
        <input
          id="outages-group"
          value={groupId}
          onChange={(e) => setGroupId(e.target.value)}
          className="w-20 rounded-[var(--radius-sm)] border border-console-line-2 bg-console-panel px-2 py-1 font-mono-tabular text-[11px] text-console-ink"
        />
        {data && (
          <span className="text-[10.5px] text-console-ink-3">
            {data.cell_ids.length} cell{data.cell_ids.length === 1 ? "" : "s"} · {data.ticks_completed}/{data.horizon_ticks} ticks
          </span>
        )}
      </div>

      {isLoading && <p className="text-[11.5px] text-console-ink-3">Loading schedule…</p>}

      {data && (
        <>
          <div>
            <p className="mb-1.5 text-[10px] uppercase tracking-wide text-console-ink-3">24 h timetable · group {data.group_id}</p>
            <div className="flex gap-[2px]">
              {strip.map((h) => (
                <span key={h.hour} title={`Hour ${h.hour}: ${h.state}`} className="h-5 flex-1 rounded-sm" style={{ background: STATE_COLOR[h.state] }} />
              ))}
            </div>
            <div className="mt-1 flex justify-between font-mono-tabular text-[9.5px] text-console-ink-3">
              <span>h0</span>
              <span>h6</span>
              <span>h12</span>
              <span>h18</span>
              <span>h23</span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <span className="text-[10px] uppercase tracking-wide text-console-ink-3">Next change</span>
            {upcoming ? (
              <Badge label={`tick ${upcoming.tick} → ${upcoming.toState}`} tone={STATE_TONE[upcoming.toState]} outline={false} />
            ) : (
              <span className="text-[11px] text-console-ink-3">none scheduled yet</span>
            )}
          </div>
        </>
      )}
    </div>
  );
}
