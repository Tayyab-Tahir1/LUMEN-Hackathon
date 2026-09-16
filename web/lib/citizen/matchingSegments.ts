import type { CitizenProfile } from "./profile";

/** The `AlertRequest.segment` strings (`lib/console/alertSegment.ts`'s vocabulary) that address
 * this profile, so the citizen inbox can filter the flat `GET /alerts` list (which has no
 * per-recipient targeting) down to what actually applies to this resident. */
export function matchingSegmentsForProfile(profile: CitizenProfile): string[] {
  const segments = [`cell:${profile.cellId}`, `group:${profile.outageGroup}`];
  if (profile.medicalDependency) segments.push("vulnerable");
  if (profile.vehicle) segments.push("ev_owners");
  return segments;
}
