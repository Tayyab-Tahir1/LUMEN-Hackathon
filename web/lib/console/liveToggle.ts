import type { components } from "@/lib/api/types";

type LiveFeedStatus = components["schemas"]["LiveFeedStatus"] | components["schemas"]["EleringFeedStatus"];

/** A feed is stale once its snapshot is older than this — 15 minutes, chosen to sit well above
 * Elering/Open-Meteo's normal polling cadence but still catch a genuinely stuck feed within a demo
 * run. Not sourced from docs/API.md (no threshold is specified there) — a client-side display
 * convention only. */
const DEFAULT_STALE_THRESHOLD_S = 15 * 60;

/** SI-ish, human-scaled feed age: seconds under a minute, minutes under an hour, hours under a
 * day, days beyond that — one decimal once the unit is minutes/hours/days. `null` means the
 * snapshot has genuinely never been fetched (no committed file at all) — distinct from "very old".
 * The day tier (supervisor follow-up, "Data" popover polish) exists because a demo snapshot that's
 * genuinely a week old read as a nonsensical "168.9 h" instead of the much more legible "7.0 d". */
export function formatFeedAge(ageS: number | null): string {
  if (ageS == null) return "never";
  if (ageS < 60) return `${Math.round(ageS)} s`;
  if (ageS < 3_600) return `${(ageS / 60).toFixed(1)} min`;
  if (ageS < 86_400) return `${(ageS / 3_600).toFixed(1)} h`;
  return `${(ageS / 86_400).toFixed(1)} d`;
}

export function isFeedStale(ageS: number | null, thresholdS: number = DEFAULT_STALE_THRESHOLD_S): boolean {
  return ageS == null || ageS >= thresholdS;
}

/** Chip tone for one feed: a failed fetch (`ok: false`) is always "serious" regardless of how old
 * the last-good snapshot is; otherwise "warn" once stale, "good" while fresh. */
export function feedChipTone(feed: LiveFeedStatus): "good" | "warn" | "serious" {
  if (!feed.ok) return "serious";
  return isFeedStale(feed.age_s) ? "warn" : "good";
}
