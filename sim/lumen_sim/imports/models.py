"""Row models for the four bring-your-data CSV templates (sim/data/templates/README.md).

Each model validates one CSV row in isolation (pydantic v2); `validate.py` turns a whole file into
a list of valid rows plus per-row errors. Nothing here geocodes an address -- a row identifies its
location either with an explicit `lat`/`lon` or a reference (`osm_id` / `osm_site_id`) to a site
already in the committed city pack; that reference is resolved later, in `merge.py`, against the
actual `sim/data/<city>/sites.geojson` (this module has no access to a loaded `City`).
"""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from lumen_sim.data.partition import GROUP_IDS
from lumen_sim.domain import Tier


class CriticalSiteRow(BaseModel):
    id: str | None = None
    osm_id: str | None = None
    name: str = Field(min_length=1)
    tier: Tier
    kind: str = Field(min_length=1)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    floor_area_m2: float | None = Field(default=None, ge=0)
    backup_genset_kw: float | None = Field(default=None, ge=0)
    backup_fuel_hours: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _location_or_reference(self) -> CriticalSiteRow:
        has_latlon = self.lat is not None and self.lon is not None
        if not self.osm_id and not has_latlon:
            raise ValueError("either osm_id or both lat and lon are required")
        if (self.lat is None) != (self.lon is None):
            raise ValueError("lat and lon must both be present or both be blank")
        return self


class GensetRow(BaseModel):
    id: str | None = None
    site_id: str = Field(min_length=1)
    kw: float = Field(gt=0)
    fuel_hours: float = Field(ge=0)
    min_load_frac: float = Field(default=0.3, ge=0, le=1)


class ChargerRow(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1)
    osm_id: str | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    max_kw: float = Field(gt=0)
    connector_count: int = Field(default=1, ge=1)
    bidirectional: bool = False

    @model_validator(mode="after")
    def _location_or_reference(self) -> ChargerRow:
        has_latlon = self.lat is not None and self.lon is not None
        if not self.osm_id and not has_latlon:
            raise ValueError("either osm_id or both lat and lon are required")
        if (self.lat is None) != (self.lon is None):
            raise ValueError("lat and lon must both be present or both be blank")
        return self


class OutageGroupRow(BaseModel):
    cell_id: str | None = None
    osm_site_id: str | None = None
    group_id: str

    @model_validator(mode="after")
    def _cell_or_site(self) -> OutageGroupRow:
        if not self.cell_id and not self.osm_site_id:
            raise ValueError("either cell_id or osm_site_id is required")
        if self.group_id not in GROUP_IDS:
            raise ValueError(f"group_id must be one of {GROUP_IDS}")
        return self


ROW_MODELS: dict[str, type[BaseModel]] = {
    "critical_sites": CriticalSiteRow,
    "gensets": GensetRow,
    "chargers": ChargerRow,
    "outage_groups": OutageGroupRow,
}
