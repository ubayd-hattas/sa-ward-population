from pathlib import Path

import numpy as np
import polars as pl
import pytest
import shapely
from conftest import WARDS_2011, WARDS_2016, WARDS_2020, FakeRaw, build_fake_raw
from shapely.geometry import GeometryCollection, LineString, MultiPolygon, Polygon, box

from wardpop import config
from wardpop.ingest.geometry import (
    WARD_FILES,
    equal_area_km2,
    geodesic_area_km2,
    polygonal,
)
from wardpop.ingest.raw import IngestError
from wardpop.ingest.tables import run_ingest, write_tables
from wardpop.schemas import WARD_PARENT_CODES
from wardpop.wards import read_wards

# A one-degree cell near 30 degrees south. Web Mercator stretches area by 1/cos(lat)^2 there,
# about a third more, so measuring in EPSG:3857 would fail these tests by a wide margin.
CELL = np.array([box(25.0, -31.0, 26.0, -30.0)], dtype=object)


def test_equal_area_matches_geodesic_area() -> None:
    area = equal_area_km2(CELL, config.STORED_CRS)[0]
    assert area == pytest.approx(geodesic_area_km2(CELL)[0], rel=1e-4)
    assert 10_000 < area < 11_000  # about 111 km north-south by 96 km east-west


def test_web_mercator_area_would_be_wrong() -> None:
    import geopandas as gpd

    mercator = gpd.GeoSeries(CELL, crs=config.STORED_CRS).to_crs("EPSG:3857").area.iloc[0] / 1e6
    assert mercator / geodesic_area_km2(CELL)[0] > 1.25


def test_polygonal_keeps_polygons_and_drops_lines() -> None:
    square = box(0, 0, 1, 1)
    collection = GeometryCollection([square, LineString([(2, 2), (3, 3)])])
    assert polygonal(collection).equals(square)
    two = GeometryCollection([square, box(2, 0, 3, 1)])
    assert isinstance(polygonal(two), MultiPolygon)
    with pytest.raises(IngestError, match="no polygonal part"):
        polygonal(LineString([(0, 0), (1, 1)]))


def test_spike_repair_keeps_the_area() -> None:
    spiky = Polygon([(0, 0), (2, 0), (2, 1), (3, 1), (2, 1), (2, 2), (0, 2)])
    assert not spiky.is_valid
    fixed = polygonal(shapely.make_valid(spiky))
    assert fixed.is_valid
    assert fixed.area == pytest.approx(spiky.area)


def test_specs_agree_with_schemas() -> None:
    for spec in WARD_FILES:
        own = spec.parent_codes_year == spec.boundary_year
        assert WARD_PARENT_CODES[spec.boundary_year] == own


def test_boundary_checks_report_dedupe_and_repair(fake_raw: FakeRaw) -> None:
    result = run_ingest(fake_raw.raw_dir, fake_raw.manifest)
    details = {c.name: c.detail for c in result.checks}
    assert details["wards 2011: duplicate records are exact copies (geometry point for point)"] == (
        "3 copies dropped, first kept; each repeated code appears [2] times"
    )
    assert details["wards 2011: every geometry is a valid polygon in EPSG:3857"].startswith(
        "1 repaired [10101002]"
    )
    assert details["wards 2020: duplicate records"] == "none"
    assert any("2016 codes" in note for note in result.notes)


def test_ward_tables_keep_their_own_codes_and_years(fake_raw: FakeRaw) -> None:
    geo = run_ingest(fake_raw.raw_dir, fake_raw.manifest).geo_tables
    for name, wards, year in (
        ("wards_2020", WARDS_2020, 2020),
        ("wards_2016", WARDS_2016, 2016),
        ("wards_2011", WARDS_2011, 2011),
    ):
        table = geo[name]
        assert list(table["ward_id"]) == list(wards)
        assert set(table["boundary_year"]) == {year}
        assert table.crs.to_epsg() == 4326


def test_2020_parents_are_derived(fake_raw: FakeRaw) -> None:
    wards = run_ingest(fake_raw.raw_dir, fake_raw.manifest).geo_tables["wards_2020"]
    rows = wards[["ward_id", "muni_code", "district_code", "province_code", "province"]]
    assert rows.values.tolist() == [
        ["19100001", "CPT", "CPT", "1", "WC"],
        ["19100002", "CPT", "CPT", "1", "WC"],
        ["10101001", "WC011", "DC1", "1", "WC"],
        ["10101002", "WC011", "DC1", "1", "WC"],
        ["10102001", "WC012", "DC1", "1", "WC"],
    ]


def test_areas_are_equal_area_and_add_up_across_vintages(fake_raw: FakeRaw) -> None:
    geo = run_ingest(fake_raw.raw_dir, fake_raw.manifest).geo_tables
    whole_box = geodesic_area_km2(np.array([box(18.0, -34.0, 19.0, -33.0)], dtype=object))[0]
    for table in geo.values():
        assert table["area_km2"].sum() == pytest.approx(whole_box, rel=1e-4)


