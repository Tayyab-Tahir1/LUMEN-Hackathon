/**
 * `GET /runs/{id}`'s `overlay_summary` (S8 pilot-fix follow-up, "city picker" item 4): row counts
 * this city's bring-your-data overlay had when the run was created, `null` if the city's overlay
 * was empty (or `baseline: true` skipped it). The wire type is a loose `{[key: string]: number}`
 * (docs/API.md's four documented keys aren't a pydantic model), so this narrows to the known keys
 * the same way `lib/api/guards.ts`'s `asNumberRecord` narrows other loosely-typed API records,
 * rather than trusting every key present is one of the four the TopBar badge knows how to label.
 */

const KNOWN_KEYS = ["critical_sites", "gensets", "chargers", "outage_groups"] as const;

const LABELS: Record<(typeof KNOWN_KEYS)[number], string> = {
  critical_sites: "sites",
  gensets: "gensets",
  chargers: "chargers",
  outage_groups: "outage groups",
};

/** "City data applied: 12 sites, 3 gensets" -- `null` when there's nothing to report (no overlay
 * row, or every known count is zero). */
export function overlaySummaryLabel(overlaySummary: Record<string, number> | null | undefined): string | null {
  if (!overlaySummary) return null;
  const parts = KNOWN_KEYS.map((key) => [key, overlaySummary[key]] as const).filter(
    (entry): entry is [(typeof KNOWN_KEYS)[number], number] => typeof entry[1] === "number" && entry[1] > 0,
  );
  if (parts.length === 0) return null;
  return `City data applied: ${parts.map(([key, count]) => `${count} ${LABELS[key]}`).join(", ")}`;
}
