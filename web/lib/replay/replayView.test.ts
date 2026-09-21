import { describe, expect, it } from "vitest";
import { REPLAY_FIXTURES } from "@/lib/api/fixtures/s8/replays";
import { deltaCardText, survivalRunwayRows, seriesToCapacityPoints, narrativeSourceLine } from "./replayView";

const coldsnap = REPLAY_FIXTURES.tallinn_coldsnap;
const valencia = REPLAY_FIXTURES.valencia_blackout;

describe("deltaCardText", () => {
  it("picks the tier with the largest survival delta for the headline (docs brief: '+X h T survival')", () => {
    const text = deltaCardText(coldsnap.deltas, coldsnap.as_happened.kpis, coldsnap.with_lumen.kpis);
    // T0D has the biggest delta in the coldsnap fixture (60.5h) — not T0 (0h), so the headline must
    // not hardcode "T0" the way the brief's example prose does. T0-D IS the leading tier here, so
    // there's no separate "· +X h T0-D" clause to append -- it's already the headline number.
    expect(text.survival).toBe("+61 h T0-D survival");
    // Headline is keyed on unserved_essential_kwh (118,000), not the combined unserved_kwh
    // (128,340) -- first-round correction after the essential/comfort split shipped.
    expect(text.essentialServed).toEqual({ text: "+118.0 MWh essential load served", isNegative: false });
    expect(text.comfortUnserved).toBe("−10.3 MWh comfort unserved");
    expect(text.sheltered).toBe("4,200 people-hours sheltered");
  });

  it("formats a negative-looking delta as zero rather than a bogus sign flip when nothing improved", () => {
    const flat = {
      survival_hours_by_tier: { T0D: 0, T0: 0 },
      unserved_essential_kwh: 0,
      unserved_comfort_kwh: 0,
      people_hours_sheltered: 0,
      unserved_essential_value_eur: 0,
    };
    const text = deltaCardText(flat, { people_hours_sheltered: 0 }, { people_hours_sheltered: 0 });
    expect(text.survival).toBe("+0 h T0-D survival");
    expect(text.essentialServed).toEqual({ text: "+0.0 MWh essential load served", isNegative: false });
    expect(text.comfortUnserved).toBeNull();
  });

  it("flags a negative unserved-essential delta honestly as 'worse' (second-round headline: essential load served, not the old combined-unserved framing)", () => {
    const deltas = {
      survival_hours_by_tier: { T0D: 1 },
      unserved_essential_kwh: -900,
      unserved_comfort_kwh: 0,
      people_hours_sheltered: 0,
      unserved_essential_value_eur: 0,
    };
    const text = deltaCardText(deltas, { people_hours_sheltered: 0 }, { people_hours_sheltered: 0 });
    expect(text.essentialServed).toEqual({ text: "−0.9 MWh essential load served — worse", isNegative: true });
  });

  it("frames a worse comfort delta as a deliberate trade when essential improved (Valencia: +40.4 MWh essential traded against -41.3 MWh comfort, a correct priority call, not a worse outcome)", () => {
    const deltas = {
      survival_hours_by_tier: { T0D: 1 },
      unserved_essential_kwh: 40_400,
      unserved_comfort_kwh: -41_300,
      people_hours_sheltered: 0,
      unserved_essential_value_eur: 0,
    };
    const text = deltaCardText(deltas, { people_hours_sheltered: 0 }, { people_hours_sheltered: 0 });
    expect(text.essentialServed).toEqual({ text: "+40.4 MWh essential load served", isNegative: false });
    expect(text.comfortUnserved).toBe("comfort load shed: +41.3 MWh, traded for essential");
  });

  it("does not frame a worse comfort delta as a trade when essential also got worse (nothing to point to)", () => {
    const deltas = {
      survival_hours_by_tier: { T0D: 1 },
      unserved_essential_kwh: -5_000,
      unserved_comfort_kwh: -2_000,
      people_hours_sheltered: 0,
      unserved_essential_value_eur: 0,
    };
    const text = deltaCardText(deltas, { people_hours_sheltered: 0 }, { people_hours_sheltered: 0 });
    expect(text.comfortUnserved).toBe("comfort load shed: +2.0 MWh — worse");
  });

  it("appends the T0-D delta next to the biggest-delta tier when a different tier leads (pitch-slide follow-up: T0-D must never look neglected)", () => {
    const deltas = {
      survival_hours_by_tier: { T0D: 26.8, T0: 66, T1: 5, T2: 0, T3: 0, T4: 0 },
      unserved_essential_kwh: 1_716_300,
      unserved_comfort_kwh: 0,
      people_hours_sheltered: 500,
      unserved_essential_value_eur: 1000,
    };
    const text = deltaCardText(deltas, { people_hours_sheltered: 0 }, { people_hours_sheltered: 500 });
    expect(text.survival).toBe("+66 h T0 · +26.8 h T0-D survival");
  });

  it("omits the sheltered line entirely when both arms recorded zero people-hours sheltered (a map data gap, not a Lumen result)", () => {
    const deltas = {
      survival_hours_by_tier: { T0D: 1 },
      unserved_essential_kwh: 0,
      unserved_comfort_kwh: 0,
      people_hours_sheltered: 0,
      unserved_essential_value_eur: 0,
    };
    const text = deltaCardText(deltas, { people_hours_sheltered: 0 }, { people_hours_sheltered: 0 });
    expect(text.sheltered).toBeNull();
  });

  it("still shows a real '0 people-hours sheltered' line when only one arm is zero (not a data gap)", () => {
    const deltas = {
      survival_hours_by_tier: { T0D: 1 },
      unserved_essential_kwh: 0,
      unserved_comfort_kwh: 0,
      people_hours_sheltered: 0,
      unserved_essential_value_eur: 0,
    };
    const text = deltaCardText(deltas, { people_hours_sheltered: 50 }, { people_hours_sheltered: 50 });
    expect(text.sheltered).toBe("0 people-hours sheltered");
  });

  it("formats a positive avoided-essential-value as a plain improvement, keyed on the essential split not the combined figure", () => {
    const text = deltaCardText(coldsnap.deltas, coldsnap.as_happened.kpis, coldsnap.with_lumen.kpis);
    // coldsnap fixture: avoided_unserved_value_eur is 18,000 (combined) but unserved_essential_value_eur
    // is 17,000 -- the card must read the essential-only field, not the combined one.
    expect(text.avoidedEssentialValue).toEqual({ text: "+€17,000 avoided essential value", isNegative: false });
  });

  it("flags a negative avoided-essential-value honestly as 'worse' in red, never hidden (Valencia's fixture has both combined and essential negative)", () => {
    const text = deltaCardText(valencia.deltas, valencia.as_happened.kpis, valencia.with_lumen.kpis);
    expect(text.avoidedEssentialValue).toEqual({ text: "−€11,000 avoided essential value — worse", isNegative: true });
  });
});