def test_written_tables_read_back_with_polars_only(fake_raw: FakeRaw, tmp_path: Path) -> None:
    write_tables(run_ingest(fake_raw.raw_dir, fake_raw.manifest), tmp_path)
    for year, wards in ((2020, WARDS_2020), (2016, WARDS_2016), (2011, WARDS_2011)):
        frame = read_wards(year, tmp_path)  # validates against the schema
        assert frame.schema["ward_id"] == pl.String
        assert frame.schema["boundary_year"] == pl.Int16
        assert frame.schema["geometry"] == pl.Binary
        assert frame["ward_id"].to_list() == list(wards)
        shapes = shapely.from_wkb(frame["geometry"].to_numpy())
        assert shapely.is_valid(shapes).all()
    old = read_wards(2011, tmp_path)
    assert old["muni_code"].is_null().all()
    assert old["district_code"].is_null().all()


@pytest.mark.parametrize("corrupt", ["duplicate_differs", "duplicate_geometry_differs"])
def test_duplicates_that_differ_stop_the_run(tmp_path: Path, corrupt: str) -> None:
    fake = build_fake_raw(tmp_path, corrupt=corrupt)
    with pytest.raises(IngestError, match=r"repeated with different content \[10101001\]"):
        run_ingest(fake.raw_dir, fake.manifest)


def test_wrong_projection_stops_the_run(tmp_path: Path) -> None:
    fake = build_fake_raw(tmp_path, corrupt="wrong_crs")
    with pytest.raises(IngestError, match="expected EPSG:3857"):
        run_ingest(fake.raw_dir, fake.manifest)


def test_shape_area_field_is_never_read(fake_raw: FakeRaw) -> None:
    for spec in WARD_FILES:
        assert "Shape__Are" not in spec.fields
    geo = run_ingest(fake_raw.raw_dir, fake_raw.manifest).geo_tables
    # The fixture writes Shape__Are as 1,000 km2 per ward; the stored area is the real one.
    assert "Shape__Are" not in geo["wards_2016"].columns
    strip = geodesic_area_km2(np.array([box(18.0, -34.0, 18.25, -33.0)], dtype=object))[0]
    assert geo["wards_2016"]["area_km2"].to_list() == pytest.approx([strip] * 4, rel=1e-4)


def test_geodesic_area_ignores_ring_direction() -> None:
    clockwise = Polygon(list(box(20.0, -30.0, 21.0, -29.0).exterior.coords)[::-1])
    counter = box(22.0, -30.0, 23.0, -29.0)
    both = np.array([MultiPolygon([clockwise, counter])], dtype=object)
    parts = geodesic_area_km2(np.array([clockwise, counter], dtype=object))
    assert geodesic_area_km2(both)[0] == pytest.approx(parts.sum())
    assert (parts > 0).all()
    holed = Polygon(
        box(20.0, -30.0, 21.0, -29.0).exterior.coords,
        [box(20.4, -29.6, 20.6, -29.4).exterior.coords],
    )
    expected = (
        parts[0] - geodesic_area_km2(np.array([box(20.4, -29.6, 20.6, -29.4)], dtype=object))[0]
    )
    assert geodesic_area_km2(np.array([holed], dtype=object))[0] == pytest.approx(expected)


def test_measuring_area_in_web_mercator_fails_the_area_check(
    fake_raw: FakeRaw, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "EQUAL_AREA_CRS", "EPSG:3857")
    result = run_ingest(fake_raw.raw_dir, fake_raw.manifest)
    failed = {c.name for c in result.checks if not c.ok}
    assert failed == {f"wards {y}: equal-area and geodesic areas agree" for y in (2020, 2016, 2011)}


@pytest.mark.parametrize(
    ("key", "check"),
    [("records", "record count"), ("unique_ward_ids", "unique ward codes")],
)
def test_manifest_counts_for_boundary_files_are_checked(
    fake_raw: FakeRaw, key: str, check: str
) -> None:
    import json

    manifest = json.loads(fake_raw.manifest.read_text(encoding="utf-8"))
    for record in manifest["files"]:
        if record["logical_name"] == "mdb_wards_2016_shapefile":
            record[key] += 1
    fake_raw.manifest.write_text(json.dumps(manifest), encoding="utf-8")
    result = run_ingest(fake_raw.raw_dir, fake_raw.manifest)
    assert {c.name for c in result.checks if not c.ok} == {f"wards 2016: {check}"}


def test_read_wards_refuses_a_file_in_another_crs(fake_raw: FakeRaw, tmp_path: Path) -> None:
    result = run_ingest(fake_raw.raw_dir, fake_raw.manifest)
    write_tables(result, tmp_path)
    result.geo_tables["wards_2016"].to_crs("EPSG:3857").to_parquet(
        tmp_path / "wards_2016.parquet", index=False
    )
    with pytest.raises(ValueError, match="expected EPSG:4326"):
        read_wards(2016, tmp_path)
