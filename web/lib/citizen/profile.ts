/**
 * Resident onboarding profile: what a citizen tells the PWA about their household, so it can show
 * relevant risk/readiness content and (if they opt in) offer their EV as a V2G resource. Persisted
 * client-side only -- there is no backend consumer profile store in this project.
 */

export type Language = "et" | "ru" | "en" | "uk";
export type HomeType = "flat" | "house";
export type Heating = "district" | "heat_pump" | "electric" | "gas";
export type HomeCharger = "none" | "ac11" | "ac22" | "bidirectional";
export type V2GParticipation = "home_only" | "crisis_only" | "always";
export type NotificationPermission = "push" | "in_app";
export type ContactPreference = "push" | "sms" | "call";

export interface CitizenVehicle {
  modelId: string; // EvModel.id
  year: number;
  homeCharger: HomeCharger;
  usualDepartureTime: string; // "HH:MM"
  minSocAtDeparturePct: number; // 0-100
}

export interface V2GConsent {
  participation: V2GParticipation;
  reserveSocPct: number; // 10-80
  optIn: boolean;
  notification: NotificationPermission;
  /** How Lumen should reach this resident about V2G-specific events (a dispatch about to start, a
   * reserve floor about to be touched) -- distinct from `notification`, which is the general
   * push/in-app channel for the rest of the app (S7 fix round item 12). */
  contactPreference: ContactPreference;
}

export interface CitizenProfile {
  id: string;
  /** Which committed city pack (`GET /cities`) this household's address/cell/district resolve
   * against -- S8 city-picker round: onboarding was Tallinn-only before Helsinki/Valencia packs
   * existed. Defaults to `"tallinn"` for every existing flow. */
  cityId: string;
  name: string;
  address: string;
  cellId: string;
  districtId: string;
  outageGroup: string;
  language: Language;
  householdSize: number;
  medicalDependency: boolean;
  homeType: HomeType;
  heating: Heating;
  hasPV: boolean;
  pvKwp: number | null;
  hasBattery: boolean;
  batteryKwh: number | null;
  vehicle: CitizenVehicle | null;
  v2g: V2GConsent | null;
  /** Set when this profile was created by "load this profile" from `/citizen/start` (one of
   * `sim/lumen_sim/api/personas.py`'s three ids) -- the everyday/crisis screens use it to prefer
   * the server-authoritative `GET /consumers/{persona}` payload over the client-side estimate
   * `lib/citizen/energyModel.ts` builds for a real onboarded household. `null` for everyone else. */
  demoPersonaId: string | null;
  /** The per-profile secret `POST /citizen/profiles` issues once (S8 bug fix, Opus review CRITICAL
   * #2 -- PII leak): must be echoed back as `X-Profile-Token` on `GET`/`DELETE
   * /citizen/profiles/{id}`, `GET .../everyday`, and any check-in carrying this `profile_id`. `null`
   * until the first successful server mirror (`activateProfile`), or for a profile saved before
   * this field existed. */
  profileToken: string | null;
  createdAt: string; // ISO
  updatedAt: string; // ISO
}

const LANGUAGES: Language[] = ["et", "ru", "en", "uk"];
const HOME_TYPES: HomeType[] = ["flat", "house"];
const HEATINGS: Heating[] = ["district", "heat_pump", "electric", "gas"];

export interface ProfileFieldErrors {
  [field: string]: string;
}

