import { beforeEach, describe, expect, it } from "vitest";
import { drainQueue, enqueueCheckin, peekQueue, type QueuedCheckin } from "./checkinQueue";

const NEED_HELP: QueuedCheckin = { cell_id: "c1", kind: "need_help", note: "no heat" };

beforeEach(() => localStorage.clear());

describe("checkinQueue", () => {
  it("starts empty", () => {
    expect(peekQueue()).toEqual([]);
  });

  it("enqueues and peeks without clearing", () => {
    enqueueCheckin(NEED_HELP);
    expect(peekQueue()).toEqual([NEED_HELP]);
    expect(peekQueue()).toEqual([NEED_HELP]); // peek is non-destructive
  });

  it("preserves order across multiple enqueues", () => {
    enqueueCheckin(NEED_HELP);
    enqueueCheckin({ cell_id: "c2", kind: "ok" });
    expect(peekQueue().map((c) => c.cell_id)).toEqual(["c1", "c2"]);
  });

  it("drainQueue returns everything and empties the queue", () => {
    enqueueCheckin(NEED_HELP);
    const drained = drainQueue();
    expect(drained).toEqual([NEED_HELP]);
    expect(peekQueue()).toEqual([]);
  });

  it("ignores a corrupted queue instead of throwing", () => {
    localStorage.setItem("lumen.citizen.checkin-queue", "not json");
    expect(peekQueue()).toEqual([]);
    localStorage.setItem("lumen.citizen.checkin-queue", JSON.stringify({ not: "an array" }));
    expect(peekQueue()).toEqual([]);
  });
});
