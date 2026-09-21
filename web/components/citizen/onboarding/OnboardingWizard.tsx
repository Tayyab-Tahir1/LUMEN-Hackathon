"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { LumenMark } from "@/components/ui/LumenMark";
import { activateProfile } from "@/lib/citizen/activateProfile";
import { includeV2GStepFor } from "@/lib/citizen/includeV2GStep";
import { clearDraft, loadDraft, saveDraft } from "@/lib/citizen/onboardingDraft";
import { createEmptyDraft, validateProfile, type CitizenProfile } from "@/lib/citizen/profile";
import { ProgressDots } from "../ui/ProgressDots";
import { StepHomeEnergy } from "./StepHomeEnergy";
import { StepProfile } from "./StepProfile";
import { StepSummary } from "./StepSummary";
import { StepV2G } from "./StepV2G";
import { StepVehicle } from "./StepVehicle";

// Field keys each step is responsible for — only these are checked before "Next" advances, so an
// error on a later step never blocks an earlier one.
const STEP_FIELD_KEYS = [
  ["cityId", "name", "address", "cellId", "districtId", "outageGroup", "language", "householdSize"],
  ["homeType", "heating", "pvKwp", "batteryKwh"],
  ["vehicleModelId", "vehicleYear", "vehicleMinSocAtDeparturePct"],
  ["v2gReserveSocPct"],
] as const;

/** `/citizen/onboarding` (docs/briefs/S7-lumen-web.md addendum item 8): multi-step, resumable,
 * one-thumb. The V2G step only appears for a vehicle whose model is actually V2G-capable. */
export function OnboardingWizard() {
  const router = useRouter();
  // Hydrated after mount, not in the state initializer (S7 fix round item 15): `loadDraft()` reads
  // localStorage (unavailable during SSR) and `createEmptyDraft()` calls `crypto.randomUUID()` --
  // both would produce a different value on the server render vs. the client's first paint.
  const [draft, setDraft] = useState<Partial<CitizenProfile>>({});
  const [hydrated, setHydrated] = useState(false);
  const [step, setStep] = useState(0);
  const [submitting, setSubmitting] = useState(false);
  const [consentChecked, setConsentChecked] = useState(false);

  // localStorage/`crypto.randomUUID()` are unavailable during SSR -- there's no "derive during
  // render" alternative for a client-only value read once on mount.
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    setDraft(loadDraft() ?? createEmptyDraft());
    setHydrated(true);
  }, []);
  /* eslint-enable react-hooks/set-state-in-effect */

  useEffect(() => {
    if (hydrated) saveDraft(draft); // guarded so the pre-hydration `{}` never overwrites a real draft
  }, [draft, hydrated]);

  const includeV2GStep = useMemo(() => includeV2GStepFor(draft), [draft]);
  const errors = validateProfile(draft);

  function update(patch: Partial<CitizenProfile>) {
    setDraft((prev) => ({ ...prev, ...patch, updatedAt: new Date().toISOString() }));
  }

  const steps = useMemo(() => {
    const base: { key: string; fields: readonly string[]; render: () => React.ReactNode }[] = [
      { key: "profile", fields: STEP_FIELD_KEYS[0], render: () => <StepProfile draft={draft} errors={errors} update={update} /> },
      { key: "home", fields: STEP_FIELD_KEYS[1], render: () => <StepHomeEnergy draft={draft} errors={errors} update={update} /> },
      { key: "vehicle", fields: STEP_FIELD_KEYS[2], render: () => <StepVehicle draft={draft} errors={errors} update={update} /> },
    ];
    if (includeV2GStep) {
      base.push({ key: "v2g", fields: STEP_FIELD_KEYS[3], render: () => <StepV2G draft={draft} errors={errors} update={update} /> });
    }
    base.push({ key: "summary", fields: [], render: () => <StepSummary draft={draft} /> });
    return base;
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `errors` is a pure function of `draft`, already a dependency
  }, [draft, includeV2GStep]);

  const currentStep = steps[Math.min(step, steps.length - 1)];
  const stepErrors = currentStep.fields.some((f) => errors[f]);
  const isLastStep = step === steps.length - 1;

  async function handleNext() {
    if (stepErrors) return;
    if (!isLastStep) {
      setStep((s) => s + 1);
      return;
    }
    if (!consentChecked) return;
    const finalErrors = validateProfile(draft);
    if (Object.keys(finalErrors).length > 0) {
      const firstBadStep = steps.findIndex((s) => s.fields.some((f) => finalErrors[f]));
      setStep(firstBadStep >= 0 ? firstBadStep : 0);
      return;
    }
    setSubmitting(true);
    const profile = draft as CitizenProfile;
    await activateProfile(profile);
    clearDraft();
    router.push("/citizen/home");
  }

  if (!hydrated) {
    return <main className="flex flex-1 items-center justify-center text-[14px] text-citizen-ink/50">Loading…</main>;
  }

  return (
    <main className="mx-auto flex w-full max-w-md flex-1 flex-col gap-6 px-5 pb-10 pt-8">
      <div className="flex items-center gap-2">
        <LumenMark size={24} ink="#1d1a17" accent="#0f6e8c" />
        <span className="text-[15px] font-semibold">Lumen onboarding</span>
      </div>
      <ProgressDots step={step} count={steps.length} />
      {currentStep.render()}
      {isLastStep && (
        // S7 fix round item 4: an explicit, unchecked-by-default consent before the profile (name,
        // address, medical-dependency flag, ...) is mirrored to the demo server.
        <label className="flex items-start gap-2 text-[12.5px] text-citizen-ink/70">
          <input
            type="checkbox"
            checked={consentChecked}
            onChange={(e) => setConsentChecked(e.target.checked)}
            className="mt-0.5 h-4 w-4 accent-[var(--citizen-accent)]"
          />
          <span>
            I agree that my profile is stored on this phone and mirrored to the Lumen demo server. I can delete it
            any time from Settings.
          </span>
        </label>
      )}
      <div className="mt-auto flex gap-3 pt-4">
        {step > 0 && (
          <button type="button" onClick={() => setStep((s) => s - 1)} className="h-12 flex-1 rounded-xl border border-[#e7e1d6] text-[14.5px] font-medium text-citizen-ink">
            Back
          </button>
        )}
        <button
          type="button"
          onClick={() => void handleNext()}
          disabled={stepErrors || submitting || (isLastStep && !consentChecked)}
          className="h-12 flex-[2] rounded-xl bg-citizen-accent text-[14.5px] font-semibold text-white disabled:opacity-40"
        >
          {isLastStep ? (submitting ? "Finishing…" : "Finish") : "Next"}
        </button>
      </div>
    </main>
  );
}
