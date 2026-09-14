import { describe, expect, it } from "vitest";
import { isDegraded } from "./degraded";
import type { TickRecord } from "@/lib/store/ringBuffer";

describe("isDegraded", () => {
  it("is false with no tick or no risk field", () => {
    expect(isDegraded(undefined)).toBe(false);
    expect(isDegraded({} as TickRecord)).toBe(false);
  });

  it("is false when degraded_mode is 0", () => {
    expect(isDegraded({ risk: { degraded_mode: 0 } } as unknown as TickRecord)).toBe(false);
  });

  it("is true when degraded_mode is 1", () => {
    expect(isDegraded({ risk: { degraded_mode: 1 } } as unknown as TickRecord)).toBe(true);
  });
});
