/**
 * Type guards for values that cross the API boundary as loosely-typed JSON (`kpis: Record<string,
 * unknown>` and similar blobs the OpenAPI schema can't fully type) — narrow with a runtime check
 * instead of an `as` cast that just asserts the shape without verifying it.
 */

/** Narrows an unknown value to a `Record<string, number>`, dropping any key whose value isn't a
 * finite number rather than trusting the server sent exactly what the caller expects. */
export function asNumberRecord(value: unknown): Record<string, number> {
  if (typeof value !== "object" || value === null) return {};
  const out: Record<string, number> = {};
  for (const [key, v] of Object.entries(value as Record<string, unknown>)) {
    if (typeof v === "number" && Number.isFinite(v)) out[key] = v;
  }
  return out;
}

/** `City.bbox` is a 4-tuple on the wire, but openapi-fetch's inference through TanStack Query widens
 * it to `number[]` at some call sites — verify the length instead of asserting it with `as`. */
export function asBboxTuple(bbox: readonly number[]): [number, number, number, number] {
  if (bbox.length !== 4) throw new Error(`expected a 4-element bbox, got ${bbox.length}`);
  return [bbox[0], bbox[1], bbox[2], bbox[3]];
}
