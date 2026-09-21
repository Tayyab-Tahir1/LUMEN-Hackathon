"use client";

import { Stat } from "@/components/ui/Stat";
import { useCityGridLiveQuery } from "@/lib/api/queries";
import { useLiveStatusQuery } from "@/lib/api/queriesS8/live";
import { formatHz, formatMw } from "@/lib/format";
import { formatFeedAge } from "@/lib/console/liveToggle";
import { cityGridLiveText } from "@/lib/console/cityGridLive";

interface EleringLiveTabProps {
  cityId: string;
}

/** Normal-mode "Elering live" tab: per-city grid snapshot (`GET /cities/{city_id}/grid-live`) --
 * a real Elering system+price reading for Tallinn, a calm "no live feed yet" notice (this city's
 * real TSO name + the API's own explanation) for every other city, never an error card (S8 city
 * picker follow-up item 2). Tallinn also gets the S8 live-toggle's fetch timestamp/age for that
 * same feed (docs/briefs/S8-lumen-web.md item 2) -- `/live/status`'s `elering` feed is inherently
 * Estonia-only, so that line is meaningless for any other city and is gated accordingly. */
export function EleringLiveTab({ cityId }: EleringLiveTabProps) {
  const { data: cityGrid, isLoading } = useCityGridLiveQuery(cityId);
  const { data: liveStatus } = useLiveStatusQuery();
  if (isLoading || !cityGrid) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">Loading grid snapshot…</p>;
  }
  const status = cityGridLiveText(cityGrid);
  if (!status.available || !cityGrid.grid_live) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">{status.message}</p>;
  }
  const data = cityGrid.grid_live;
  return (
    <div className="flex flex-col gap-2 p-3">
      {liveStatus && cityId === "tallinn" && (
        <p className="text-[10.5px] text-console-ink-3">
          Fetched {liveStatus.elering.last_fetch ? `${new Date(liveStatus.elering.last_fetch).toISOString().replace("T", " ").slice(0, 16)}Z` : "never"}{" "}
          · age {formatFeedAge(liveStatus.elering.age_s)}
          {liveStatus.elering.live_mode ? " · live mode on" : ""}
        </p>
      )}
      <div className="grid grid-cols-5 gap-4">
        <Stat label="Frequency" value={formatHz(data.frequency_hz)} tone={Math.abs(data.frequency_hz - 50) > 0.1 ? "warn" : "good"} />
        <Stat label="Production" value={formatMw(data.production_mw * 1000)} />
        <Stat label="Consumption" value={formatMw(data.consumption_mw * 1000)} />
        <Stat label="Balance" value={formatMw(data.balance_mw * 1000)} tone={data.balance_mw < 0 ? "serious" : "default"} />
        <Stat label="NPS price" value={data.nps_price_eur_per_mwh != null ? `${data.nps_price_eur_per_mwh.toFixed(1)} €/MWh` : "—"} />
      </div>
    </div>
  );
}
