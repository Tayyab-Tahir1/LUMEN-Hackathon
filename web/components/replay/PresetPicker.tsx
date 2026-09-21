import type { ReplayListEntry } from "@/lib/api/fixtures/s8/replays";

interface PresetPickerProps {
  presets: ReplayListEntry[];
  selected: string;
  onSelect: (presetId: string) => void;
}

const TAB_BASE = "h-[26px] rounded-[var(--radius-sm)] border px-2.5 text-[11px]";
const TAB_TONE = {
  active: "border-[var(--map-feeder-flow)] bg-console-panel-2 text-console-ink",
  inactive: "border-console-line-2 text-console-ink-2 hover:text-console-ink",
};

/** A `chp_loss`-shaped limitation when the server doesn't send one for a `proxy: true` preset (S8
 * sim fix round 2: `chp_loss` runs the exact same underlying scenario as `tallinn_coldsnap`, no CHP
 * asset modelled yet, but its own `limitation` field is `null`) -- this is a client-authored note
 * about what `proxy` itself means, not a fabricated server limitation, so it only fires when there
 * is genuinely nothing else to show. */
function limitationNote(preset: ReplayListEntry): string | null {
  if (preset.limitation) return preset.limitation;
  if (preset.proxy) return "Uses the same underlying scenario as another preset in this library (no dedicated asset modelled yet) — a different framing, not an independent result.";
  return null;
}

function PresetTab({ preset, selected, onSelect }: { preset: ReplayListEntry; selected: boolean; onSelect: (id: string) => void }) {
  return (
    <button
      role="tab"
      aria-selected={selected}
      onClick={() => onSelect(preset.preset_id)}
      className={`${TAB_BASE} ${selected ? TAB_TONE.active : TAB_TONE.inactive}`}
    >
      {preset.event_name}
    </button>
  );
}

/**
 * Case-library presets (docs/briefs/S8-lumen-web.md item 1). A preset with `demo: false` (e.g.
 * `estlink_import_cap` — Lumen's DER dispatch never engages for a non-islanded deficit, so it
 * matches current practice exactly, not a genuine comparison) or `proxy: true` (`chp_loss` — same
 * underlying scenario as `tallinn_coldsnap`, different framing) isn't a clean head-to-head case
 * study, so it goes behind a "more scenarios" disclosure with its limitation text shown inline,
 * rather than sitting in the main row implying it's as solid a result as the others (supervisor
 * follow-up, once the sim worker shipped `proxy` and confirmed which preset actually uses it).
 */
export function PresetPicker({ presets, selected, onSelect }: PresetPickerProps) {
  const main = presets.filter((p) => p.demo !== false && !p.proxy);
  const limited = presets.filter((p) => p.demo === false || p.proxy);
  const selectedIsLimited = limited.some((p) => p.preset_id === selected);

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Replay preset">
        {main.map((p) => (
          <PresetTab key={p.preset_id} preset={p} selected={p.preset_id === selected} onSelect={onSelect} />
        ))}
      </div>
      {limited.length > 0 && (
        <details open={selectedIsLimited} className="text-[11px]">
          <summary className="cursor-pointer text-console-ink-3 hover:text-console-ink-2">More scenarios ({limited.length}) — proxy or limited comparison</summary>
          <div className="mt-1.5 flex flex-col gap-1.5">
            {limited.map((p) => (
              <div key={p.preset_id} className="flex flex-wrap items-start gap-2">
                <PresetTab preset={p} selected={p.preset_id === selected} onSelect={onSelect} />
                <p className="max-w-[560px] text-[10.5px] text-console-ink-3">{limitationNote(p)}</p>
              </div>
            ))}
          </div>
        </details>
      )}
    </div>
  );
}
