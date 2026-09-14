/** Stale-data banner shown across the top of the console while `risk.degraded_mode` is set (see
 * lib/console/degraded.ts's docstring) — docs/briefs/S6-lumen-web.md item 5. */
export function DegradedBanner() {
  return (
    <div className="flex h-[28px] shrink-0 items-center justify-center gap-2 border-b border-status-crit bg-status-crit/15 text-[11px] text-status-crit" role="alert">
      <span aria-hidden>⚠</span>
      SCADA link lost — telemetry is stale and remote breaker control is disabled. Operating on last-known state.
    </div>
  );
}
