"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { LumenMark } from "@/components/ui/LumenMark";
import { activateProfile, deleteProfile } from "@/lib/citizen/activateProfile";
import { includeV2GStepFor } from "@/lib/citizen/includeV2GStep";
import { loadProfile, validateProfile, type CitizenProfile } from "@/lib/citizen/profile";
import { StepHomeEnergy } from "../onboarding/StepHomeEnergy";
import { StepProfile } from "../onboarding/StepProfile";
import { StepV2G } from "../onboarding/StepV2G";
import { StepVehicle } from "../onboarding/StepVehicle";

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return (parts[0]?.[0] ?? "") + (parts[1]?.[0] ?? "");
}

/** `/citizen/settings` (S7 fix round item 11): every onboarded field editable via the same step
 * components onboarding uses -- one scrolling page rather than a wizard, since there's no "next
 * step" concept once a profile already exists. "Delete my data" clears the local profile and
 * best-effort deletes the server-mirrored copy (`activateProfile.ts`'s `deleteProfile`). */
export function SettingsScreen() {
  const router = useRouter();
  const [draft, setDraft] = useState<Partial<CitizenProfile> | null>(null);
  const [saved, setSaved] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);

  useEffect(() => {
    const profile = loadProfile();
    if (!profile) {
      router.replace("/citizen/start");
      return;
    }
    // eslint-disable-next-line react-hooks/set-state-in-effect -- localStorage is unavailable during SSR; there's no "derive during render" alternative for a client-only value read once on mount
    setDraft(profile);
  }, [router]);

  if (!draft) {
    return <main className="flex flex-1 items-center justify-center text-[14px] text-citizen-ink/50">Loading…</main>;
  }

  const errors = validateProfile(draft);
  const hasErrors = Object.keys(errors).length > 0;

  function update(patch: Partial<CitizenProfile>) {
    setDraft((prev) => ({ ...prev, ...patch, updatedAt: new Date().toISOString() }));
    setSaved(false);
  }

  async function handleSave() {
    if (hasErrors || !draft) return;
    await activateProfile(draft as CitizenProfile);
    setSaved(true);
  }

  async function handleDelete() {
    if (!draft?.id) return;
    await deleteProfile(draft.id);
    router.push("/citizen/start");
  }

  return (
    <main className="mx-auto flex w-full max-w-md flex-1 flex-col gap-6 px-5 pb-10 pt-8">
      <div className="flex items-center gap-3">
        <LumenMark size={24} ink="#1d1a17" accent="#0f6e8c" />
        <span className="text-[15px] font-semibold">Settings</span>
      </div>

      <div className="flex items-center gap-3">
        <span className="flex h-12 w-12 items-center justify-center rounded-full bg-citizen-accent text-[16px] font-semibold uppercase text-white">
          {initials(draft.name ?? "?")}
        </span>
        <div>
          <p className="text-[16px] font-semibold text-citizen-ink">{draft.name}</p>
          <p className="text-[13px] text-citizen-ink/55">{draft.address}</p>
        </div>
      </div>

      <StepProfile draft={draft} errors={errors} update={update} />
      <StepHomeEnergy draft={draft} errors={errors} update={update} />
      <StepVehicle draft={draft} errors={errors} update={update} />
      {includeV2GStepFor(draft) && <StepV2G draft={draft} errors={errors} update={update} />}

      <button
        type="button"
        onClick={() => void handleSave()}
        disabled={hasErrors}
        className="h-12 rounded-xl bg-citizen-accent text-[14.5px] font-semibold text-white disabled:opacity-40"
      >
        Save changes
      </button>
      {saved && <p className="text-center text-[13px] font-medium text-citizen-accent">Saved.</p>}

      <div className="mt-4 border-t border-[#eee7db] pt-4">
        {!confirmingDelete ? (
          <button
            type="button"
            onClick={() => setConfirmingDelete(true)}
            className="h-11 w-full rounded-xl border border-[#f2b3ab] text-[13.5px] font-medium text-[#a5292c]"
          >
            Delete my data
          </button>
        ) : (
          <div className="flex flex-col gap-2">
            <p className="text-[13px] text-citizen-ink/70">
              This removes your profile from this phone and the Lumen demo server. This can&rsquo;t be undone.
            </p>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setConfirmingDelete(false)}
                className="h-11 flex-1 rounded-xl border border-[#e7e1d6] text-[13.5px] font-medium text-citizen-ink"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => void handleDelete()}
                className="h-11 flex-1 rounded-xl bg-[#a5292c] text-[13.5px] font-semibold text-white"
              >
                Delete permanently
              </button>
            </div>
          </div>
        )}
      </div>
    </main>
  );
}
