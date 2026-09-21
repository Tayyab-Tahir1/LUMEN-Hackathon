import { formatFeedAge, isFeedStale } from "./liveToggle";

export interface DataFeedInput {
  ageS: number | null;
  ok: boolean;
}

export interface DataStatusInput {
  /** `false` for every city but Tallinn today (`GET /cities/{id}/grid-live`'s `grid_live` is
   * `null`) -- when false, `elering` is irrelevant (there's nothing to check) and the button reads
   * this honestly rather than showing a stale/meaningless age. */
  cityHasGridFeed: boolean;
  elering: DataFeedInput | null;
  weather: DataFeedInput | null;
  /** `elering.live_mode` -- set once a live refresh has ever succeeded this process. */
  liveMode: boolean;
}

export interface DataButtonStatus {
  text: string;
  tone: "good" | "warn" | "default";
}

/**
 * The TopBar "Data" popover button's own worst-status label (supervisor follow-up: consolidating
 * the feed chips/Refresh/baseline/overlay-summary controls that were individually overflowing the
 * bar into one button + panel). Priority, worst first: no grid feed at all for this city > a stale
 * or failed feed > live > an ordinary fresh snapshot -- a mentor glancing at the bar should see the
 * worst thing going on, not "live" while a feed underneath it is actually stuck.
 */
export function dataButtonStatus({ cityHasGridFeed, elering, weather, liveMode }: DataStatusInput): DataButtonStatus {
  if (!cityHasGridFeed) return { text: "Data · no grid feed", tone: "warn" };

  const feeds = [elering, weather].filter((f): f is DataFeedInput => f != null);
  const anyFailed = feeds.some((f) => !f.ok);
  const worstAge = feeds.reduce<number | null>((worst, f) => {
    if (f.ageS == null) return null; // "never fetched" is worse than any finite age
    if (worst == null) return worst; // already "never" -- stays the worst
    return Math.max(worst, f.ageS);
  }, feeds.length ? 0 : null);
  const anyStale = feeds.some((f) => isFeedStale(f.ageS));

  if (anyFailed || anyStale) {
    return { text: `Data · snapshot ${formatFeedAge(worstAge)} old`, tone: "warn" };
  }
  if (liveMode) return { text: "Data · live", tone: "good" };
  return { text: "Data · snapshot", tone: "default" };
}
