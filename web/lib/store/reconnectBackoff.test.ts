import { describe, expect, it } from "vitest";
import { nextBackoffDelayMs } from "./reconnectBackoff";

describe("nextBackoffDelayMs", () => {
  it("doubles each attempt starting at 500ms", () => {
    expect(nextBackoffDelayMs(0)).toBe(500);
    expect(nextBackoffDelayMs(1)).toBe(1000);
    expect(nextBackoffDelayMs(2)).toBe(2000);
    expect(nextBackoffDelayMs(3)).toBe(4000);
  });

  it("caps at 10s", () => {
    expect(nextBackoffDelayMs(10)).toBe(10_000);
    expect(nextBackoffDelayMs(100)).toBe(10_000);
  });

  it("treats negative attempts as attempt 0", () => {
    expect(nextBackoffDelayMs(-1)).toBe(500);
  });
});
