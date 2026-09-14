import { describe, expect, it } from "vitest";
import { watchlistRowsFromTick, severityLabel } from "./watchlist";
import type { TickRecord } from "@/lib/store/ringBuffer";

describe("watchlistRowsFromTick", () => {
  it("extracts signal:* keys, sorted worst-severity first", () => {
    const tick = { risk: { state: 1, degraded_mode: 0, "signal:cold_ramp": 2, "signal:cyber_recon": 4 } } as unknown as TickRecord;
    const rows = watchlistRowsFromTick(tick);
    expect(rows).toEqual([
      { signalId: "cyber_recon", severity: 4 },
      { signalId: "cold_ramp", severity: 2 },
    ]);
  });

  it("returns [] when there is no tick or no risk field", () => {
    expect(watchlistRowsFromTick(undefined)).toEqual([]);
    expect(watchlistRowsFromTick({} as TickRecord)).toEqual([]);
  });
});

describe("severityLabel", () => {
  it("maps ordinals to labels and clamps out-of-range values", () => {
    expect(severityLabel(0)).toBe("nominal");
    expect(severityLabel(4)).toBe("critical");
    expect(severityLabel(99)).toBe("critical");
    expect(severityLabel(-5)).toBe("nominal");
  });
});
