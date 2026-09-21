"""Unit tests for `lumen_sim.imports.validate.parse_csv`: row-level validation of the four
bring-your-data templates."""

from lumen_sim.imports.models import ChargerRow, CriticalSiteRow, GensetRow, OutageGroupRow
from lumen_sim.imports.validate import MAX_UPLOAD_BYTES, parse_csv


def test_parses_the_committed_critical_sites_template():
    content = (
        b"id,osm_id,name,tier,kind,lat,lon,floor_area_m2,backup_genset_kw,backup_fuel_hours\n"
        b"site-001,,Central Hospital,T0,hospital,60.1699,24.9384,15000,900,48\n"
        b"site-002,osm-node-123456,Riverside Water Works,T0,water_works,,,2000,,\n"
    )
    result = parse_csv("critical_sites", content)
    assert result.ok
    assert len(result.valid_rows) == 2
    assert isinstance(result.valid_rows[0], CriticalSiteRow)
    assert result.valid_rows[0].tier.value == "T0"
    assert result.valid_rows[1].osm_id == "osm-node-123456"


def test_row_missing_location_and_osm_id_is_a_row_level_error_not_a_hard_failure():
    content = (
        b"id,osm_id,name,tier,kind,lat,lon,floor_area_m2,backup_genset_kw,backup_fuel_hours\n"
        b"good,,Good Site,T1,school,60.17,24.94,,,\n"
        b"bad,,Bad Site,T1,school,,,,, \n"
    )
    result = parse_csv("critical_sites", content)
    assert not result.ok
    assert len(result.valid_rows) == 1
    assert result.valid_rows[0].id == "good"
    assert len(result.errors) == 1
    assert result.errors[0].row == 3  # header is row 1, "good" is row 2, "bad" is row 3
    assert "osm_id" in result.errors[0].message or "lat" in result.errors[0].message


def test_unknown_tier_is_reported_with_the_offending_row_number():
    content = (
        b"id,osm_id,name,tier,kind,lat,lon,floor_area_m2,backup_genset_kw,backup_fuel_hours\n"
        b"x,,X,T9,school,60.17,24.94,,,\n"
    )
    result = parse_csv("critical_sites", content)
    assert not result.ok
    assert result.errors[0].row == 2


def test_gensets_template_parses():
    content = b"id,site_id,kw,fuel_hours,min_load_frac\ngenset-001,site-001,900,48,0.3\n"
    result = parse_csv("gensets", content)
    assert result.ok
    assert isinstance(result.valid_rows[0], GensetRow)
    assert result.valid_rows[0].kw == 900


def test_gensets_zero_kw_is_rejected():
    content = b"id,site_id,kw,fuel_hours,min_load_frac\ngenset-001,site-001,0,48,0.3\n"
    result = parse_csv("gensets", content)
    assert not result.ok


def test_chargers_template_parses_bidirectional_bool():
    content = (
        b"id,name,osm_id,lat,lon,max_kw,connector_count,bidirectional\n"
        b"charger-001,School Hub,,60.17,24.94,11,4,true\n"
    )
    result = parse_csv("chargers", content)
    assert result.ok
    row = result.valid_rows[0]
    assert isinstance(row, ChargerRow)
    assert row.bidirectional is True
    assert row.connector_count == 4


def test_outage_groups_rejects_an_unknown_group_id():
    content = b"cell_id,osm_site_id,group_id\ncell-1,,9.9\n"
    result = parse_csv("outage_groups", content)
    assert not result.ok


def test_outage_groups_accepts_a_known_group_id():
    content = b"cell_id,osm_site_id,group_id\ncell-1,,3.2\n"
    result = parse_csv("outage_groups", content)
    assert result.ok
    assert isinstance(result.valid_rows[0], OutageGroupRow)


def test_file_over_the_upload_cap_is_rejected_before_parsing():
    oversized = b"id,name\n" + b"a,b\n" * (MAX_UPLOAD_BYTES)
    result = parse_csv("critical_sites", oversized)
    assert not result.ok
    assert result.errors[0].row == 0


def test_row_with_more_fields_than_the_header_is_a_row_error_not_a_crash():
    content = (
        b"id,osm_id,name,tier,kind,lat,lon,floor_area_m2,backup_genset_kw,backup_fuel_hours\n"
        b"good,,Good Site,T1,school,60.17,24.94,,,\n"
        b"bad,,Bad Site,T1,school,60.17,24.94,,,,extra1,extra2\n"
    )
    result = parse_csv("critical_sites", content)
    assert not result.ok
    assert len(result.valid_rows) == 1
    assert result.valid_rows[0].id == "good"
    assert result.errors[0].row == 3
    assert "more column" in result.errors[0].message


def test_duplicate_explicit_id_within_one_file_is_a_row_error():
    content = (
        b"id,osm_id,name,tier,kind,lat,lon,floor_area_m2,backup_genset_kw,backup_fuel_hours\n"
        b"dup,,First,T1,school,60.17,24.94,,,\n"
        b"dup,,Second,T1,school,60.18,24.95,,,\n"
    )
    result = parse_csv("critical_sites", content)
    assert not result.ok
    assert len(result.valid_rows) == 1
    assert result.valid_rows[0].name == "First"
    assert "duplicate id 'dup'" in result.errors[0].message
    assert result.errors[0].row == 3


def test_blank_ids_never_count_as_duplicates():
    content = (
        b"id,osm_id,name,tier,kind,lat,lon,floor_area_m2,backup_genset_kw,backup_fuel_hours\n"
        b",,First,T1,school,60.17,24.94,,,\n"
        b",,Second,T1,school,60.18,24.95,,,\n"
    )
    result = parse_csv("critical_sites", content)
    assert result.ok
    assert len(result.valid_rows) == 2


def test_more_than_5000_rows_is_rejected_outright():
    from lumen_sim.imports.validate import MAX_ROWS_PER_IMPORT

    header = b"id,osm_id,name,tier,kind,lat,lon,floor_area_m2,backup_genset_kw,backup_fuel_hours\n"
    row = b",,X,T1,school,60.17,24.94,,,\n"
    content = header + row * (MAX_ROWS_PER_IMPORT + 1)
    result = parse_csv("critical_sites", content)
    assert not result.ok
    assert len(result.valid_rows) == 0
    assert "5000" in result.errors[0].message or str(MAX_ROWS_PER_IMPORT) in result.errors[0].message


def test_errors_are_capped_with_a_summary_count():
    from lumen_sim.imports.validate import MAX_ERRORS_REPORTED

    header = b"id,osm_id,name,tier,kind,lat,lon,floor_area_m2,backup_genset_kw,backup_fuel_hours\n"
    bad_row = b",,X,T9,school,60.17,24.94,,,\n"  # invalid tier -> always errors
    content = header + bad_row * (MAX_ERRORS_REPORTED + 10)
    result = parse_csv("critical_sites", content)
    assert not result.ok
    assert len(result.errors) == MAX_ERRORS_REPORTED + 1  # + the "N more" summary
    assert "more row" in result.errors[-1].message


def test_unknown_kind_raises():
    import pytest

    with pytest.raises(KeyError):
        parse_csv("not_a_real_kind", b"a,b\n1,2\n")
