import { beforeEach, describe, expect, it } from "vitest";
import {
  clearProfile,
  createEmptyDraft,
  loadProfile,
  saveProfile,
  validateProfile,
  type CitizenProfile,
} from "./profile";

function fullyValidProfile(): CitizenProfile {
  return {
    id: "profile-1",
    cityId: "tallinn",
    name: "Kadri Tamm",
    address: "Pikk tn 12",
    cellId: "cell-1",
    districtId: "district-1",
    outageGroup: "3.2",
    language: "et",
    householdSize: 3,
    medicalDependency: false,
    homeType: "flat",
    heating: "district",
    hasPV: false,
    pvKwp: null,
    hasBattery: false,
    batteryKwh: null,
    vehicle: null,
    v2g: null,
    demoPersonaId: null,
    profileToken: "tok-1",
    createdAt: "2026-09-16T00:00:00.000Z",
    updatedAt: "2026-09-16T00:00:00.000Z",
  };
}

beforeEach(() => {
  localStorage.clear();
});

describe("validateProfile", () => {
  it("reports errors for every required field missing from an empty draft", () => {
    const errors = validateProfile(createEmptyDraft());
    expect(errors.name).toBeDefined();
    expect(errors.address).toBeDefined();
    expect(errors.cellId).toBeDefined();
    expect(errors.districtId).toBeDefined();
    expect(errors.outageGroup).toBeDefined();
    expect(errors.homeType).toBeDefined();
    expect(errors.heating).toBeDefined();
  });

  it("returns no errors for a fully valid profile", () => {
    expect(validateProfile(fullyValidProfile())).toEqual({});
  });

  it("rejects a household size outside 1-20", () => {
    expect(validateProfile({ ...fullyValidProfile(), householdSize: 0 }).householdSize).toBeDefined();
    expect(validateProfile({ ...fullyValidProfile(), householdSize: 21 }).householdSize).toBeDefined();
    expect(validateProfile({ ...fullyValidProfile(), householdSize: 2.5 }).householdSize).toBeDefined();
  });

  it("requires pvKwp to be a positive number when hasPV is true", () => {
    const withPv = { ...fullyValidProfile(), hasPV: true, pvKwp: null };
    expect(validateProfile(withPv).pvKwp).toBeDefined();
    expect(validateProfile({ ...withPv, pvKwp: 6.0 }).pvKwp).toBeUndefined();
    expect(validateProfile({ ...withPv, pvKwp: -1 }).pvKwp).toBeDefined();
  });

  it("requires a city to be chosen", () => {
    expect(validateProfile({ ...fullyValidProfile(), cityId: "" }).cityId).toBeDefined();
    expect(validateProfile(fullyValidProfile()).cityId).toBeUndefined();
  });

  it("rejects a V2G reserve SoC outside 10-80", () => {
    const withV2g = {
      ...fullyValidProfile(),
      v2g: { participation: "always" as const, reserveSocPct: 5, optIn: true, notification: "push" as const, contactPreference: "push" as const },
    };
    expect(validateProfile(withV2g).v2gReserveSocPct).toBeDefined();
    expect(validateProfile({ ...withV2g, v2g: { ...withV2g.v2g, reserveSocPct: 90 } }).v2gReserveSocPct).toBeDefined();
    expect(validateProfile({ ...withV2g, v2g: { ...withV2g.v2g, reserveSocPct: 40 } }).v2gReserveSocPct).toBeUndefined();
  });
});

describe("loadProfile / saveProfile / clearProfile", () => {
  it("round-trips a profile through localStorage", () => {
    const profile = fullyValidProfile();
    saveProfile(profile);
    expect(loadProfile()).toEqual(profile);
  });

  it("returns null when nothing is stored", () => {
    expect(loadProfile()).toBeNull();
  });

  it("returns null when the stored JSON is corrupted", () => {
    localStorage.setItem("lumen.citizen.profile", "not json");
    expect(loadProfile()).toBeNull();
  });

  it("removes the stored profile on clearProfile", () => {
    saveProfile(fullyValidProfile());
    clearProfile();
    expect(loadProfile()).toBeNull();
  });

  it("returns null when the stored JSON doesn't look like a profile (item 20)", () => {
    localStorage.setItem("lumen.citizen.profile", JSON.stringify({ hello: "world" }));
    expect(loadProfile()).toBeNull();
  });

  it("returns null when a required field is the wrong type", () => {
    const corrupt = { ...fullyValidProfile(), householdSize: "three" };
    localStorage.setItem("lumen.citizen.profile", JSON.stringify(corrupt));
    expect(loadProfile()).toBeNull();
  });

  it("backfills cityId/profileToken for a profile saved before those fields existed (S8 city-picker round)", () => {
    const preS8 = fullyValidProfile() as unknown as Record<string, unknown>;
    delete preS8.cityId;
    delete preS8.profileToken;
    localStorage.setItem("lumen.citizen.profile", JSON.stringify(preS8));
    const loaded = loadProfile();
    expect(loaded?.cityId).toBe("tallinn");
    expect(loaded?.profileToken).toBeNull();
  });
});

describe("createEmptyDraft", () => {
  it("sets sensible defaults and a fresh id", () => {
    const draft = createEmptyDraft();
    expect(draft.id).toBeTruthy();
    expect(draft.cityId).toBe("tallinn");
    expect(draft.profileToken).toBeNull();
    expect(draft.householdSize).toBe(1);
    expect(draft.medicalDependency).toBe(false);
    expect(draft.hasPV).toBe(false);
    expect(draft.pvKwp).toBeNull();
    expect(draft.hasBattery).toBe(false);
    expect(draft.batteryKwh).toBeNull();
    expect(draft.vehicle).toBeNull();
    expect(draft.v2g).toBeNull();
    expect(draft.language).toBe("en");
  });
});
