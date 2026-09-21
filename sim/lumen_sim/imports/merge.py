"""Merges validated bring-your-data rows over a city's OSM baseline into
`sim/data/<city>/overlay/<kind>.json`, and returns a diff (added / retiered / unmatched) against
any previous overlay for the same kind and the OSM baseline's own site ids.

The overlay is additive metadata written beside the committed OSM snapshot -- nothing here edits
`sim/data/<city>/sites.geojson`. `imports.apply.load_city_with_overlay`/`apply_der_overlay` read
this module's output back on the run path (S8 pilot fix round 1 Phase B item 14, see
docs/INTEGRATION.md); this module itself stays write-only, on purpose, so the merge/diff logic
never needs to know how its output ends up used.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from lumen_sim.data.loaders import load_city, validate_city_id
from lumen_sim.data.snapshot_io import SNAPSHOT_DIR
from lumen_sim.domain import City


@dataclass(frozen=True)
class DiffReport:
    kind: str
    added: list[str] = field(default_factory=list)
    retiered: list[str] = field(default_factory=list)  # an existing entry's fields changed
    unmatched: list[str] = field(default_factory=list)  # referenced an id that isn't in the baseline/overlay


def overlay_dir(city_id: str) -> Path:
    """S8 pilot fix round 2 item 4: `validate_city_id` first -- this builds a filesystem path from
    `city_id` exactly like `loaders.load_city`/`city_meta` do, so it needs the same traversal
    guard."""
    validate_city_id(city_id)
    return SNAPSHOT_DIR / city_id / "overlay"


def _reference_ids(row: dict) -> list[str]:
    return [v for v in (row.get("osm_id"), row.get("site_id"), row.get("osm_site_id")) if v]


def _load_overlay(city_id: str, kind: str) -> list[dict]:
    path = overlay_dir(city_id) / f"{kind}.json"
    return json.loads(path.read_text()) if path.exists() else []


def _atomic_write_json(path: Path, data: object) -> None:
    """Writes `path` via a same-directory temp file + `os.replace` (atomic on POSIX and Windows),
    so a crash or a second overlapping request mid-write can never leave `path` holding a
    half-written/corrupt JSON body (fix round 1 item 6) -- a plain `write_text` truncates the file
    before writing the new content, which is not atomic."""
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(data, indent=2))
    os.replace(tmp_path, path)


def merge_rows(city_id: str, kind: str, rows: list[BaseModel], *, city: City | None = None) -> DiffReport:
    """Validates references, merges `rows` over any previous overlay for `kind`, and writes the
    result -- raises `FileNotFoundError` (via `load_city`) if `city_id` has no committed pack.

    `city`, if given, is used instead of loading it again -- `routes_pilot.import_city_data`
    already loads it once to validate `city_id` exists before calling this (fix round 1 item 5:
    the endpoint previously loaded the same city pack twice, once to check it exists and once more
    inside here).
    """
    if city is None:
        city = load_city(city_id)
    d = overlay_dir(city_id)
    d.mkdir(parents=True, exist_ok=True)

    known_ids = {s.id for s in city.sites}
    known_ids |= {row["id"] for row in _load_overlay(city_id, "critical_sites") if row.get("id")}
    cell_id_by_site_id = {s.id: s.cell_id for s in city.sites}

    previous_by_id = {row["id"]: row for row in _load_overlay(city_id, kind) if row.get("id")}
    merged_by_id: dict[str, dict] = dict(previous_by_id)

    added: list[str] = []
    retiered: list[str] = []
    unmatched: list[str] = []
    for i, row in enumerate(rows):
        row_dict = row.model_dump()
        row_dict["id"] = row_dict.get("id") or f"import-{kind}-{i + 1}"
        row_id = row_dict["id"]

        if kind == "outage_groups" and row_dict.get("osm_site_id") and not row_dict.get("cell_id"):
            # `osm_site_id` is a reference to an existing site, not a cell -- resolve it here (a
            # plain lookup against the loaded `City`) rather than leaving the overlay holding an
            # unresolved site id that every future reader would have to look up again itself.
            resolved_cell_id = cell_id_by_site_id.get(row_dict["osm_site_id"])
            if resolved_cell_id is not None:
                row_dict["cell_id"] = resolved_cell_id

        for reference in _reference_ids(row_dict):
            if reference not in known_ids:
                unmatched.append(row_id)
                break

        # Checked against `merged_by_id` (this batch's running state), not `previous_by_id` (the
        # overlay's state before this call started): `parse_csv` already rejects an explicit
        # duplicate id within one file as a row error, but an id that collides only because two
        # rows both left it blank and landed on the same synthesised `import-<kind>-<n>` (impossible
        # today, since synthesis is 1:1 with row position, but not a documented invariant this
        # function should rely on) must not be double-counted as "added" against a snapshot that
        # was already stale by the second row.
        if row_id not in merged_by_id:
            added.append(row_id)
        elif merged_by_id[row_id] != row_dict:
            retiered.append(row_id)

        merged_by_id[row_id] = row_dict

    _atomic_write_json(d / f"{kind}.json", list(merged_by_id.values()))
    diff = DiffReport(kind=kind, added=added, retiered=retiered, unmatched=unmatched)
    _append_history(city_id, diff, rows_submitted=len(rows))
    return diff


def _append_history(city_id: str, diff: DiffReport, *, rows_submitted: int) -> None:
    history_path = overlay_dir(city_id) / "history.json"
    history = json.loads(history_path.read_text()) if history_path.exists() else []
    history.append(
        {
            "kind": diff.kind,
            "at": datetime.now(UTC).isoformat(),
            "rows_submitted": rows_submitted,
            "added": diff.added,
            "retiered": diff.retiered,
            "unmatched": diff.unmatched,
        }
    )
    _atomic_write_json(history_path, history)


def import_history(city_id: str, *, limit: int = 50) -> list[dict]:
    """Most recent `limit` import events, newest first (fix round 1 item 6's `?limit=`) --
    `history.json` itself stays append-ordered (oldest first) on disk regardless of `limit`."""
    history_path = overlay_dir(city_id) / "history.json"
    if not history_path.exists():
        return []
    history = json.loads(history_path.read_text())
    return list(reversed(history))[:limit]
