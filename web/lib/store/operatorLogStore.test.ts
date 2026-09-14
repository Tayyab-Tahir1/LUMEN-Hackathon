import { describe, expect, it } from "vitest";
import { entriesForRun, entriesForCell, type OperatorLogEntry } from "./operatorLogStore";

const entries: OperatorLogEntry[] = [
  { id: "1", runId: "run-a", cellId: "c1", tick: 1, kind: "cell_shed", detail: "shed c1", at: "t1" },
  { id: "2", runId: "run-a", cellId: "c2", tick: 2, kind: "cell_restore", detail: "restore c2", at: "t2" },
  { id: "3", runId: "run-b", cellId: "c1", tick: 3, kind: "cell_shed", detail: "shed c1", at: "t3" },
];

describe("entriesForRun", () => {
  it("filters to the given run id", () => {
    expect(entriesForRun(entries, "run-a").map((e) => e.id)).toEqual(["1", "2"]);
  });

  it("returns [] for a null run id", () => {
    expect(entriesForRun(entries, null)).toEqual([]);
  });
});

describe("entriesForCell", () => {
  it("filters to the given run AND cell", () => {
    expect(entriesForCell(entries, "run-a", "c1").map((e) => e.id)).toEqual(["1"]);
    expect(entriesForCell(entries, "run-b", "c1").map((e) => e.id)).toEqual(["3"]);
  });
});
