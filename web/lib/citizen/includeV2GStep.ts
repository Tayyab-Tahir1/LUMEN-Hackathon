import { EV_MODELS } from "./evModels";
import type { CitizenProfile } from "./profile";

/** Whether the V2G consent step/section applies: a vehicle is chosen and its model can actually
 * discharge. Shared between `OnboardingWizard.tsx` and `SettingsScreen.tsx` so both agree on when
 * V2G consent is even a relevant question. */
export function includeV2GStepFor(draft: Partial<CitizenProfile>): boolean {
  if (!draft.vehicle) return false;
  const model = EV_MODELS.find((m) => m.id === draft.vehicle!.modelId);
  return Boolean(model?.v2gCapable);
}
