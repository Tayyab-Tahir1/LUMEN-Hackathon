/** "Attach to an existing run" mode (S9, docs/LIVE.md beat 5): a plant session started outside the
 * browser (the SCADA emulator, or any other `POST /plant/sessions` caller) publishes a normal run
 * id that the console previously had no way to open -- it could only create its own run via
 * `POST /runs`. A `?run=<run_id>` URL param switches the console into attaching to that run instead
 * of creating a new one: the city/scenario/controller pickers are disabled and instead take their
 * values from the attached run's own metadata. */

/** Reads the `run` param from a location.search string. Empty/whitespace-only counts as absent, so
 * a stray `?run=` doesn't put the console into a broken attach state. */
export function attachRunIdFromSearch(search: string): string | null {
  const raw = new URLSearchParams(search).get("run");
  const trimmed = raw?.trim();
  return trimmed ? trimmed : null;
}

/** The subset of `GET /runs/{id}`'s response this resolution needs. */
export interface AttachableRunStatus {
  scenario_id: string;
  controller_name: string;
  city_id?: string | null;
  n_ticks: number;
}

/** What `useRunStore.setRun` and the page's own city/scenario/controller URL state need once the
 * attached run's metadata has loaded. `city_id` is nullable on the wire (pre-S8 runs never set it)
 * -- falls back to `fallbackCityId` (the page's current city) rather than `null`, since every
 * console consumer downstream (MapPanel, DER/weather queries) requires a real city id. */
export function resolveAttachRunParams(runId: string, status: AttachableRunStatus, fallbackCityId: string) {
  return {
    runId,
    scenarioId: status.scenario_id,
    controllerName: status.controller_name,
    cityId: status.city_id ?? fallbackCityId,
    nTicks: status.n_ticks,
  };
}
