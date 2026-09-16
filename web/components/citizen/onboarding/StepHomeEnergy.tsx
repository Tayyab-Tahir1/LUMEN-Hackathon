"use client";

import type { CitizenProfile, Heating, HomeType, ProfileFieldErrors } from "@/lib/citizen/profile";
import { NumberField, SegmentedField, StepShell, ToggleField } from "./fields";

const HOME_TYPES: { value: HomeType; label: string }[] = [
  { value: "flat", label: "Flat" },
  { value: "house", label: "House" },
];

const HEATINGS: { value: Heating; label: string }[] = [
  { value: "district", label: "District heating" },
  { value: "heat_pump", label: "Heat pump" },
  { value: "electric", label: "Electric" },
  { value: "gas", label: "Gas" },
];

interface StepHomeEnergyProps {
  draft: Partial<CitizenProfile>;
  errors: ProfileFieldErrors;
  update: (patch: Partial<CitizenProfile>) => void;
}

/** Onboarding step b (docs/briefs/S7-lumen-web.md addendum item 8b). */
export function StepHomeEnergy({ draft, errors, update }: StepHomeEnergyProps) {
  return (
    <StepShell title="Home energy" subtitle="Heating type affects your everyday bill projection.">
      <SegmentedField
        label="Home type"
        value={draft.homeType ?? "flat"}
        onChange={(v) => update({ homeType: v as HomeType })}
        options={HOME_TYPES}
      />
      <SegmentedField
        label="Heating"
        value={draft.heating ?? "district"}
        onChange={(v) => update({ heating: v as Heating })}
        options={HEATINGS}
      />
      <ToggleField
        label="I have rooftop solar (PV)"
        checked={draft.hasPV ?? false}
        onChange={(v) => update({ hasPV: v, pvKwp: v ? (draft.pvKwp ?? 6) : null })}
      />
      {draft.hasPV && (
        <NumberField
          label="PV system size (kWp)"
          value={draft.pvKwp ?? 6}
          min={0.5}
          step={0.5}
          onChange={(e) => update({ pvKwp: Number(e.target.value) })}
          error={errors.pvKwp}
        />
      )}
      <ToggleField
        label="I have a home battery"
        checked={draft.hasBattery ?? false}
        onChange={(v) => update({ hasBattery: v, batteryKwh: v ? (draft.batteryKwh ?? 10) : null })}
      />
      {draft.hasBattery && (
        <NumberField
          label="Battery capacity (kWh)"
          value={draft.batteryKwh ?? 10}
          min={1}
          step={1}
          onChange={(e) => update({ batteryKwh: Number(e.target.value) })}
          error={errors.batteryKwh}
        />
      )}
    </StepShell>
  );
}
