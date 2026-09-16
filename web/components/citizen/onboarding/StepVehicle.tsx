"use client";

import { useMemo, useState } from "react";
import { EV_MODELS, searchEvModels } from "@/lib/citizen/evModels";
import type { CitizenProfile, HomeCharger, ProfileFieldErrors } from "@/lib/citizen/profile";
import { NumberField, SegmentedField, StepShell, TextField, ToggleField } from "./fields";

const HOME_CHARGERS: { value: HomeCharger; label: string }[] = [
  { value: "none", label: "No home charger" },
  { value: "ac11", label: "11 kW AC" },
  { value: "ac22", label: "22 kW AC" },
  { value: "bidirectional", label: "Bidirectional (V2G)" },
];

interface StepVehicleProps {
  draft: Partial<CitizenProfile>;
  errors: ProfileFieldErrors;
  update: (patch: Partial<CitizenProfile>) => void;
}

/** Onboarding step c (docs/briefs/S7-lumen-web.md addendum item 8c): pick a real EV model from
 * `evModels.ts`'s ~30-model catalog, with an honest note for non-V2G-capable cars. */
export function StepVehicle({ draft, errors, update }: StepVehicleProps) {
  const hasVehicle = draft.vehicle !== null && draft.vehicle !== undefined;
  const [query, setQuery] = useState("");
  const results = useMemo(() => searchEvModels(query).slice(0, 8), [query]);
  const selectedModel = useMemo(
    () => (draft.vehicle ? EV_MODELS.find((m) => m.id === draft.vehicle!.modelId) : undefined),
    [draft.vehicle],
  );

  function setVehicle(patch: Partial<NonNullable<CitizenProfile["vehicle"]>>) {
    update({
      vehicle: {
        modelId: draft.vehicle?.modelId ?? "",
        year: draft.vehicle?.year ?? 2023,
        homeCharger: draft.vehicle?.homeCharger ?? "none",
        usualDepartureTime: draft.vehicle?.usualDepartureTime ?? "07:30",
        minSocAtDeparturePct: draft.vehicle?.minSocAtDeparturePct ?? 80,
        ...patch,
      },
    });
  }

  return (
    <StepShell title="Your vehicle" subtitle="Only if you want to charge or discharge with Lumen.">
      <ToggleField
        label="Do you have an EV?"
        checked={hasVehicle}
        onChange={(v) => update({ vehicle: v ? { modelId: "", year: 2023, homeCharger: "none", usualDepartureTime: "07:30", minSocAtDeparturePct: 80 } : null, v2g: v ? draft.v2g : null })}
      />
      {hasVehicle && (
        <>
          <TextField label="Search make or model" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="e.g. Ioniq, Leaf, ID.4" />
          <div className="flex flex-col gap-2">
            {results.map((m) => (
              <button
                key={m.id}
                type="button"
                onClick={() => setVehicle({ modelId: m.id })}
                className={`flex items-center justify-between rounded-xl border px-3.5 py-2.5 text-left text-[14px] ${
                  draft.vehicle?.modelId === m.id ? "border-citizen-accent bg-citizen-accent/10" : "border-[#e7e1d6]"
                }`}
              >
                <span>
                  {m.make} {m.model}
                </span>
                <span className="font-mono-tabular text-[12.5px] text-citizen-ink/50">{m.batteryKwh} kWh</span>
              </button>
            ))}
          </div>
          {errors.vehicleModelId && <p className="text-[12px] font-medium text-citizen-accent-2">{errors.vehicleModelId}</p>}
          {selectedModel && !selectedModel.v2gCapable && (
            <p className="rounded-xl bg-[#fdf3e2] px-3.5 py-2.5 text-[13px] text-citizen-ink/70">
              Your {selectedModel.make} {selectedModel.model} can be pre-charged for a cold snap but cannot feed the grid.
              {selectedModel.v2gNote ? ` ${selectedModel.v2gNote}` : ""}
            </p>
          )}
          <NumberField
            label="Model year"
            value={draft.vehicle?.year ?? 2023}
            min={2010}
            max={2027}
            onChange={(e) => setVehicle({ year: Number(e.target.value) })}
            error={errors.vehicleYear}
          />
          <SegmentedField
            label="Home charger"
            value={draft.vehicle?.homeCharger ?? "none"}
            onChange={(v) => setVehicle({ homeCharger: v as HomeCharger })}
            options={HOME_CHARGERS}
          />
          <TextField
            label="Usual departure time"
            type="time"
            value={draft.vehicle?.usualDepartureTime ?? "07:30"}
            onChange={(e) => setVehicle({ usualDepartureTime: e.target.value })}
          />
          <NumberField
            label="Minimum SoC at departure (%)"
            value={draft.vehicle?.minSocAtDeparturePct ?? 80}
            min={0}
            max={100}
            onChange={(e) => setVehicle({ minSocAtDeparturePct: Number(e.target.value) })}
            error={errors.vehicleMinSocAtDeparturePct}
          />
        </>
      )}
    </StepShell>
  );
}
