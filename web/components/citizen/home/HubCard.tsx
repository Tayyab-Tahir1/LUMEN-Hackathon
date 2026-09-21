import type { NearestHub } from "@/lib/citizen/nearestHub";
import { useHubsQuery } from "@/lib/api/queriesS8/hubs";
import { Card } from "../ui/Card";

interface HubCardProps {
  hub: NearestHub | null;
  /** Optional: when a run is linked, `GET /runs/{id}/hubs` (docs/briefs/S8-lumen-web.md item 4)
   * gives this hub's real powered state and queue length, matched by `hub.siteId` against the
   * response's `site_id`. Without a `runId` the card falls back to `hub.powered` alone (no queue
   * shown) exactly as before this change. */
  runId?: string | null;
}

/** Nearest powered resilience hub (citizen-crisis.png). Distance is straight-line, not routed —
 * see `lib/citizen/nearestHub.ts`'s docstring. */
export function HubCard({ hub, runId = null }: HubCardProps) {
  const { data } = useHubsQuery(runId);
  const live = hub ? data?.hubs.find((h) => h.site_id === hub.siteId) : undefined;
  const powered = live ? live.powered : hub?.powered;
  const queueLength = live?.queue.length ?? 0;

  if (!hub) {
    return (
      <Card className="text-[13px] text-citizen-ink/55">No resilience hub is registered near your cell yet.</Card>
    );
  }
  return (
    <Card className="flex items-center gap-3">
      <svg width={22} height={22} viewBox="0 0 24 24" className="shrink-0 text-citizen-accent" aria-hidden>
        <path
          d="M12 21s7-6.1 7-11.5A7 7 0 0 0 5 9.5C5 14.9 12 21 12 21Z M12 12a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z"
          fill="none"
          stroke="currentColor"
          strokeWidth={1.8}
          strokeLinejoin="round"
        />
      </svg>
      <div className="min-w-0 flex-1">
        <span className="block text-[11px] uppercase tracking-wide text-citizen-ink/45">Nearest resilience hub</span>
        <span className="block text-[15px] font-semibold text-citizen-ink">
          {hub.name} · {Math.round(hub.distanceM)} m
        </span>
        {queueLength > 0 && <span className="block text-[12px] text-citizen-ink/55">{queueLength} EVs queued</span>}
      </div>
      {powered != null && (
        <span
          className={`shrink-0 rounded-full px-2.5 py-1 text-[12px] font-medium ${
            powered ? "border border-[#bfe3c9] bg-[#eef8f0] text-[#1c6b34]" : "border border-[#f2cf9a] bg-[#fdf3e2] text-citizen-accent-2"
          }`}
        >
          {powered ? "Powered" : "Not powered"}
        </span>
      )}
    </Card>
  );
}
