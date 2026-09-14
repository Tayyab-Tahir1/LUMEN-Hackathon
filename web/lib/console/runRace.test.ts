import { describe, expect, it } from "vitest";
import { resolveRunCreationRace } from "./runRace";

describe("resolveRunCreationRace", () => {
  it("adopts the response when it's still the latest in-flight request", () => {
    expect(resolveRunCreationRace(2, 2, "run-b")).toEqual({ adopt: true });
  });

  it("does not adopt a superseded response, and flags its run id for release — S5 final round item 2 (A→B→C leaking B's concurrency slot)", () => {
    // B's response (requestId 2) lands after C already became the latest (requestId 3).
    expect(resolveRunCreationRace(2, 3, "run-b")).toEqual({ adopt: false, releaseRunId: "run-b" });
  });
});