/** Validates a (possibly partial) draft profile. Empty object means no errors. */
export function validateProfile(profile: Partial<CitizenProfile>): ProfileFieldErrors {
  const errors: ProfileFieldErrors = {};

  if (!profile.cityId || profile.cityId.trim() === "") {
    errors.cityId = "Choose a city.";
  }

  if (!profile.name || profile.name.trim() === "") {
    errors.name = "Name is required.";
  } else if (profile.name.length > 80) {
    errors.name = "Name must be 80 characters or fewer.";
  }

  if (!profile.address || profile.address.trim() === "") {
    errors.address = "Address is required.";
  }

  if (!profile.cellId || profile.cellId.trim() === "") {
    errors.cellId = "A resilience cell must be resolved from the address.";
  }

  if (!profile.districtId || profile.districtId.trim() === "") {
    errors.districtId = "A district is required.";
  }

  if (!profile.outageGroup || profile.outageGroup.trim() === "") {
    errors.outageGroup = "An outage group must be resolved from the cell.";
  }

  if (profile.language === undefined || !LANGUAGES.includes(profile.language)) {
    errors.language = "Choose a supported language.";
  }

  if (
    profile.householdSize === undefined ||
    !Number.isInteger(profile.householdSize) ||
    profile.householdSize < 1 ||
    profile.householdSize > 20
  ) {
    errors.householdSize = "Household size must be an integer between 1 and 20.";
  }

  if (profile.homeType === undefined || !HOME_TYPES.includes(profile.homeType)) {
    errors.homeType = "Choose a home type.";
  }

  if (profile.heating === undefined || !HEATINGS.includes(profile.heating)) {
    errors.heating = "Choose a heating type.";
  }

  if (profile.hasPV && !(typeof profile.pvKwp === "number" && profile.pvKwp > 0)) {
    errors.pvKwp = "PV capacity (kWp) must be a positive number.";
  }

  if (profile.hasBattery && !(typeof profile.batteryKwh === "number" && profile.batteryKwh > 0)) {
    errors.batteryKwh = "Battery capacity (kWh) must be a positive number.";
  }

  if (profile.vehicle) {
    if (!profile.vehicle.modelId || profile.vehicle.modelId.trim() === "") {
      errors.vehicleModelId = "Choose a vehicle model.";
    }
    if (profile.vehicle.year < 2010 || profile.vehicle.year > 2027) {
      errors.vehicleYear = "Vehicle year must be between 2010 and 2027.";
    }
    if (profile.vehicle.minSocAtDeparturePct < 0 || profile.vehicle.minSocAtDeparturePct > 100) {
      errors.vehicleMinSocAtDeparturePct = "Minimum departure SoC must be between 0 and 100.";
    }
  }

  if (profile.v2g) {
    if (profile.v2g.reserveSocPct < 10 || profile.v2g.reserveSocPct > 80) {
      errors.v2gReserveSocPct = "Reserve SoC must be between 10 and 80.";
    }
  }

  return errors;
}

const STORAGE_KEY = "lumen.citizen.profile";

/** Runtime boundary check (S7 fix round item 20): localStorage content isn't typechecked, so a
 * stale shape from a previous build (a missing field after a schema change, or truly arbitrary
 * JSON) must not be trusted as a `CitizenProfile` just because `JSON.parse` succeeded. Checks the
 * handful of fields the app actually branches on; `validateProfile` already covers value ranges
 * for the fields a user can edit.
 *
 * Deliberately does NOT require `cityId`/`profileToken` (S8 city-picker round): a profile saved
 * before those fields existed is still a perfectly good profile, not a corrupt one -- `loadProfile`
 * backfills both with safe defaults below rather than this guard rejecting the whole thing and
 * silently signing a real resident out of their own saved data. */
function isStoredProfileShape(value: unknown): value is CitizenProfile {
  if (typeof value !== "object" || value === null) return false;
  const p = value as Record<string, unknown>;
  return (
    typeof p.id === "string" &&
    typeof p.name === "string" &&
    typeof p.cellId === "string" &&
    typeof p.districtId === "string" &&
    typeof p.outageGroup === "string" &&
    typeof p.householdSize === "number" &&
    typeof p.medicalDependency === "boolean" &&
    typeof p.hasPV === "boolean" &&
    typeof p.hasBattery === "boolean" &&
    (p.vehicle === null || typeof p.vehicle === "object") &&
    (p.v2g === null || typeof p.v2g === "object")
  );
}

/** Reads the stored profile. Returns null on any failure (no storage, private browsing, corrupt
 * JSON, or a shape that doesn't look like a `CitizenProfile` any more). Backfills `cityId`/
 * `profileToken` for a profile saved before those fields existed -- see `isStoredProfileShape`. */
