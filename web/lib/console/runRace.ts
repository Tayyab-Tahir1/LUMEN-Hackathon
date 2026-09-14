export interface RunCreationOutcome {
  adopt: boolean;
  /** Set when this response lost the race — the run WAS created server-side and holds a
   * `MAX_CONCURRENT_RUNS` slot, but nothing else will ever adopt or delete it. */
  releaseRunId?: string;
}

/**
 * Resolves a `createRun` response against the latest in-flight request id (S5 final round item 2, the
 * second fix from the supervisor's code review). A fast scenario/controller switch A→B→C fires three
 * `createRun` requests; if B's response lands after C already became the latest request, B's run was
 * still created and is still holding a concurrency slot, but the page's `requestId` guard was written
 * to just silently ignore it — nobody ever calls `DELETE /runs/{id}` for it, so it leaks the slot for
 * the full 30-minute reaper window instead of the ~0ms this could otherwise cost. `adopt: false`
 * callers must delete `releaseRunId` themselves.
 */
export function resolveRunCreationRace(requestId: number, latestRequestId: number, runId: string): RunCreationOutcome {
  if (requestId !== latestRequestId) return { adopt: false, releaseRunId: runId };
  return { adopt: true };
}
