import type { TelemetryRow } from "@/lib/console/telemetry";

/** Shared row list for the Telemetry drawer tab — one label/value pair per line, with an optional
 * muted note underneath for approximations (documented rather than hidden, per project convention). */
export function TelemetryRows({ rows }: { rows: TelemetryRow[] }) {
  return (
    <dl className="flex flex-col gap-2.5">
      {rows.map((r) => (
        <div key={r.label} className="flex flex-col">
          <div className="flex items-baseline justify-between gap-2">
            <dt className="text-console-ink-3">{r.label}</dt>
            <dd className="font-mono-tabular text-console-ink">{r.value}</dd>
          </div>
          {r.note && <span className="text-[10px] text-console-ink-3">{r.note}</span>}
        </div>
      ))}
    </dl>
  );
}
