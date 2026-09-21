"""Unit tests for `lumen_sim.citypack.build.build_city_pack`, the generalised (non-Tallinn)
city-pack pipeline. All tests use `offline_fixture=True` (`citypack.fixtures.synthetic_raw`), so
nothing here touches the network -- the same no-network guarantee the existing `test_partition.py`
/ `test_osm_fetch.py` suite holds for the Tallinn-specific pipeline.
"""

import json

import pytest

from lumen_sim.citypack.build import build_city_pack
from lumen_sim.data.loaders import load_city

BBOX = (24.0, 59.0, 24.02, 59.02)
EPSG = 32635


def _redirect_snapshot_dir(monkeypatch, tmp_path):
    """`snapshot_io`, `loaders` and `citypack.build` each import `SNAPSHOT_DIR` by value, so all
    three module-level bindings must be patched for a test to read back what it just wrote."""
    import lumen_sim.data.loaders as loaders
    import lumen_sim.data.snapshot_io as snapshot_io

    monkeypatch.setattr(snapshot_io, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(loaders, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr("lumen_sim.citypack.build.SNAPSHOT_DIR", tmp_path)


def test_offline_fixture_builds_a_loadable_city_pack(tmp_path, monkeypatch):
    _redirect_snapshot_dir(monkeypatch, tmp_path)

    report = build_city_pack(
        city_id="fixturetown",
        name="Fixturetown",
        bbox=BBOX,
        epsg=EPSG,
        target_population=4_000,
        offline_fixture=True,
    )

    assert report["districts"] == 4
    assert report["cells"] == 4  # one grid cell per fixture district -- each is too small to split
    assert report["edges"] == 8
    assert report["graph_components"] == 1
    assert report["sites"] == 16
    assert report["chargers"] == 4
    assert report["sites_per_tier"]["T0"] == 4  # one hospital per fixture district
    assert report["population_total"] == 4_000
    assert report["warnings"] == []

    city = load_city("fixturetown")
    assert city.id == "fixturetown"
    assert len(city.districts) == 4
    assert sum(c.population_estimate for c in city.cells) == 4_000


def test_offline_fixture_patches_timezone_and_tso_into_city_json(tmp_path, monkeypatch):
    _redirect_snapshot_dir(monkeypatch, tmp_path)

    build_city_pack(
        city_id="fixturetown2",
        name="Fixturetown2",
        bbox=BBOX,
        epsg=EPSG,
        target_population=1_000,
        timezone="Europe/Helsinki",
        tso="Fingrid",
        offline_fixture=True,
    )

    meta = json.loads((tmp_path / "fixturetown2" / "city.json").read_text())
    assert meta["timezone"] == "Europe/Helsinki"
    assert meta["tso"] == "Fingrid"
    assert meta["admin_level"] == 9
    # the extra keys must not break loaders.load_city, which only reads the keys it always read.
    assert load_city("fixturetown2").id == "fixturetown2"


def test_no_hospital_in_fixture_warns_about_missing_t0_site(tmp_path, monkeypatch):
    import lumen_sim.citypack.fixtures as fixtures

    _redirect_snapshot_dir(monkeypatch, tmp_path)

    original_synthetic_raw = fixtures.synthetic_raw

    def no_hospital(bbox):
        districts_raw, poi_raw, buildings_raw = original_synthetic_raw(bbox)
        poi_raw = {
            "elements": [e for e in poi_raw["elements"] if e["tags"].get("amenity") != "hospital"]
        }
        return districts_raw, poi_raw, buildings_raw

    monkeypatch.setattr(fixtures, "synthetic_raw", no_hospital)

    report = build_city_pack(
        city_id="fixturetown3",
        name="Fixturetown3",
        bbox=BBOX,
        epsg=EPSG,
        target_population=1_000,
        offline_fixture=True,
    )
    assert any("T0/T0-D" in w for w in report["warnings"])


def test_raises_when_no_districts_are_parsed(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "lumen_sim.citypack.build.fixtures.synthetic_raw",
        lambda bbox: ({"elements": []}, {"elements": []}, {"elements": []}),
    )
    with pytest.raises(RuntimeError, match="no districts parsed"):
        build_city_pack(
            city_id="emptytown",
            name="Emptytown",
            bbox=BBOX,
            epsg=EPSG,
            target_population=1_000,
            offline_fixture=True,
        )
