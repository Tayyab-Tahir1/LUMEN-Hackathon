import { beforeEach, describe, expect, it } from "vitest";
import { clearDraft, loadDraft, saveDraft } from "./onboardingDraft";

const KEY = "lumen.citizen.onboarding-draft";

beforeEach(() => localStorage.clear());

describe("saveDraft / loadDraft / clearDraft", () => {
  it("round-trips a partial draft", () => {
    saveDraft({ name: "Kati", householdSize: 2 });
    expect(loadDraft()).toEqual({ name: "Kati", householdSize: 2 });
  });

  it("returns null when nothing is stored", () => {
    expect(loadDraft()).toBeNull();
  });

  it("returns null for corrupted JSON", () => {
    localStorage.setItem(KEY, "not json");
    expect(loadDraft()).toBeNull();
  });

  it("returns null when the stored value isn't a plain object (item 20)", () => {
    localStorage.setItem(KEY, JSON.stringify([1, 2, 3]));
    expect(loadDraft()).toBeNull();
    localStorage.setItem(KEY, JSON.stringify("just a string"));
    expect(loadDraft()).toBeNull();
  });

  it("removes the draft on clearDraft", () => {
    saveDraft({ name: "Kati" });
    clearDraft();
    expect(loadDraft()).toBeNull();
  });
});
