import { describe, expect, it } from "vitest";
import { formatKw, formatSignedKw, formatMw, formatKwh, formatHours, formatPercent, formatHz, puToKv, formatTickClock } from "./format";

describe("formatKw", () => {
  it("rounds and adds thousands separators", () => {
    expect(formatKw(1634.4)).toBe("1,634 kW");
  });

  it("never shows '-0 kW' for a small negative value that rounds to zero — S6 fix round item 7", () => {
    expect(formatKw(-0.4)).toBe("0 kW");
    expect(formatKw(-0)).toBe("0 kW");
  });

  it("renders an unbounded or non-finite input as an em dash, not a raw float — S5 final round item 2", () => {
    expect(formatKw(Infinity)).toBe("—");
    expect(formatKw(NaN)).toBe("—");
    expect(formatKw(2e6)).toBe("—");
    expect(formatKw(null)).toBe("—");
    expect(formatKw(undefined)).toBe("—");
  });
});

describe("formatSignedKw", () => {
  it("prefixes a sign for a nonzero delta", () => {
    expect(formatSignedKw(120)).toBe("+120 kW");
    expect(formatSignedKw(-40)).toBe("-40 kW");
  });

  it("formats a value that rounds to zero as plain '0 kW', never '+0 kW' or '-0 kW' — S6 fix round item 7", () => {
    expect(formatSignedKw(0)).toBe("0 kW");
    expect(formatSignedKw(-0)).toBe("0 kW");
    expect(formatSignedKw(0.2)).toBe("0 kW");
    expect(formatSignedKw(-0.2)).toBe("0 kW");
  });

  it("renders an unbounded or non-finite input as an em dash", () => {
    expect(formatSignedKw(Infinity)).toBe("—");
    expect(formatSignedKw(null)).toBe("—");
  });
});

describe("formatMw", () => {
  it("shows exactly one decimal", () => {
    expect(formatMw(1102)).toBe("1.1 MW");
    expect(formatMw(90000)).toBe("90.0 MW");
  });

  it("renders an unbounded or non-finite input as an em dash", () => {
    expect(formatMw(Infinity)).toBe("—");
    expect(formatMw(2e6)).toBe("—");
  });
});

describe("formatKwh", () => {
  it("rounds to whole kWh", () => {
    expect(formatKwh(2899.9)).toBe("2,900 kWh");
  });

  it("renders an unbounded or non-finite input as an em dash", () => {
    expect(formatKwh(Infinity)).toBe("—");
    expect(formatKwh(2e6)).toBe("—");
  });
});

describe("formatHours", () => {
  it("rounds to whole hours", () => {
    expect(formatHours(71.6)).toBe("72 h");
  });

  it("renders non-finite, unbounded, or missing survival horizons as an em dash — S5 final round item 2 (\"fuel med 9937844823…h\")", () => {
    expect(formatHours(Infinity)).toBe("—");
    expect(formatHours(NaN)).toBe("—");
    expect(formatHours(9_937_844_823)).toBe("—");
    expect(formatHours(null)).toBe("—");
    expect(formatHours(undefined)).toBe("—");
  });
});

describe("formatPercent", () => {
  it("converts a fraction to a percentage string", () => {
    expect(formatPercent(0.627)).toBe("63 %");
    expect(formatPercent(0.627, 1)).toBe("62.7 %");
  });
});

describe("formatHz", () => {
  it("keeps two decimals", () => {
    expect(formatHz(49.982)).toBe("49.98 Hz");
  });
});

describe("puToKv", () => {
  it("converts per-unit voltage using the feeder's nominal voltage", () => {
    expect(puToKv(0.97, 20)).toBeCloseTo(19.4, 5);
  });
});

describe("formatTickClock", () => {
  it("maps tick 32 (15 min/tick) to 08:00", () => {
    expect(formatTickClock(32)).toBe("08:00");
  });

  it("wraps past a 96-tick day", () => {
    expect(formatTickClock(96)).toBe("00:00");
  });
});
