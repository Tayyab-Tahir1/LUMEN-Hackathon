"""Tests for `osm_fetch.fetch_buildings_with_fallback`'s mirror/bbox retry order.

Network is mocked at `_post_overpass_once` (the single-attempt HTTP call) so nothing here touches
the network; only the retry/fallback control flow is under test.
"""

from lumen_sim.data import osm_fetch

BBOX = (0.0, 0.0, 1.0, 1.0)


def test_succeeds_on_a_later_mirror_without_shrinking_the_bbox(tmp_path, monkeypatch):
    calls = []

    def fake_post_once(client, query, url):
        calls.append(url)
        if url != osm_fetch.OVERPASS_URLS[-1]:
            raise osm_fetch.OverpassResponseError("simulated failure")
        return {"elements": [{"id": 1}]}

    monkeypatch.setattr(osm_fetch, "_post_overpass_once", fake_post_once)
    cache_path = tmp_path / "residential_buildings.json"

    data, used_bbox = osm_fetch.fetch_buildings_with_fallback(BBOX, cache_path)

    assert used_bbox == BBOX
    assert calls == list(osm_fetch.OVERPASS_URLS)


def test_shrinks_bbox_only_after_every_mirror_fails_on_the_full_bbox(tmp_path, monkeypatch):
    calls = []

    def fake_post_once(client, query, url):
        calls.append(url)
        if len(calls) <= len(osm_fetch.OVERPASS_URLS):
            raise osm_fetch.OverpassResponseError("full bbox always fails")
        return {"elements": [{"id": 1}]}

    monkeypatch.setattr(osm_fetch, "_post_overpass_once", fake_post_once)
    cache_path = tmp_path / "residential_buildings.json"

    data, used_bbox = osm_fetch.fetch_buildings_with_fallback(BBOX, cache_path)

    assert used_bbox != BBOX
    assert len(calls) == len(osm_fetch.OVERPASS_URLS) + 1  # every mirror on full bbox, then one on smaller


def test_raises_when_every_mirror_fails_on_both_bboxes(tmp_path, monkeypatch):
    def fake_post_once(client, query, url):
        raise osm_fetch.OverpassResponseError("always fails")

    monkeypatch.setattr(osm_fetch, "_post_overpass_once", fake_post_once)
    cache_path = tmp_path / "residential_buildings.json"

    import pytest

    with pytest.raises(RuntimeError):
        osm_fetch.fetch_buildings_with_fallback(BBOX, cache_path)
