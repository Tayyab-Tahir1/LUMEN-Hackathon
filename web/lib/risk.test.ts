import { describe, expect, it } from "vitest";
import { riskStateFromOrdinal, modeForRiskState } from "./risk";

describe("riskStateFromOrdinal", () => {
  it("maps ordinals per sim/lumen_sim/risk/state_machine.py's RiskState enum order", () => {
    expect(riskStateFromOrdinal(0)).toBe("normal");
    expect(riskStateFromOrdinal(1)).toBe("watch");
    expect(riskStateFromOrdinal(2)).toBe("warning");
    expect(riskStateFromOrdinal(3)).toBe("readiness");
    expect(riskStateFromOrdinal(4)).toBe("emergency");
    expect(riskStateFromOrdinal(5)).toBe("restoration");
  });

  it("defaults to normal when the ordinal is missing", () => {
    expect(riskStateFromOrdinal(undefined)).toBe("normal");
  });
});

describe("modeForRiskState", () => {
  it("uses the normal layout for Normal, Watch and Restoration", () => {
    expect(modeForRiskState("normal")).toBe("normal");
    expect(modeForRiskState("watch")).toBe("normal");
    expect(modeForRiskState("restoration")).toBe("normal");
  });

  it("uses the emergency layout for Warning and above", () => {
    expect(modeForRiskState("warning")).toBe("emergency");
    expect(modeForRiskState("readiness")).toBe("emergency");
    expect(modeForRiskState("emergency")).toBe("emergency");
  });
});
