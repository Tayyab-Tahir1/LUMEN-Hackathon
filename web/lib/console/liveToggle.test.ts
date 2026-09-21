import { describe, expect, it } from "vitest";
import { formatFeedAge, isFeedStale, feedChipTone } from "./liveToggle";
import type { components } from "@/lib/api/types";

type LiveFeedStatus = components["schemas"]["LiveFeedStatus"];

describe("formatFeedAge", () => {
  it("formats sub-minute ages in seconds", () => {
    expect(formatFeedAge(0)).toBe("0 s");
    expect(formatFeedAge(42)).toBe("42 s");
    expect(formatFeedAge(59)).toBe("59 s");
  });

  it("formats sub-hour ages in minutes with one decimal", () => {
    expect(formatFeedAge(60)).toBe("1.0 min");
    expect(formatFeedAge(162)).toBe("2.7 min");
    expect(formatFeedAge(3_599)).toBe("60.0 min");
  });

  it("formats hour-scale ages in hours with one decimal", () => {
    expect(formatFeedAge(3_600)).toBe("1.0 h");
    expect(formatFeedAge(4_320)).toBe("1.2 h");
  });

  it("formats day-scale ages (24h+) in days with one decimal rather than triple-digit hours", () => {
    expect(formatFeedAge(86_400)).toBe("1.0 d");
    expect(formatFeedAge(608_040)).toBe("7.0 d");
  });

  it("reads a null age (never fetched) as 'never'", () => {
    expect(formatFeedAge(null)).toBe("never");
  });
});

describe("isFeedStale", () => {
  it("is not stale under the default 15-minute threshold", () => {
    expect(isFeedStale(60)).toBe(false);
    expect(isFeedStale(899)).toBe(false);
  });

  it("is stale at or beyond the default 15-minute threshold", () => {
    expect(isFeedStale(900)).toBe(true);
    expect(isFeedStale(3_542)).toBe(true);
  });

  it("honours a custom threshold", () => {
    expect(isFeedStale(120, 60)).toBe(true);
    expect(isFeedStale(30, 60)).toBe(false);
  });

  it("treats a null age (never fetched) as stale", () => {
    expect(isFeedStale(null)).toBe(true);
  });
});

describe("feedChipTone", () => {
  it("is good when ok and fresh", () => {
    const feed: LiveFeedStatus = { last_fetch: "x", age_s: 60, ok: true, stale: false };
    expect(feedChipTone(feed)).toBe("good");
  });

  it("is warn when ok but stale", () => {
    const feed: LiveFeedStatus = { last_fetch: "x", age_s: 3_600, ok: true, stale: true };
    expect(feedChipTone(feed)).toBe("warn");
  });

  it("is serious when the feed itself failed regardless of age", () => {
    const feed: LiveFeedStatus = { last_fetch: "x", age_s: 10, ok: false, stale: false };
    expect(feedChipTone(feed)).toBe("serious");
  });
});
