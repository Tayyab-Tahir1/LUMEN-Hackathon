import { describe, expect, it } from "vitest";
import { dataButtonStatus } from "./dataStatus";

describe("dataButtonStatus", () => {
  it("reads 'no grid feed' for a city with none, regardless of the (irrelevant) elering/weather state", () => {
    const status = dataButtonStatus({ cityHasGridFeed: false, elering: null, weather: null, liveMode: false });
    expect(status).toEqual({ text: "Data · no grid feed", tone: "warn" });
  });

  it("reads 'live' when the city has a grid feed, both feeds are fresh, and live mode is on", () => {
    const status = dataButtonStatus({
      cityHasGridFeed: true,
      elering: { ageS: 60, ok: true },
      weather: { ageS: 90, ok: true },
      liveMode: true,
    });
    expect(status).toEqual({ text: "Data · live", tone: "good" });
  });

  it("reads a plain 'snapshot' (no age) when fresh but never put into live mode", () => {
    const status = dataButtonStatus({
      cityHasGridFeed: true,
      elering: { ageS: 60, ok: true },
      weather: { ageS: 90, ok: true },
      liveMode: false,
    });
    expect(status).toEqual({ text: "Data · snapshot", tone: "default" });
  });

  it("reads the worst (oldest) feed's age once either feed is stale, even if live mode is on", () => {
    const status = dataButtonStatus({
      cityHasGridFeed: true,
      elering: { ageS: 608_040, ok: true }, // 7.0 d
      weather: { ageS: 60, ok: true },
      liveMode: true,
    });
    expect(status).toEqual({ text: "Data · snapshot 7.0 d old", tone: "warn" });
  });

  it("reads 'never' as the worst possible age when a feed has no snapshot at all", () => {
    const status = dataButtonStatus({
      cityHasGridFeed: true,
      elering: { ageS: null, ok: true },
      weather: { ageS: 60, ok: true },
      liveMode: true,
    });
    expect(status).toEqual({ text: "Data · snapshot never old", tone: "warn" });
  });

  it("is warn on a failed feed even if its last-good snapshot age looks fresh", () => {
    const status = dataButtonStatus({
      cityHasGridFeed: true,
      elering: { ageS: 30, ok: false },
      weather: { ageS: 30, ok: true },
      liveMode: false,
    });
    expect(status.tone).toBe("warn");
  });
});
