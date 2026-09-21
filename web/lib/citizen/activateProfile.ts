import { apiClient } from "@/lib/api/client";
import { EV_MODELS } from "./evModels";
import { clearProfile, loadProfile, saveProfile, type CitizenProfile } from "./profile";

/** Saves a profile locally (offline-first, works even if the API is unreachable), then mirrors it
 * to `POST /citizen/profiles` and adopts the server's `profile_id` as this profile's `id` so later
 * check-ins reference an id the console's Welfare tab can also resolve
 * (docs/briefs/S7-lumen-web.md addendum item 9). Never throws -- a mirror failure leaves the
 * locally-saved profile in place with its client-generated id, which is still fully usable offline. */
export async function activateProfile(profile: CitizenProfile): Promise<CitizenProfile> {
  saveProfile(profile);
  const evModel = profile.vehicle ? (EV_MODELS.find((m) => m.id === profile.vehicle!.modelId) ?? null) : null;
  try {
    const { data, error } = await apiClient.POST("/citizen/profiles", {
      // `CitizenProfileRequest` has no `city_id` field yet (checked the generated schema, S8
      // city-picker round) -- profile creation is still implicitly Tallinn-only server-side; the
      // onboarding UI's own `cityId` (address/district/cell resolution) is client-side only for now.
      body: {
        name: profile.name,
        address: profile.address,
        cell_id: profile.cellId,
        district_id: profile.districtId,
        outage_group: profile.outageGroup,
        language: profile.language,
        household_size: profile.householdSize,
        medical_dependency: profile.medicalDependency,
        home_type: profile.homeType,
        heating: profile.heating,
        has_pv: profile.hasPV,
        pv_kwp: profile.pvKwp,
        has_battery: profile.hasBattery,
        battery_kwh: profile.batteryKwh,
        // `evModel` resolves the vehicle's real make/model/battery/charger specs from
        // `evModels.ts` -- the server's `CitizenVehicleProfile` mirrors those fields so the
        // console's welfare/volunteer views can show a real car, not a blank one. A profile whose
        // `modelId` no longer resolves (catalog changed under it) is sent without a vehicle rather
        // than with fabricated specs.
        vehicle:
          profile.vehicle && evModel
            ? {
                model_id: evModel.id,
                make: evModel.make,
                model: evModel.model,
                year: profile.vehicle.year,
                battery_kwh: evModel.batteryKwh,
                ac_kw: evModel.acKw,
                dc_kw: evModel.dcKw,
                v2g_capable: evModel.v2gCapable,
                home_charger: profile.vehicle.homeCharger,
                usual_departure_time: profile.vehicle.usualDepartureTime,
                min_soc_at_departure_pct: profile.vehicle.minSocAtDeparturePct,
              }
            : null,
        v2g: profile.v2g
          ? {
              participation: profile.v2g.participation,
              reserve_soc_pct: profile.v2g.reserveSocPct,
              opt_in: profile.v2g.optIn,
              notification: profile.v2g.notification,
              contact_preference: profile.v2g.contactPreference,
            }
          : null,
      },
    });
    if (error || !data) return profile;
    // `profile_token` is issued ONCE here (S8 bug fix, Opus review CRITICAL #2) -- no other
    // endpoint, including a later `GET`, ever re-serves it, so this is the only place it can be
    // captured. Required to read/delete this profile or fetch its everyday-mode data later.
    const withServerId: CitizenProfile = { ...profile, id: data.profile_id, profileToken: data.profile_token };
    saveProfile(withServerId);
    return withServerId;
  } catch {
    return profile;
  }
}

/** "Delete my data" (Settings screen, S7 fix round item 11): clears the local copy immediately --
 * that's the part fully within this app's control -- then best-effort deletes the server-mirrored
 * copy. A mirror-delete failure (offline, server restarted) doesn't block the local delete, since
 * from this resident's device the data is already gone either way.
 *
 * Reads the profile's own `profileToken` BEFORE clearing the local copy (S8 bug fix, Opus review
 * CRITICAL #2 requires `X-Profile-Token` on delete) -- `clearProfile()` must still run first from
 * the caller's perspective (the local data is gone immediately either way), so the token is read
 * into a local variable ahead of it rather than reordering the resilience guarantee itself. A
 * profile saved before this field existed has `profileToken: null` (`loadProfile`'s backfill) --
 * the server treats a missing header the same as an already-gone profile: no token required. */
export async function deleteProfile(profileId: string): Promise<void> {
  const token = loadProfile()?.profileToken ?? null;
  clearProfile();
  try {
    await apiClient.DELETE("/citizen/profiles/{profile_id}", {
      params: { path: { profile_id: profileId }, header: { "x-profile-token": token } },
    });
  } catch {
    // Best-effort -- see docstring.
  }
}
