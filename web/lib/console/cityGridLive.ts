import type { components } from "@/lib/api/types";

type CityGridLiveResponse = components["schemas"]["CityGridLiveResponse"];

export interface CityGridLiveStatus {
  available: boolean;
  /** Only set when `available` is false -- the calm, expected-demo-limitation copy for a city with
   * no live grid feed integrated yet, built from the API's own `tso`/`note` fields rather than a
   * generic error string. */
  message: string;
}

/** Every city but Tallinn returns `grid_live: null` today (no Fingrid/REE client integrated) --
 * this must read as a known, documented gap, not a fetch error, so the Elering tab and TopBar's
 * grid chip show the API's own explanation instead of a blank or broken card. */
export function cityGridLiveText(response: CityGridLiveResponse): CityGridLiveStatus {
  if (response.grid_live) return { available: true, message: "" };
  const who = response.tso ?? "this city";
  const note = response.note ?? "No live grid feed integrated yet.";
  return { available: false, message: `No live grid feed for ${who} yet — ${note}` };
}
