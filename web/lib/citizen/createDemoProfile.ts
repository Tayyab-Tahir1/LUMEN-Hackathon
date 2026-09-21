import type { components } from "@/lib/api/types";
import { DEMO_PERSONA_SEEDS, type CitizenProfile } from "./profile";

type ConsumerPersonaResponse = components["schemas"]["ConsumerPersonaResponse"];
export type DemoPersonaId = keyof typeof DEMO_PERSONA_SEEDS;

/** "Load this profile" (docs/briefs/S7-lumen-web.md addendum item 10): turns one of the three demo
 * personas into a full `CitizenProfile` through the exact same shape onboarding produces, using the
 * live persona response for location (`cell_id`/`district_id`/`outage_group`) so a demo profile's
 * outage group always matches what the server actually assigned it. */
export function createDemoProfile(personaId: DemoPersonaId, persona: ConsumerPersonaResponse): CitizenProfile {
  const seed = DEMO_PERSONA_SEEDS[personaId];
  const now = new Date().toISOString();
  return {
    id: crypto.randomUUID(),
    cityId: "tallinn", // the three demo personas (sim/lumen_sim/api/personas.py) are Tallinn-only
    profileToken: null,
    name: seed.name,
    address: seed.address,
    cellId: persona.cell_id,
    districtId: persona.district_id,
    outageGroup: persona.outage_group,
    language: seed.language,
    householdSize: seed.householdSize,
    medicalDependency: seed.medicalDependency,
    homeType: seed.homeType,
    heating: seed.heating,
    hasPV: seed.hasPV,
    pvKwp: seed.pvKwp,
    hasBattery: seed.hasBattery,
    batteryKwh: seed.batteryKwh,
    vehicle: seed.vehicleModelId
      ? {
          modelId: seed.vehicleModelId,
          year: 2023,
          homeCharger: seed.vehicleHomeCharger,
          usualDepartureTime: "07:30",
          minSocAtDeparturePct: 30,
        }
      : null,
    v2g: seed.vehicleModelId
      ? { participation: seed.v2gParticipation, reserveSocPct: 30, optIn: true, notification: "in_app", contactPreference: "push" }
      : null,
    demoPersonaId: personaId,
    createdAt: now,
    updatedAt: now,
  };
}