export function loadProfile(): CitizenProfile | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw === null) return null;
    const parsed: unknown = JSON.parse(raw);
    if (!isStoredProfileShape(parsed)) return null;
    const raw2 = parsed as unknown as Record<string, unknown>;
    return {
      ...parsed,
      cityId: typeof raw2.cityId === "string" ? raw2.cityId : "tallinn",
      profileToken: typeof raw2.profileToken === "string" ? raw2.profileToken : null,
    };
  } catch {
    return null;
  }
}

/** Persists the profile. Silently no-ops on failure so a storage error never breaks the UI. */
export function saveProfile(profile: CitizenProfile): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(profile));
  } catch {
    // Ignored: private browsing, quota exceeded, or localStorage unavailable.
  }
}

/** Clears the stored profile. Silently no-ops on failure. */
export function clearProfile(): void {
  try {
    localStorage.removeItem(STORAGE_KEY);
  } catch {
    // Ignored, see saveProfile.
  }
}

/** A fresh onboarding draft: only an id and timestamps are set, plus the low-friction defaults. */
export function createEmptyDraft(): Partial<CitizenProfile> {
  const now = new Date().toISOString();
  return {
    id: crypto.randomUUID(),
    createdAt: now,
    updatedAt: now,
    cityId: "tallinn",
    profileToken: null,
    householdSize: 1,
    medicalDependency: false,
    hasPV: false,
    pvKwp: null,
    hasBattery: false,
    batteryKwh: null,
    vehicle: null,
    v2g: null,
    demoPersonaId: null,
    language: "en",
  };
}

// cellId/districtId/outageGroup/id are deliberately excluded: they come from the live
// GET /consumers/{persona} response and crypto.randomUUID() at the call site, not from a static seed.
export interface DemoPersonaSeed {
  id: string;
  name: string;
  address: string;
  districtName: string;
  language: Language;
  householdSize: number;
  medicalDependency: boolean;
  homeType: HomeType;
  heating: Heating;
  hasPV: boolean;
  pvKwp: number | null;
  hasBattery: boolean;
  batteryKwh: number | null;
  vehicleModelId: string | null;
  vehicleHomeCharger: HomeCharger;
  v2gParticipation: V2GParticipation;
}

// Matches sim/lumen_sim/api/personas.py's PERSONAS keys and labels exactly.
export const DEMO_PERSONA_SEEDS: Record<
  "family_kesklinn" | "ev_owner_lasnamae" | "prosumer_pirita",
  DemoPersonaSeed
> = {
  family_kesklinn: {
    id: "family_kesklinn",
    name: "Kadri Tamm",
    address: "Pikk tn 12",
    districtName: "Kesklinn",
    language: "et",
    householdSize: 3,
    medicalDependency: false,
    homeType: "flat",
    heating: "district",
    hasPV: false,
    pvKwp: null,
    hasBattery: false,
    batteryKwh: null,
    vehicleModelId: null,
    vehicleHomeCharger: "none",
    v2gParticipation: "home_only",
  },
  ev_owner_lasnamae: {
    id: "ev_owner_lasnamae",
    name: "Marek Kask",
    address: "Mustakivi tee 5",
    districtName: "Lasnamäe",
    language: "et",
    householdSize: 2,
    medicalDependency: false,
    homeType: "flat",
    heating: "district",
    hasPV: false,
    pvKwp: null,
    hasBattery: false,
    batteryKwh: null,
    vehicleModelId: "hyundai-ioniq-5",
    vehicleHomeCharger: "ac11",
    v2gParticipation: "crisis_only",
  },
  prosumer_pirita: {
    id: "prosumer_pirita",
    name: "Liisa Org",
    address: "Rummu tee 8",
    districtName: "Pirita",
    language: "en",
    householdSize: 4,
    medicalDependency: false,
    homeType: "house",
    heating: "heat_pump",
    hasPV: true,
    pvKwp: 6.0,
    hasBattery: false,
    batteryKwh: null,
    vehicleModelId: null,
    vehicleHomeCharger: "none",
    v2gParticipation: "always",
  },
};
