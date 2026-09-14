import { describe, expect, it } from "vitest";
import { feederId, selectionKey } from "./selection";

describe("feederId", () => {
  it("orders the pair so a|b and b|a collapse to the same key", () => {
    expect(feederId("kes-11", "kes-14")).toBe("kes-11|kes-14");
    expect(feederId("kes-14", "kes-11")).toBe("kes-11|kes-14");
  });
});

describe("selectionKey", () => {
  it("keys cell/site by kind+id and feeder by its normalised pair", () => {
    expect(selectionKey({ kind: "cell", id: "c1" })).toBe("cell:c1");
    expect(selectionKey({ kind: "site", id: "s1" })).toBe("site:s1");
    expect(selectionKey({ kind: "feeder", a: "b", b: "a" })).toBe("feeder:a|b");
  });
});
