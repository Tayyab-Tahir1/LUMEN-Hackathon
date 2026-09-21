"use client";

import { useMemo, useState } from "react";
import { useCitiesQuery, useCityQuery } from "@/lib/api/queries";
import { listDistricts, resolveAddress } from "@/lib/citizen/addressResolve";
import type { ProfileFieldErrors } from "@/lib/citizen/profile";
import type { CitizenProfile, Language } from "@/lib/citizen/profile";
import { NumberField, SelectField, StepShell, TextField, ToggleField } from "./fields";

const LANGUAGES: { value: Language; label: string }[] = [
  { value: "en", label: "English" },
  { value: "et", label: "Eesti" },
  { value: "ru", label: "Русский" },
  { value: "uk", label: "Українська" },
];

interface StepProfileProps {
  draft: Partial<CitizenProfile>;
  errors: ProfileFieldErrors;
  update: (patch: Partial<CitizenProfile>) => void;
}

/** Onboarding step a: identity + address resolved to cell/district/outage group
 * (docs/briefs/S7-lumen-web.md addendum item 8a). */
export function StepProfile({ draft, errors, update }: StepProfileProps) {
  const cityId = draft.cityId ?? "tallinn";
  const { data: cities } = useCitiesQuery();
  const { data: city } = useCityQuery(cityId);
  const districts = useMemo(() => (city ? listDistricts(city) : []), [city]);
  const [addressDraft, setAddressDraft] = useState(draft.address ?? "");

  function applyAddress(districtId: string, addressText: string) {
    setAddressDraft(addressText);
    if (!city || !districtId || addressText.trim() === "") {
      update({ address: addressText, cellId: undefined, districtId: undefined, outageGroup: undefined });
      return;
    }
    const resolved = resolveAddress(city, districtId, addressText);
    update({
      address: addressText,
      cellId: resolved?.cellId,
      districtId: resolved?.districtId,
      outageGroup: resolved?.groupId,
    });
  }

  // A district/cell resolved against the PREVIOUS city's twin is meaningless once the city changes
  // -- reset everything address-derived the same way applyAddress already resets on an invalid
  // district/address, rather than silently keeping a stale cell from a different city's geometry.
  function changeCity(nextCityId: string) {
    setAddressDraft("");
    update({ cityId: nextCityId, address: "", cellId: undefined, districtId: undefined, outageGroup: undefined });
  }

  return (
    <StepShell title="Tell us about your home" subtitle="Used to find your outage group and nearest resilience hub.">
      <SelectField
        label="City"
        value={cityId}
        onChange={changeCity}
        options={(cities ?? [{ id: "tallinn", name: "Tallinn" }]).map((c) => ({ value: c.id, label: c.name }))}
        error={errors.cityId}
      />
      <TextField
        label="Your name"
        value={draft.name ?? ""}
        onChange={(e) => update({ name: e.target.value })}
        error={errors.name}
        placeholder="Kadri Tamm"
      />
      <SelectField
        label="District"
        value={draft.districtId ?? ""}
        onChange={(districtId) => applyAddress(districtId, addressDraft)}
        options={[{ value: "", label: "Choose a district…" }, ...districts.map((d) => ({ value: d.id, label: d.name }))]}
        error={errors.districtId}
      />
      <TextField
        label="Street address"
        value={addressDraft}
        onChange={(e) => applyAddress(draft.districtId ?? "", e.target.value)}
        error={errors.address ?? errors.cellId}
        placeholder="Pikk tn 12"
        hint={
          draft.cellId
            ? `Approximate — placed in cell ${draft.cellId} · outage group ${draft.outageGroup} within your district.`
            : "Tallinn has no public street registry — this places you in a resilience cell within your district."
        }
      />
      <SelectField
        label="Language"
        value={draft.language ?? "en"}
        onChange={(v) => update({ language: v as Language })}
        options={LANGUAGES}
        error={errors.language}
      />
      <NumberField
        label="Household size"
        value={draft.householdSize ?? 1}
        min={1}
        max={20}
        onChange={(e) => update({ householdSize: Number(e.target.value) })}
        error={errors.householdSize}
      />
      <ToggleField
        label="Someone in the household depends on powered medical equipment"
        hint="Includes your household in the 'vulnerable' segment, so priority alerts (pre-warnings, restoration ETAs) reach you first."
        checked={draft.medicalDependency ?? false}
        onChange={(v) => update({ medicalDependency: v })}
      />
    </StepShell>
  );
}
