"""Unit tests for `lumen_sim.imports.apply`: applying a city's bring-your-data overlay on top of
its committed OSM baseline (S8 pilot fix round 1 Phase B item 14) -- against a tiny offline-fixture
city pack, no network."""

import json
import shutil

import pytest

from lumen_sim.api.registry import build_context
from lumen_sim.data.loaders import load_city
from lumen_sim.data.snapshot_io import SNAPSHOT_DIR as REAL_SNAPSHOT_DIR
from lumen_sim.imports.apply import (
    _nearest_cell_id,
    apply_der_overlay,
    load_city_with_overlay,
    overlay_summary,
)
from lumen_sim.imports.merge import merge_rows, overlay_dir
from lumen_sim.imports.models import ChargerRow, CriticalSiteRow, GensetRow, OutageGroupRow
from lumen_sim.kpi.capacity_gap import capacity_gap
from lumen_sim.scenarios.assets import build_der_fleet

BBOX = (24.0, 59.0, 24.02, 59.02)
EPSG = 32635


@pytest.fixture
def fake_city(tmp_path, monkeypatch):
    import lumen_sim.citypack.build as build_module
    import lumen_sim.data.loaders as loaders
    import lumen_sim.data.snapshot_io as snapshot_io
    import lumen_sim.imports.merge as merge_module
    from lumen_sim.citypack.build import build_city_pack

    monkeypatch.setattr(snapshot_io, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(loaders, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(merge_module, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(build_module, "SNAPSHOT_DIR", tmp_path)

    build_city_pack(
        city_id="fixturetown", name="Fixturetown", bbox=BBOX, epsg=EPSG, target_population=1_000,
        offline_fixture=True,
    )
    return "fixturetown"


def test_nearest_cell_id_raises_a_clear_error_for_a_city_with_no_cells(fake_city):
    city = load_city(fake_city)
    empty_city = city.model_copy(update={"cells": ()})
    with pytest.raises(ValueError, match="no cells"):
        _nearest_cell_id(empty_city, city.cells[0].centroid_lat, city.cells[0].centroid_lon)


def test_load_city_with_overlay_is_the_untouched_baseline_when_nothing_was_imported(fake_city):
    baseline = load_city(fake_city)
    overlaid = load_city_with_overlay(fake_city)
    assert overlaid.sites == baseline.sites
    assert overlaid.cells == baseline.cells


def test_new_critical_site_is_added_at_its_nearest_cell(fake_city):
    city = load_city(fake_city)
    target_cell = min(city.cells, key=lambda c: c.id)
    rows = [
        CriticalSiteRow(
            id="new-shelter", name="New Shelter", tier="T1", kind="shelter",
            lat=target_cell.centroid_lat, lon=target_cell.centroid_lon,
        )
    ]
    merge_rows(fake_city, "critical_sites", rows)

    overlaid = load_city_with_overlay(fake_city)
    added = next(s for s in overlaid.sites if s.id == "new-shelter")
    assert added.cell_id == target_cell.id
    assert len(overlaid.sites) == len(city.sites) + 1


def test_new_critical_site_far_outside_every_cell_still_force_snaps_to_the_nearest_one(fake_city):
    """S8 pilot fix round 2 item 15: `imports.apply._nearest_cell_id` is a deliberately different
    contract from `data.partition.assign_points_to_cells` (which drops a point past
    `max_snap_distance_m` instead of force-snapping it, see test_partition.py) -- an overlay-
    imported site has no such limit and always lands on whichever cell is geographically nearest,
    however far away, rather than being silently dropped from the run."""
    city = load_city(fake_city)
    far_lat, far_lon = city.cells[0].centroid_lat - 40.0, city.cells[0].centroid_lon + 40.0
    rows = [
        CriticalSiteRow(
            id="far-away-shelter", name="Far Away Shelter", tier="T1", kind="shelter",
            lat=far_lat, lon=far_lon,
        )
    ]
    merge_rows(fake_city, "critical_sites", rows)

    overlaid = load_city_with_overlay(fake_city)
    added = next(s for s in overlaid.sites if s.id == "far-away-shelter")
    assert added.cell_id in {c.id for c in city.cells}


def test_critical_site_referencing_an_existing_osm_id_enriches_it_not_duplicates_it(fake_city):
    city = load_city(fake_city)
    hospital = next(s for s in city.sites if s.kind == "hospital")
    assert hospital.backup_genset_kw is None

    rows = [
        CriticalSiteRow(
            osm_id=hospital.id, name=hospital.name, tier="T0", kind="hospital",
            backup_genset_kw=500, backup_fuel_hours=48,
        )
    ]
    merge_rows(fake_city, "critical_sites", rows)

    overlaid = load_city_with_overlay(fake_city)
    updated = next(s for s in overlaid.sites if s.id == hospital.id)
    assert updated.backup_genset_kw == 500
    assert len(overlaid.sites) == len(city.sites)  # enriched in place, not duplicated


def test_critical_site_enrichment_row_missing_tier_falls_back_to_the_existing_sites_tier(fake_city):
    """S8 pilot fix round 2 item 12: an overlay file is a plain dict read back from disk, not
    re-validated against `CriticalSiteRow` -- a retier-only row that (e.g. from an older schema, or
    a hand-edited file) omits `tier` must not `KeyError` every run reading this city's overlay; it
    should just leave the existing site's own tier untouched, exactly like a missing `kind` already
    falls back to `existing.kind`."""
    city = load_city(fake_city)
    hospital = next(s for s in city.sites if s.kind == "hospital")
    original_tier = hospital.tier

    overlay_path = overlay_dir(fake_city)
    overlay_path.mkdir(parents=True, exist_ok=True)
    (overlay_path / "critical_sites.json").write_text(
        json.dumps([{"osm_id": hospital.id, "name": hospital.name, "backup_genset_kw": 500}])
    )

    overlaid = load_city_with_overlay(fake_city)
    updated = next(s for s in overlaid.sites if s.id == hospital.id)
    assert updated.tier == original_tier
    assert updated.backup_genset_kw == 500


def test_critical_site_with_a_stale_osm_id_and_no_latlon_fallback_is_skipped_not_raised(fake_city):
    """S8 pilot fix round 2 item 15: an `osm_id`-only row is valid at import-validation time
    (`CriticalSiteRow._location_or_reference` only requires ONE of osm_id/lat-lon), but the site it
    referenced can later disappear from the pack (e.g. a re-fetched OSM snapshot dropped that
    feature) -- the module docstring documents this as "skipped, not raised"; this is the missing
    regression test for that path."""
    city = load_city(fake_city)
    rows = [
        CriticalSiteRow(osm_id="no-longer-in-this-pack", name="Ghost Site", tier="T1", kind="shelter")
    ]
    merge_rows(fake_city, "critical_sites", rows)

    overlaid = load_city_with_overlay(fake_city)
    assert len(overlaid.sites) == len(city.sites)
    assert not any(s.name == "Ghost Site" for s in overlaid.sites)


def test_new_charger_is_added_as_a_t4_charger_site(fake_city):
    city = load_city(fake_city)
    rows = [
        ChargerRow(
            id="new-charger", name="New Charger", lat=city.cells[0].centroid_lat,
            lon=city.cells[0].centroid_lon, max_kw=22,
        )
    ]
    merge_rows(fake_city, "chargers", rows)

    overlaid = load_city_with_overlay(fake_city)
    added = next(s for s in overlaid.sites if s.id == "new-charger")
    assert added.kind == "charger"
    assert added.tier.value == "T4"


def test_outage_group_override_changes_the_cells_group_id(fake_city):
    city = load_city(fake_city)
    cell = city.cells[0]
    other_group = next(g for g in ("1.1", "1.2", "2.1", "2.2") if g != cell.group_id)
    merge_rows(fake_city, "outage_groups", [OutageGroupRow(cell_id=cell.id, group_id=other_group)])

    overlaid = load_city_with_overlay(fake_city)
    updated = next(c for c in overlaid.cells if c.id == cell.id)
    assert updated.group_id == other_group


def test_apply_der_overlay_adds_a_genset_wired_to_its_site(fake_city):
    city = load_city(fake_city)
    hospital = next(s for s in city.sites if s.kind == "hospital")
    merge_rows(fake_city, "gensets", [GensetRow(site_id=hospital.id, kw=300, fuel_hours=24)])

    fleet = build_der_fleet(city, coldest_temp_c=-10.0)
    baseline_genset_count = len(fleet.gensets)
    overlaid_fleet = apply_der_overlay(fake_city, city, fleet)

    assert len(overlaid_fleet.gensets) == baseline_genset_count + 1
    new_genset = next(g for g in overlaid_fleet.gensets if g.kw == 300)
    assert overlaid_fleet.host_site_ids[new_genset.id] == hospital.id


def test_apply_der_overlay_skips_a_genset_whose_site_no_longer_exists(fake_city):
    city = load_city(fake_city)
    merge_rows(fake_city, "gensets", [GensetRow(site_id="does-not-exist", kw=300, fuel_hours=24)])
    fleet = build_der_fleet(city, coldest_temp_c=-10.0)
    overlaid_fleet = apply_der_overlay(fake_city, city, fleet)
    assert overlaid_fleet.gensets == fleet.gensets  # unchanged, not raised


def test_run_manager_overlay_summary_is_empty_for_a_baseline_run(fake_city, monkeypatch):
    """S8 pilot fix round 2 item 9: `?baseline=true` runs on the untouched OSM pack -- the overlay
    is never applied to `ctx` for that run, so a non-empty `overlay_summary` would falsely claim
    imported data shaped it. Only the non-baseline run for the same city should report the rows."""
    from types import SimpleNamespace

    from lumen_sim.api import runs as runs_module
    from lumen_sim.api.runs import RunManager

    hospital = next(s for s in load_city(fake_city).sites if s.kind == "hospital")
    merge_rows(fake_city, "gensets", [GensetRow(site_id=hospital.id, kw=300, fuel_hours=24)])

    class _FakeStepper:
        def run(self, controller, n_ticks, on_tick=None):
            return SimpleNamespace(to_dict=lambda: {})

    monkeypatch.setattr(runs_module, "build_stepper", lambda ctx, n_ticks: _FakeStepper())
    monkeypatch.setattr(runs_module, "compute_kpis", lambda **kwargs: {})

    manager = RunManager()
    baseline_run = manager.create(
        "valencia_blackout", "tallinn_line_rotation", max_ticks=1, city_id=fake_city, baseline=True,
    )
    overlay_run = manager.create(
        "valencia_blackout", "tallinn_line_rotation", max_ticks=1, city_id=fake_city, baseline=False,
    )

    assert baseline_run.overlay_summary == {}
    assert overlay_run.overlay_summary == {
        "critical_sites": 0, "gensets": 1, "chargers": 0, "outage_groups": 0,
    }


def test_overlay_summary_reports_row_counts_per_kind(fake_city):
    city = load_city(fake_city)
    hospital = next(s for s in city.sites if s.kind == "hospital")
    merge_rows(fake_city, "gensets", [GensetRow(site_id=hospital.id, kw=300, fuel_hours=24)])
    merge_rows(
        fake_city, "critical_sites",
        [CriticalSiteRow(id="s1", name="S1", tier="T1", kind="shelter", lat=59.01, lon=24.01)],
    )
    assert overlay_summary(fake_city) == {
        "critical_sites": 1, "gensets": 1, "chargers": 0, "outage_groups": 0,
    }


@pytest.fixture
def isolated_helsinki(tmp_path, monkeypatch):
    """A throwaway copy of the REAL committed Helsinki pack (S8 pilot fix round 2 item 10): the
    test below used to `merge_rows`/`shutil.rmtree` straight into `sim/data/helsinki/overlay/`, the
    actual committed directory -- a crash between the write and the `finally`'s cleanup, or a
    concurrent worker touching the same pack, could have destroyed real pilot data. This copies
    Helsinki's committed snapshot files into `tmp_path` and points every `SNAPSHOT_DIR` reference
    at it, so the real directory is never touched, while the test still exercises Helsinki's real
    geography (a real hospital site, real cell/district structure) rather than a synthetic fixture
    city -- the acceptance case this test proves is specifically about a *real* committed pack."""
    import lumen_sim.citypack.build as build_module
    import lumen_sim.data.loaders as loaders
    import lumen_sim.data.snapshot_io as snapshot_io
    import lumen_sim.imports.merge as merge_module

    helsinki_src = REAL_SNAPSHOT_DIR / "helsinki"
    helsinki_dst = tmp_path / "helsinki"
    shutil.copytree(helsinki_src, helsinki_dst)

    monkeypatch.setattr(snapshot_io, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(loaders, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(merge_module, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(build_module, "SNAPSHOT_DIR", tmp_path)
    return "helsinki"


def test_genset_overlay_at_a_backup_free_t0_site_closes_capacity_gap_through_build_context(
    isolated_helsinki,
):
    """The Phase B item 14 acceptance case, at the level `GET /scenarios/{id}/capacity-gap` and
    `GET /runs/{id}/capacity-gap` actually use: importing a genset at a T0 site with no existing
    backup must reduce the citywide worst-hour capacity gap through `build_context` -- proof the
    overlay is read on the real context-building path (`?baseline=true` skips it; the default
    doesn't), not just written to disk and ignored. (A full Stepper run's *tier-level* shed is a
    weaker signal here: Helsinki's `tallinn_coldsnap` run already fully serves T0 with zero shed
    before this genset is added, so nothing would visibly change downstream of the controller's own
    dispatch choices -- the capacity-gap KPI is deficit-vs-capacity math, upstream of dispatch, and
    responds to added genset kW unconditionally.)"""
    city_id = isolated_helsinki
    hospital = next(
        s for s in load_city(city_id).sites if s.kind == "hospital" and s.backup_genset_kw is None
    )
    overlay_dir(city_id).mkdir(parents=True, exist_ok=True)
    merge_rows(city_id, "gensets", [GensetRow(site_id=hospital.id, kw=5000, fuel_hours=200)])

    baseline_ctx = build_context("tallinn_coldsnap", city_id, baseline=True)
    overlay_ctx = build_context("tallinn_coldsnap", city_id, baseline=False)

    baseline_gap = capacity_gap(
        baseline_ctx.city, baseline_ctx.fleet.ev_clusters, baseline_ctx.fleet.gensets,
        baseline_ctx.fleet.batteries, baseline_ctx.scenario.weather_series_c, baseline_ctx.scenario.start,
    )
    overlay_gap = capacity_gap(
        overlay_ctx.city, overlay_ctx.fleet.ev_clusters, overlay_ctx.fleet.gensets,
        overlay_ctx.fleet.batteries, overlay_ctx.scenario.weather_series_c, overlay_ctx.scenario.start,
    )
    assert overlay_gap.gensets_kw == baseline_gap.gensets_kw + 5000
    assert overlay_gap.gap_kw == baseline_gap.gap_kw - 5000
