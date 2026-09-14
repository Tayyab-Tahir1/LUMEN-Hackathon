/** SI-unit formatters for the console. Units always shown; thousands get a comma; MW gets one decimal. */

/** A ratio-derived figure (e.g. fuel_kwh / genset_level_kw with a near-zero divisor) can blow up to an
 * astronomical or non-finite value — S5 final round item 2 ("fuel med 9937844823…h" in a screenshot).
 * Every magnitude formatter below renders "—" instead of an unbounded float past this ceiling; nothing
 * legitimate in this twin's scale (city-wide power in the hundreds of MW, energy in the tens of MWh)
 * comes anywhere close to it. */
const MAX_REASONABLE_MAGNITUDE = 1e6;

/** Type-guards `value` down to `number` so every formatter below gets plain control-flow narrowing
 * (a `value is null | undefined` predicate would narrow the WRONG way here, since a finite value past
 * the magnitude ceiling is neither null nor undefined but must still be rejected). */
function isReasonable(value: number | null | undefined): value is number {
  return value != null && Number.isFinite(value) && Math.abs(value) <= MAX_REASONABLE_MAGNITUDE;
}

export function formatKw(kw: number | null | undefined): string {
  if (!isReasonable(kw)) return "—";
  // `-0 || 0` normalizes negative zero to plain zero — `toLocaleString` renders -0 as "-0", which is
  // where the dispatch table's stray "-0 kW" rows came from (S6 fix round item 7).
  return `${(Math.round(kw) || 0).toLocaleString("en-US")} kW`;
}

/** A signed delta (e.g. dispatch applied-vs-planned): "+120 kW" / "-40 kW", but a value that rounds
 * to zero always reads as plain "0 kW" — never "+0 kW" or the "-0 kW" that `-0 >= 0` (true in JS)
 * would otherwise produce (S6 fix round item 7). */
export function formatSignedKw(kw: number | null | undefined): string {
  if (!isReasonable(kw)) return "—";
  const rounded = Math.round(kw);
  if (rounded === 0) return "0 kW";
  return `${rounded > 0 ? "+" : ""}${rounded.toLocaleString("en-US")} kW`;
}

export function formatMw(kw: number | null | undefined): string {
  if (!isReasonable(kw)) return "—";
  return `${(kw / 1000).toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} MW`;
}

export function formatKwh(kwh: number | null | undefined): string {
  if (!isReasonable(kwh)) return "—";
  return `${(Math.round(kwh) || 0).toLocaleString("en-US")} kWh`;
}

export function formatGwh(kwh: number | null | undefined): string {
  if (!isReasonable(kwh)) return "—";
  return `${(kwh / 1_000_000).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} GWh`;
}

export function formatHours(hours: number | null | undefined): string {
  if (!isReasonable(hours)) return "—";
  return `${Math.round(hours)} h`;
}

export function formatPercent(fraction: number, digits = 0): string {
  return `${(fraction * 100).toFixed(digits)} %`;
}

export function formatKv(kv: number): string {
  return `${kv.toFixed(1)} kV`;
}

export function formatAmps(a: number): string {
  return `${Math.round(a)} A`;
}

export function formatHz(hz: number): string {
  return `${hz.toFixed(2)} Hz`;
}

export function formatTemp(celsius: number): string {
  return `${Math.round(celsius)} °C`;
}

/** pandapower returns per-unit voltage; convert with the feeder's nominal voltage before display. */
export function puToKv(pu: number, nominalKv: number): number {
  return pu * nominalKv;
}

export function formatTickClock(tick: number, ticksPerDay = 96, tickMinutes = 15): string {
  const minutesOfDay = (tick % ticksPerDay) * tickMinutes;
  const hh = Math.floor(minutesOfDay / 60)
    .toString()
    .padStart(2, "0");
  const mm = (minutesOfDay % 60).toString().padStart(2, "0");
  return `${hh}:${mm}`;
}
