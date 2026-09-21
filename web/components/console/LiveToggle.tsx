"use client";

import { Badge } from "@/components/ui/Badge";
import { useLiveStatusQuery, useLiveRefreshMutation } from "@/lib/api/queriesS8/live";
import { formatFeedAge, feedChipTone } from "@/lib/console/liveToggle";
import type { components } from "@/lib/api/types";

type LiveFeedStatus = components["schemas"]["LiveFeedStatus"] | components["schemas"]["EleringFeedStatus"];

function FeedChip({ feed, name }: { feed: LiveFeedStatus; name: string }) {
  return <Badge label={`${name} · ${formatFeedAge(feed.age_s)}`} tone={feedChipTone(feed)} />;
}

interface LiveToggleProps {
  /** `false` hides the Elering-derived chip (and its "LIVE FEED" badge) entirely -- `GET /live/
   * status` is Estonia-only infrastructure with no equivalent for Helsinki/Valencia, so showing it
   * unconditionally read as a live Tallinn grid feed on every city (supervisor follow-up item 2).
   * Default `true` preserves the original Tallinn-only behaviour for any caller that doesn't pass it. */
  showElering?: boolean;
  /** The Elering chip's label when shown -- the selected city's own TSO name, not a hardcoded
   * "Elering" literal, so the label stays honest if a differently-named feed is ever wired up. */
  eleringName?: string;
}

/**
 * Top-bar live-data toggle (docs/briefs/S8-lumen-web.md item 2): per-feed age chips for the grid
 * feed and Open-Meteo weather, stale styling once a feed exceeds the 15-minute threshold, and a
 * refresh button for `POST /live/refresh`. `elering.live_mode` (set once a refresh has ever
 * succeeded this process) shows as a small "LIVE" accent badge — distinct from `TopBar`'s existing
 * `live`/`SNAPSHOT` badge, which reflects the WebSocket run stream, not this real-world data feed.
 */
export function LiveToggle({ showElering = true, eleringName = "Elering" }: LiveToggleProps) {
  const { data } = useLiveStatusQuery();
  const refresh = useLiveRefreshMutation();

  if (!data) return null;

  return (
    <div className="flex items-center gap-1.5" data-testid="live-toggle">
      {showElering && data.elering.live_mode && <Badge label="LIVE FEED" tone="accent" />}
      {showElering && <FeedChip feed={data.elering} name={eleringName} />}
      <FeedChip feed={data.weather} name="Weather" />
      <button
        type="button"
        onClick={() => refresh.mutate()}
        disabled={refresh.isPending}
        aria-label="Refresh live feeds"
        className="h-[24px] rounded-[var(--radius-sm)] border border-console-line-2 px-2 text-[11px] text-console-ink-2 hover:text-console-ink disabled:opacity-50"
      >
        {refresh.isPending ? "Refreshing…" : "Refresh"}
      </button>
    </div>
  );
}
