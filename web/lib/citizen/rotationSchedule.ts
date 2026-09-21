import type { ScheduleBlock, ScheduleBlockState } from "@/lib/api/fixtures/s8/schedule";

/** The block covering `tick`, or `null` if `tick` falls outside every block (before the schedule
 * starts, or past `ticks_completed`). Blocks are contiguous and non-overlapping per the
 * `GET /runs/{id}/schedule` contract (docs/API.md), so a linear scan is fine at this size. */
export function blockAtTick(blocks: ScheduleBlock[], tick: number): ScheduleBlock | null {
  return blocks.find((b) => tick >= b.start_tick && tick <= b.end_tick) ?? null;
}

const TICK_MINUTES = 5;
const TICKS_PER_HOUR = 60 / TICK_MINUTES;

/** One entry per hour of `horizonHours`, read from whichever block covers that hour's first tick
 * — matches docs/design/README.md's "rotation strip 24h (on = 2h blocks)" chart rule: a strip of
 * hour-wide segments, not raw per-tick resolution. `hour` is an offset from the schedule's own
 * start (`blocks[0].start_tick`), not wall-clock hour-of-day.
 *
 * Carries the real three-way `state` (S8 sim fix round 2) rather than a collapsed `on: boolean` --
 * `"reduced"` (essential tiers served, comfort tiers cut, e.g. a Lviv `tier_exempt` cell) is a
 * distinct, real state from a full `"off"`; collapsing it into either would misreport exactly the
 * bug this schedule-derivation fix corrected. No block covering the hour reads as `"off"` (nothing
 * scheduled yet reads the same as fully off on the strip, same as the old boolean's `false`
 * default). */
export function blocksToHourlyStrip(
  blocks: ScheduleBlock[],
  horizonHours: number,
  startTick = 0,
): Array<{ hour: number; state: ScheduleBlockState }> {
  const strip: Array<{ hour: number; state: ScheduleBlockState }> = [];
  for (let hour = 0; hour < horizonHours; hour++) {
    const tick = startTick + hour * TICKS_PER_HOUR;
    const block = blockAtTick(blocks, tick);
    strip.push({ hour, state: block?.state ?? "off" });
  }
  return strip;
}

/** Human phrasing for a schedule state change, e.g. "Next power on around 14:05" / "Next reduced
 * service around..." / "Next outage around...". Kept alongside `blocksToHourlyStrip` since it's
 * the same "don't collapse reduced" concern in prose form rather than pixels. */
export function scheduleStateNoun(state: ScheduleBlockState): string {
  if (state === "on") return "power on";
  if (state === "reduced") return "reduced service";
  return "outage";
}

/** The next tick at which the group's state flips relative to `currentTick`, or `null` once past
 * the schedule's last recorded transition (matches "serve what's computed so far", same
 * convention as `GET /runs/{id}/ticks/{t}`). */
export function nextTransition(blocks: ScheduleBlock[], currentTick: number): { tick: number; toState: ScheduleBlockState } | null {
  const current = blockAtTick(blocks, currentTick);
  if (current && current.end_tick + 1 <= blocks[blocks.length - 1]?.end_tick) {
    const next = blocks.find((b) => b.start_tick === current.end_tick + 1);
    if (next) return { tick: next.start_tick, toState: next.state };
  }
  // currentTick fell in a gap (before the first block, or between blocks) -- report the next
  // block's own start rather than assuming "current" exists.
  const upcoming = blocks.find((b) => b.start_tick > currentTick);
  return upcoming ? { tick: upcoming.start_tick, toState: upcoming.state } : null;
}
