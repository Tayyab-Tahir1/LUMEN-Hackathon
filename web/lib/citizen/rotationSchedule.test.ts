import { describe, expect, it } from "vitest";
import { blockAtTick, blocksToHourlyStrip, nextTransition, scheduleStateNoun } from "./rotationSchedule";
import { SCHEDULE_FIXTURE } from "@/lib/api/fixtures/s8/schedule";

const BLOCKS = SCHEDULE_FIXTURE.blocks; // 2h on / 2h off, starting "on", 5-min ticks (24 ticks/block)

describe("blockAtTick", () => {
  it("finds the block covering a given tick", () => {
    expect(blockAtTick(BLOCKS, 0)?.state).toBe("on");
    expect(blockAtTick(BLOCKS, 23)?.state).toBe("on");
    expect(blockAtTick(BLOCKS, 24)?.state).toBe("off");
    expect(blockAtTick(BLOCKS, 47)?.state).toBe("off");
    expect(blockAtTick(BLOCKS, 48)?.state).toBe("on");
  });

  it("returns null past the end of the schedule", () => {
    expect(blockAtTick(BLOCKS, 100_000)).toBeNull();
  });

  it("returns null for an empty block list", () => {
    expect(blockAtTick([], 0)).toBeNull();
  });
});

describe("blocksToHourlyStrip", () => {
  it("produces one state entry per hour, alternating every 2 hours", () => {
    const strip = blocksToHourlyStrip(BLOCKS, 8);
    expect(strip).toHaveLength(8);
    expect(strip.map((h) => h.state)).toEqual(["on", "on", "off", "off", "on", "on", "off", "off"]);
    expect(strip[0].hour).toBe(0);
    expect(strip[7].hour).toBe(7);
  });

  it("returns an empty strip for a zero-hour horizon", () => {
    expect(blocksToHourlyStrip(BLOCKS, 0)).toEqual([]);
  });

  it("windows the strip from a non-zero start tick", () => {
    const strip = blocksToHourlyStrip(BLOCKS, 4, 24); // starts mid "off" block (ticks 24-47)
    expect(strip.map((h) => h.state)).toEqual(["off", "off", "on", "on"]);
  });

  it("keeps a 'reduced' block distinct from 'on' or 'off' (S8 sim fix round 2: a tier_exempt cell -- essential still served, comfort cut -- must never collapse into either)", () => {
    const blocks = [
      { start_tick: 0, start_time: "t0", end_tick: 11, end_time: "t1", state: "on" as const, fraction_off_at_start: 0 },
      { start_tick: 12, start_time: "t1", end_tick: 23, end_time: "t2", state: "reduced" as const, fraction_off_at_start: 0.4 },
    ];
    const strip = blocksToHourlyStrip(blocks, 2);
    expect(strip.map((h) => h.state)).toEqual(["on", "reduced"]);
  });
});

describe("scheduleStateNoun", () => {
  it("phrases each of the three states distinctly", () => {
    expect(scheduleStateNoun("on")).toBe("power on");
    expect(scheduleStateNoun("reduced")).toBe("reduced service");
    expect(scheduleStateNoun("off")).toBe("outage");
  });
});

describe("nextTransition", () => {
  it("finds the next state change after the current tick", () => {
    expect(nextTransition(BLOCKS, 0)).toEqual({ tick: 24, toState: "off" });
    expect(nextTransition(BLOCKS, 23)).toEqual({ tick: 24, toState: "off" });
    expect(nextTransition(BLOCKS, 24)).toEqual({ tick: 48, toState: "on" });
  });

  it("returns null once past the last scheduled transition", () => {
    const lastTick = BLOCKS[BLOCKS.length - 1].end_tick;
    expect(nextTransition(BLOCKS, lastTick)).toBeNull();
  });
});
