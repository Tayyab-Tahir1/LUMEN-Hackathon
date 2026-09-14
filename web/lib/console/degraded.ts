import type { TickRecord } from "@/lib/store/ringBuffer";

/** `TickRecord.risk.degraded_mode` is `0.0`/`1.0` (a float, not a bool) — see docs/API.md's "Cyber-
 * degraded mode": true once the cyber-family precursor reaches Warning for `cyber_scada`, wrapping the
 * requested controller in a `CyberDegradedController` that freezes/replays last-known commands for the
 * SCADA-lost cells. The console shows this as: a stale-data banner, breaker controls disabled, and the
 * map switched to a manual-mode style — docs/briefs/S6-lumen-web.md item 5. */
export function isDegraded(tick: TickRecord | undefined): boolean {
  return (tick?.risk?.degraded_mode ?? 0) >= 1;
}
