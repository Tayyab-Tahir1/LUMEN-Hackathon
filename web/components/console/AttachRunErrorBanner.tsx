/** Shown when `?run=<id>` (S9 "attach to an existing run" mode, docs/LIVE.md beat 5) names a run
 * that `GET /runs/{id}` 404s on -- same placement/tone convention as `DegradedBanner.tsx`, but
 * names the id it failed to find rather than a generic "something's wrong". */
export function AttachRunErrorBanner({ runId }: { runId: string }) {
  return (
    <div
      data-testid="attach-run-error-banner"
      className="flex h-[28px] shrink-0 items-center justify-center gap-2 border-b border-status-crit bg-status-crit/15 text-[11px] text-status-crit"
      role="alert"
    >
      <span aria-hidden>⚠</span>
      No run found for id &quot;{runId}&quot; — it may have finished and been cleared, or the id is wrong.
    </div>
  );
}