describe("survivalRunwayRows", () => {
  it("returns one row per TIER_ORDER tier, baseline vs lumen tolerant survival hours", () => {
    const rows = survivalRunwayRows(coldsnap.as_happened, coldsnap.with_lumen, 72);
    expect(rows.map((r) => r.tier)).toEqual(["T0D", "T0", "T1", "T2", "T3", "T4"]);
    const t0d = rows.find((r) => r.tier === "T0D")!;
    expect(t0d.baselineHours).toBe(6);
    expect(t0d.lumenHours).toBe(66.5);
    expect(t0d.maxHours).toBe(72);
  });

  it("flags a tier that never breaches the horizon as a lower bound", () => {
    const rows = survivalRunwayRows(coldsnap.as_happened, coldsnap.with_lumen, 72);
    const t0 = rows.find((r) => r.tier === "T0")!;
    expect(t0.isLowerBound).toBe(true);
    const t1 = rows.find((r) => r.tier === "T1")!;
    expect(t1.isLowerBound).toBeFalsy();
  });
});

describe("seriesToCapacityPoints", () => {
  it("converts kW series to MW capacity-runway points on one axis", () => {
    const points = seriesToCapacityPoints(valencia.with_lumen.series);
    expect(points.length).toBe(valencia.with_lumen.series.length);
    const first = points[0];
    const src = valencia.with_lumen.series[0];
    expect(first.essentialDemandMw).toBeCloseTo((src.essential_served_kw + src.essential_shed_kw) / 1000, 6);
    expect(first.totalAvailableMw).toBeCloseTo((src.essential_served_kw + src.comfort_served_kw + src.grid_import_kw) / 1000, 6);
    expect(first.hour).toBe(src.tick / 4);
  });
});

describe("narrativeSourceLine", () => {
  it("includes the event date and the as-happened summary as the cited source", () => {
    const line = narrativeSourceLine(coldsnap.narrative);
    expect(line).toContain(coldsnap.narrative.event_date);
    expect(line).toContain(coldsnap.narrative.as_happened_summary);
  });
});

describe("fixture internal consistency (guards against the fixture drifting from its own deltas)", () => {
  it("tallinn_coldsnap unserved_kwh delta matches the sum of essential_shed_kwh_by_tier", () => {
    const baselineShed = coldsnap.as_happened.kpis.essential_shed_kwh_by_tier as Record<string, number>;
    const lumenShed = coldsnap.with_lumen.kpis.essential_shed_kwh_by_tier as Record<string, number>;
    const baselineSum = Object.values(baselineShed).reduce((s, v) => s + v, 0);
    const lumenSum = Object.values(lumenShed).reduce((s, v) => s + v, 0);
    expect(baselineSum - lumenSum).toBe(coldsnap.deltas.unserved_kwh);
  });
});
