import { describe, expect, it } from "vitest";
import { cityGridLiveText } from "./cityGridLive";

describe("cityGridLiveText", () => {
  it("reports available with no message when the city has a real grid_live snapshot (Tallinn)", () => {
    const status = cityGridLiveText({
      city_id: "tallinn",
      tso: "Elering",
      grid_live: {
        fetched_at: "2026-09-20T10:00:00Z",
        timestamp: "2026-09-20T09:45:00Z",
        frequency_hz: 50.0,
        production_mw: 484.33,
        consumption_mw: 662.76,
        balance_mw: -178.44,
        nps_price_eur_per_mwh: 104.33,
      },
      note: null,
    });
    expect(status).toEqual({ available: true, message: "" });
  });

  it("builds a calm, non-error message from the API's own tso/note when grid_live is null", () => {
    const status = cityGridLiveText({
      city_id: "helsinki",
      tso: "Fingrid",
      grid_live: null,
      note: "Live grid telemetry (frequency/balance/spot price) is Estonia-only (Elering); no equivalent feed is integrated for this city yet.",
    });
    expect(status).toEqual({
      available: false,
      message:
        "No live grid feed for Fingrid yet — Live grid telemetry (frequency/balance/spot price) is Estonia-only (Elering); no equivalent feed is integrated for this city yet.",
    });
  });

  it("falls back to generic wording if tso/note are ever both null", () => {
    const status = cityGridLiveText({ city_id: "valencia", tso: null, grid_live: null, note: null });
    expect(status.available).toBe(false);
    expect(status.message).toBe("No live grid feed for this city yet — No live grid feed integrated yet.");
  });
});
