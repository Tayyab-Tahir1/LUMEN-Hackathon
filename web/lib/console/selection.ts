/** What the inspector drawer is currently showing — a cell, a site, or one feeder tie between two
 * cells. Replaces S5's cell-only `selectedCellId` now that S6 wires site/feeder drawers too. */
export type Selection =
  | { kind: "cell"; id: string }
  | { kind: "site"; id: string }
  | { kind: "feeder"; a: string; b: string };

export function feederId(a: string, b: string): string {
  return a < b ? `${a}|${b}` : `${b}|${a}`;
}

export function selectionKey(selection: Selection): string {
  if (selection.kind === "feeder") return `feeder:${feederId(selection.a, selection.b)}`;
  return `${selection.kind}:${selection.id}`;
}
