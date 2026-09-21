"""Unit tests for `lumen_sim.imports.merge.merge_rows`: overlay write + added/retiered/unmatched
diff, against a tiny fake city pack (no network, does not touch the real `sim/data/` tree)."""

import json

import pytest

from lumen_sim.imports.merge import import_history, merge_rows, overlay_dir
from lumen_sim.imports.models import CriticalSiteRow, GensetRow, OutageGroupRow


@pytest.fixture
def fake_city(tmp_path, monkeypatch):
    import lumen_sim.data.loaders as loaders
    import lumen_sim.data.snapshot_io as snapshot_io
    import lumen_sim.imports.merge as merge_module

    monkeypatch.setattr(snapshot_io, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(loaders, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(merge_module, "SNAPSHOT_DIR", tmp_path)

    import lumen_sim.citypack.build as build_module
    from lumen_sim.citypack.build import build_city_pack

    monkeypatch.setattr(build_module, "SNAPSHOT_DIR", tmp_path)
    build_city_pack(
        city_id="fixturetown",
        name="Fixturetown",
        bbox=(24.0, 59.0, 24.02, 59.02),
        epsg=32635,
        target_population=1_000,
        offline_fixture=True,
    )
    return "fixturetown"


def test_new_critical_site_is_added(fake_city):
    rows = [CriticalSiteRow(id="new-1", name="New Shelter", tier="T1", kind="shelter", lat=59.01, lon=24.01)]
    diff = merge_rows(fake_city, "critical_sites", rows)
    assert diff.added == ["new-1"]
    assert diff.retiered == []
    assert diff.unmatched == []

    written = json.loads((overlay_dir(fake_city) / "critical_sites.json").read_text())
    assert written == [rows[0].model_dump()]


def test_reimporting_the_same_row_is_neither_added_nor_retiered(fake_city):
    rows = [
        CriticalSiteRow(id="stable-1", name="Stable Site", tier="T1", kind="school", lat=59.01, lon=24.01)
    ]
    merge_rows(fake_city, "critical_sites", rows)
    diff = merge_rows(fake_city, "critical_sites", rows)
    assert diff.added == []
    assert diff.retiered == []


def test_tier_change_on_reimport_is_retiered(fake_city):
    original = [
        CriticalSiteRow(id="site-a", name="Site A", tier="T2", kind="supermarket", lat=59.01, lon=24.01)
    ]
    merge_rows(fake_city, "critical_sites", original)
    changed = [
        CriticalSiteRow(id="site-a", name="Site A", tier="T1", kind="supermarket", lat=59.01, lon=24.01)
    ]
    diff = merge_rows(fake_city, "critical_sites", changed)
    assert diff.retiered == ["site-a"]
    assert diff.added == []


def test_genset_referencing_unknown_site_id_is_unmatched(fake_city):
    rows = [GensetRow(id="genset-x", site_id="does-not-exist", kw=100, fuel_hours=24)]
    diff = merge_rows(fake_city, "gensets", rows)
    assert diff.unmatched == ["genset-x"]


def test_genset_referencing_an_osm_baseline_site_is_matched(fake_city):
    from lumen_sim.data.loaders import load_city

    city = load_city(fake_city)
    hospital = next(s for s in city.sites if s.kind == "hospital")
    rows = [GensetRow(id="genset-real", site_id=hospital.id, kw=100, fuel_hours=24)]
    diff = merge_rows(fake_city, "gensets", rows)
    assert diff.unmatched == []
    assert diff.added == ["genset-real"]


def test_genset_referencing_a_just_imported_critical_site_is_matched(fake_city):
    merge_rows(
        fake_city,
        "critical_sites",
        [
            CriticalSiteRow(
                id="new-hospital", name="New Hospital", tier="T0", kind="hospital", lat=59.01, lon=24.01
            )
        ],
    )
    diff = merge_rows(
        fake_city, "gensets", [GensetRow(id="g1", site_id="new-hospital", kw=500, fuel_hours=48)]
    )
    assert diff.unmatched == []


def test_import_history_accumulates_across_calls(fake_city):
    merge_rows(
        fake_city,
        "critical_sites",
        [CriticalSiteRow(id="a", name="A", tier="T1", kind="school", lat=59.0, lon=24.0)],
    )
    merge_rows(fake_city, "gensets", [GensetRow(id="g", site_id="a", kw=10, fuel_hours=1)])
    history = import_history(fake_city)
    assert [h["kind"] for h in history] == ["gensets", "critical_sites"]  # newest first


def test_import_history_respects_limit(fake_city):
    for i in range(3):
        merge_rows(
            fake_city,
            "critical_sites",
            [CriticalSiteRow(id=f"a{i}", name="A", tier="T1", kind="school", lat=59.0, lon=24.0)],
        )
    history = import_history(fake_city, limit=2)
    assert len(history) == 2
    assert history[0]["added"] == ["a2"]  # newest first


def test_outage_group_osm_site_id_is_resolved_to_a_cell_id(fake_city):
    from lumen_sim.data.loaders import load_city

    city = load_city(fake_city)
    hospital = next(s for s in city.sites if s.kind == "hospital")
    rows = [OutageGroupRow(osm_site_id=hospital.id, group_id="1.1")]
    merge_rows(fake_city, "outage_groups", rows)

    written = json.loads((overlay_dir(fake_city) / "outage_groups.json").read_text())
    assert written[0]["osm_site_id"] == hospital.id
    assert written[0]["cell_id"] == hospital.cell_id


def test_unknown_city_raises_file_not_found():
    with pytest.raises(FileNotFoundError):
        merge_rows("no-such-city", "critical_sites", [])
