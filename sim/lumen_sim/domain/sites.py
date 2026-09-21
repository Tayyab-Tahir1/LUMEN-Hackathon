from pydantic import BaseModel, ConfigDict, Field

from .tiers import Tier

# S8 bug fix (Opus review HIGH #5): the real OSM pipeline never tags anything `kind == "shelter"`
# in Tallinn (no `emergency=shelter`/`amenity=shelter` element exists there) -- civil-protection
# doctrine's real T1 warm-public-building candidates are `school`, `community_centre` and
# `sports_hall` (docs/design/README.md), which the twin *does* have (90/30/8 respectively).
# `engine.stepper._dynamic_shelter_activation`, `engine.hub_assignment.resilience_hubs` and
# `api.replay_compute.run_replay_controller` all filter on this one shared set instead of each
# independently guessing (or worse, matching) a `kind` string no real site carries. Lives in
# `domain/` (not `engine/` or `api/`) because `engine.stepper` needs it and must not import `api`.
SHELTER_KINDS: frozenset[str] = frozenset({"school", "community_centre", "sports_hall"})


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
