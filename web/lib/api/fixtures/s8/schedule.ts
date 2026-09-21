/**
 * Fixtures for the "Rotation timetable" endpoints (`GET /cells/{cell_id}/group`,
 * `GET /runs/{id}/schedule`), now live on port 8000. Types alias the generated
 * `components["schemas"]` directly (confirmed field-for-field identical) rather than duplicating
 * them, so there is nothing left to drift.
 */
import type { components } from "@/lib/api/types";

export type CellGroupResponse = components["schemas"]["CellGroupResponse"];
export type ScheduleBlockState = components["schemas"]["ScheduleBlockResponse"]["state"];
export type ScheduleBlock = components["schemas"]["ScheduleBlockResponse"];
export type ScheduleResponse = components["schemas"]["ScheduleResponse"];

export const CELL_GROUP_FIXTURE: CellGroupResponse = {
  cell_id: "kesklinna-c11",
  group_id: "3.2",
  district_id: "kesklinna",
};

const TICK_MINUTES = 5;
const TICKS_PER_HOUR = 60 / TICK_MINUTES;

/** Tallinn line-rotation baseline: 2h-on/2h-off blocks (docs/PLAN.md §8 baseline table: "cut by
 * power line ... 2 h blocks") over a 72 h (288-tick, 5-min-step) coldsnap horizon, starting "on"
 * at 2026-01-15T00:00Z (the coldsnap preset's start per docs/API.md's replay fixture). */
function buildTwoHourRotationBlocks(horizonTicks: number, startIso: string): ScheduleBlock[] {
  const blockTicks = 2 * TICKS_PER_HOUR;
  const start = new Date(startIso).getTime();
  const blocks: ScheduleBlock[] = [];
  let tick = 0;
  let onFirst = true;
  while (tick < horizonTicks) {
    const endTick = Math.min(tick + blockTicks, horizonTicks) - 1;
    const state: ScheduleBlockState = onFirst ? "on" : "off";
    blocks.push({
      start_tick: tick,
      start_time: new Date(start + tick * TICK_MINUTES * 60_000).toISOString(),
      end_tick: endTick,
      end_time: new Date(start + endTick * TICK_MINUTES * 60_000).toISOString(),
      state,
      fraction_off_at_start: state === "off" ? 1.0 : 0.0,
    });
    tick += blockTicks;
    onFirst = !onFirst;
  }
  return blocks;
}

const HORIZON_TICKS = 288; // 72h at 5-min ticks, matches tallinn_coldsnap

export const SCHEDULE_FIXTURE: ScheduleResponse = {
  run_id: "fixture-run",
  group_id: CELL_GROUP_FIXTURE.group_id,
  cell_ids: ["kesklinna-c11", "kesklinna-c12", "kesklinna-c14"],
  ticks_completed: HORIZON_TICKS,
  horizon_ticks: HORIZON_TICKS,
  blocks: buildTwoHourRotationBlocks(HORIZON_TICKS, "2026-01-15T00:00:00Z"),
};
