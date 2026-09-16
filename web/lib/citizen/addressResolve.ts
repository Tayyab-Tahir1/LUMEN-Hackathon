/**
 * There is no real street/address dataset in this project's Tallinn twin (sim/lumen_sim/api/
 * personas.py's module docstring) -- only `District` (a real name, e.g. "Kesklinn") and `Cell`
 * (id + district_id + group_id, no name/address). Onboarding still needs to turn "district +
 * free-text address" into a cell, so we hash the address text into a deterministic index over that
 * district's cells, sorted by id -- the same idea as personas.py's `_stable_index`/`_persona_cell`
 * (hash a stable string into a sorted cell list), just implemented client-side in TS rather than
 * with sha256, since this is a display convenience, not a security boundary.
 */

// Structural rather than the full generated `City`/`Cell` types: this module only ever reads
// districts/cells, and the generated response-body type for `GET /cities/{id}` types `bbox` as a
// stricter fixed-length tuple than the inline schema components resolve to elsewhere, which would
// otherwise force every caller to fight that mismatch just to pass a `City` through here.
interface CityDistrict {
  id: string;
  name: string;
}
interface CityCell {
  id: string;
  district_id: string;
  group_id: string;
}
interface City {
  districts: CityDistrict[];
  cells: CityCell[];
}
type Cell = CityCell;

export interface DistrictOption {
  id: string;
  name: string;
}

/** One entry per district, sorted by name. */
export function listDistricts(city: City): DistrictOption[] {
  return city.districts
    .map((d) => ({ id: d.id, name: d.name }))
    .sort((a, b) => a.name.localeCompare(b.name));
}

/** Case-insensitive substring match on name; empty query returns listDistricts(city). */
export function searchDistricts(city: City, query: string): DistrictOption[] {
  const needle = query.trim().toLowerCase();
  const districts = listDistricts(city);
  if (needle === "") return districts;
  return districts.filter((d) => d.name.toLowerCase().includes(needle));
}

export interface ResolvedAddress {
  cellId: string;
  districtId: string;
  districtName: string;
  groupId: string;
}

// FNV-1a 32-bit: JS has no built-in string hash (there's no Array/Object.hash). This only needs to
// be stable across calls/reloads, not cryptographically strong.
function fnv1a(text: string): number {
  let hash = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  return hash >>> 0;
}

/**
 * Deterministically assigns `addressText` to one of `districtId`'s cells: hash the trimmed,
 * lowercased address text modulo the district's cell count, indexing into the cells sorted by id
 * (same tie-break as personas.py's `sorted(cells, key=lambda c: c.id)`). Returns null when the
 * district is unknown or has zero cells.
 */
export function resolveAddress(city: City, districtId: string, addressText: string): ResolvedAddress | null {
  const district = city.districts.find((d) => d.id === districtId);
  if (!district) return null;

  const districtCells = city.cells
    .filter((c): c is Cell => c.district_id === districtId)
    .sort((a, b) => a.id.localeCompare(b.id));
  if (districtCells.length === 0) return null;

  const key = addressText.trim().toLowerCase();
  const index = fnv1a(key) % districtCells.length;
  const cell = districtCells[index];

  return {
    cellId: cell.id,
    districtId: district.id,
    districtName: district.name,
    groupId: cell.group_id,
  };
}
