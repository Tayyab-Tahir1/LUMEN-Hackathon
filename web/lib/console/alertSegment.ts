export type SegmentKind = "cell" | "group" | "tier" | "ev_owners" | "vulnerable";

const VALUELESS_KINDS = new Set<SegmentKind>(["ev_owners", "vulnerable"]);

/** Builds the `AlertRequest.segment` string the API expects: a free-text field, `kind:value` for the
 * segments that need one (cell/group/tier), or just the kind for the two population-wide segments. */
export function buildAlertSegment(kind: SegmentKind, value: string): string {
  return VALUELESS_KINDS.has(kind) ? kind : `${kind}:${value}`;
}

export function segmentNeedsValue(kind: SegmentKind): boolean {
  return !VALUELESS_KINDS.has(kind);
}
