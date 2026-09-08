from pydantic import BaseModel, ConfigDict, Field

from .tiers import Tier


class Site(BaseModel):
    """A single critical or non-critical load point (or charger asset) inside a resilience cell.

    Sites are immutable snapshots: tier, kind and location come from the data pipeline (OSM tag
    mapping or scenario authoring); dynamic state (served/shed, dispatch) lives in the engine, not here.
    """

    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    tier: Tier
    kind: str
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    cell_id: str
    floor_area_m2: float | None = Field(default=None, ge=0)
    backup_genset_kw: float | None = Field(default=None, ge=0)
    backup_fuel_hours: float | None = Field(default=None, ge=0)
    opaque: bool = False
