"""Feature groups (T1.4): checks, finalise steps, growth and the registry."""

import json
import os
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest
from conftest import FakeEe

from wardpop import config
from wardpop.ee import context, ghsl, landcover, lights, polygons, terrain
from wardpop.ee.feature_groups import GROUPS, all_features
from wardpop.ee.groups import GroupBatch, GroupError, assemble_group, extract_group, plan_group
from wardpop.ee.growth import GrowthError, growth
from wardpop.ee.upload import chunk_province

WC = ["10101001", "10101002", "19100001", "19100002"]


def quiet(_: str) -> None:
    pass


def raw_row(group_key: str, ward_id: str, area_m2: float) -> dict[str, object]:
    group = GROUPS[group_key]
    row: dict[str, object] = {"ward_id": ward_id}
    for c in group.raw_columns:
        row[c] = area_m2 if c == "valid_area_m2" else 10.0
    if group_key == "v3_sizes":
        row["count_total"] = 10.0 * len(polygons.BINS)  # bins add up to the total
    return row


class GroupFake(FakeEe):
    def __init__(self, wards: pl.DataFrame, **kw: Any) -> None:
        super().__init__(**kw)
        self.areas = dict(wards.select("ward_id", "area_km2").iter_rows())
        self.group_batches: list[GroupBatch] = []

    def start_group_export(self, batch: GroupBatch) -> str:
        self.group_batches.append(batch)
        rows = [raw_row(batch.group.key, w, self.areas[w] * 1e6) for w in batch.ward_ids]
        return self._start(batch.description, batch.output, rows)


def test_group_writes_one_checked_csv(wards: pl.DataFrame, tmp_path: Path) -> None:
    fake = GroupFake(wards)
    chunks = chunk_province(wards, "WC")
    path = extract_group(
        fake,
        GROUPS["lights_2022"],
        wards,
        "WC",
        chunks,
        tmp_path,
        tmp_path / "log.csv",
        echo=quiet,
        sleep=lambda _: None,
    )
    assert path == tmp_path / "lights_2022_WC.csv"
    table = pl.read_csv(path, schema_overrides={"ward_id": pl.String})
    # ward_id and the vintage, then features; no district or province (region identifiers)
    assert table.columns == ["ward_id", "boundary_year", "lights_mean", "lights_sum"]
    assert table["boundary_year"].to_list() == [2020] * 4
    assert table["ward_id"].to_list() == WC
    meta = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["group"]["key"] == "lights_2022"
    assert all(b["crs"].startswith("EPSG:327") for b in meta["batches"])
    assert {b.group.scale_m for b in fake.group_batches} == {100.0}


def test_pilot_checks_but_writes_nothing(wards: pl.DataFrame, tmp_path: Path) -> None:
    fake = GroupFake(wards)
    path = extract_group(
        fake,
        GROUPS["terrain_srtm"],
        wards,
        "WC",
        chunk_province(wards, "WC"),
        tmp_path / "out",
        tmp_path / "log.csv",
        districts=["CPT"],
        echo=quiet,
        sleep=lambda _: None,
    )
    assert path is None
    assert not (tmp_path / "out").exists()


def test_eecu_rate_counts_only_batches_that_ran(wards: pl.DataFrame, tmp_path: Path) -> None:
    fake = GroupFake(wards)
    chunks = chunk_province(wards, "WC")
    args = (fake, GROUPS["lights_2022"], wards, "WC", chunks, tmp_path, tmp_path / "log.csv")
    extract_group(*args, districts=["CPT"], echo=quiet, sleep=lambda _: None)
    lines: list[str] = []
    extract_group(*args, echo=lines.append, sleep=lambda _: None)  # CPT is skipped now
    dc1_km2 = wards.filter(pl.col("district_code") == "DC1")["area_km2"].sum()
    rate = [line for line in lines if "s per km2" in line]
    assert rate == [
        f"lights_2022: EECU: 12 s (0.00 h) for {dc1_km2:,.0f} km2 ({12.5 / dc1_km2:.4f} s per km2)"
    ]


def test_points_lie_inside_their_wards(wards: pl.DataFrame) -> None:
    import shapely

    for batch in plan_group(GROUPS["context_dense_2022"], wards, "WC", chunk_province(wards, "WC")):
        geoms = dict(
            zip(wards["ward_id"], shapely.from_wkb(wards["geometry"].to_numpy()), strict=True)
        )
        for ward_id, (x, y) in zip(batch.ward_ids, batch.points, strict=True):
            assert geoms[ward_id].contains(shapely.Point(x, y))


def rows_for(group_key: str, wards: pl.DataFrame) -> list[dict[str, object]]:
    areas = dict(wards.select("ward_id", "area_km2").iter_rows())
    return [raw_row(group_key, w, areas[w] * 1e6) for w in WC]


def test_missing_ward_fails(wards: pl.DataFrame) -> None:
    with pytest.raises(GroupError, match="ward codes differ"):
        assemble_group(GROUPS["lights_2022"], rows_for("lights_2022", wards)[1:], wards, "WC")


def test_empty_value_fails_unless_allowed(wards: pl.DataFrame) -> None:
    rows = rows_for("lights_2022", wards)
    rows[0]["radiance_area"] = None
    with pytest.raises(GroupError, match="empty values"):
        assemble_group(GROUPS["lights_2022"], rows, wards, "WC")
    v3 = rows_for("v3_sizes", wards)
    v3[0]["area_median"] = None  # allowed: median is empty with no polygons
    v3[0]["count_total"] = 0.0
    for b in polygons.BINS:
        v3[0][f"count_{b}"] = 0.0
    table = assemble_group(GROUPS["v3_sizes"], v3, wards, "WC")
    assert table.filter(pl.col("ward_id") == WC[0])["v3_area_median_m2"].is_null().item()


@pytest.mark.parametrize("factor", [0.5, 1.05])
def test_coverage_off_either_way_fails(wards: pl.DataFrame, factor: float) -> None:
    rows = rows_for("terrain_srtm", wards)
    rows[2]["valid_area_m2"] = float(str(rows[2]["valid_area_m2"])) * factor
    with pytest.raises(GroupError, match="coverage"):
        assemble_group(GROUPS["terrain_srtm"], rows, wards, "WC")


def test_share_outside_zero_to_one_fails(wards: pl.DataFrame) -> None:
    rows = rows_for("ghsl_2020", wards)
    rows[0]["built_surface_nres"] = 50.0  # more non-residential surface than surface (10)
    with pytest.raises(GroupError, match="schema"):
        assemble_group(GROUPS["ghsl_2020"], rows, wards, "WC")


# The constants each group's Earth Engine side depends on, at its current version. A change to
# a constant reuses old exports unless the version is bumped too, so this pin must be updated
# with both: changing either one alone fails the test. Editing a setting here also requires a
# version bump, or old exports with the old setting are reused.
PINNED: dict[str, tuple[str, dict[str, object]]] = {
    "lights_2022": ("1", {"band": "average_masked"}),
    "ghsl_2020": ("1", {"cell_m2": 10_000.0}),
    "terrain_srtm": ("1", {}),
    "landcover_2021": (
        "1",
        {
            "classes": (
                ("tree", (10,)),
                ("shrub", (20,)),
                ("grass", (30,)),
                ("crop", (40,)),
                ("built", (50,)),
                ("bare", (60,)),
                ("water", (80,)),
                ("wetland", (90, 95)),
                ("other", (70, 100)),
            )
        },
    ),
    "v3_sizes": ("1", {"confidence": 0.70, "edges_m2": (20, 60, 150, 400)}),
    "context_dense_2022": (
        "2",
        {"dense_per_km2": 1_000.0, "grid_m": 1_000.0, "search_pixels": 512},
    ),
}


def test_settings_are_pinned_to_their_version() -> None:
    assert set(PINNED) == set(GROUPS)
    for key, group in GROUPS.items():
        assert (group.version, dict(group.settings)) == PINNED[key], (
            f"{key}: settings or version changed; bump the version with any settings change, "
            "then update PINNED"
        )


def frame(**cols: list[float]) -> pl.DataFrame:
    return pl.DataFrame({"ward_id": ["10101001", "10101002"], **cols})


def test_lights_and_terrain_are_area_weighted_means() -> None:
    out = lights.finalise(frame(radiance_area=[2e6, 0.0], valid_area_m2=[1e6, 1e6]))
    assert out["lights_mean"].to_list() == [2.0, 0.0]
    assert out["lights_sum"].to_list() == [2.0, 0.0]
    out = terrain.finalise(
        frame(elevation_area=[100e6, 50e6], slope_area=[5e6, 1e6], valid_area_m2=[1e6, 1e6])
    )
    assert out["elevation_mean_m"].to_list() == [100.0, 50.0]


def test_land_cover_shares_sum_to_one() -> None:
    raw = {f"{n}_m2": [10.0, 0.0] for n in landcover.CLASSES}
    raw["built_m2"] = [10.0, 90.0]
    raw["valid_area_m2"] = [90.0, 90.0]
    out = landcover.finalise(frame(**raw))
    assert out.select(pl.sum_horizontal(pl.exclude("ward_id"))).to_series().to_list() == [
        pytest.approx(1.0),
        pytest.approx(1.0),
    ]
    raw["valid_area_m2"] = [100.0, 90.0]  # shares would not add up
    with pytest.raises(landcover.LandCoverError):
        landcover.finalise(frame(**raw))


def test_ghsl_share_is_empty_without_built_surface() -> None:
    out = ghsl.finalise(
        frame(
            built_surface=[100.0, 0.0],
            built_surface_nres=[25.0, 0.0],
            built_volume_total=[500.0, 0.0],
            built_volume_nres=[100.0, 0.0],
            valid_area_m2=[1.0, 1.0],
        )
    )
    assert out["ghsl_nres_surface_share"].to_list() == [0.25, None]


def test_v3_bins_must_add_up() -> None:
    raw = {f"count_{b}": [1.0, 0.0] for b in polygons.BINS}
    out = polygons.finalise(frame(count_total=[5.0, 0.0], area_median=[40.0, None], **raw))
    assert out["v3_share_lt20"].to_list() == [0.2, None]
    with pytest.raises(polygons.PolygonsError):
        polygons.finalise(frame(count_total=[6.0, 0.0], area_median=[40.0, None], **raw))


def test_local_context(wards: pl.DataFrame) -> None:
    buildings = pl.DataFrame({"ward_id": WC, "built_area_m2": [1e5, 0.0, 2e5, 3e5]})
    out = context.local_context(wards, buildings, "WC")
    assert out.columns == ["ward_id", "boundary_year", "ward_area_km2", "built_share"]
    assert out["built_share"][1] == 0.0
    with pytest.raises(context.LocalContextError, match="missing wards"):
        context.local_context(wards, buildings.head(2), "WC")
    too_big = buildings.with_columns(pl.lit(1e12).alias("built_area_m2"))
    with pytest.raises(context.LocalContextError, match="schema"):
        context.local_context(wards, too_big, "WC")  # built share above 1


def write_meta(
    path: Path,
    year: int,
    version: str | None = "2",
    scale: float = 8.0,
    threshold: float = 0.5,
) -> Path:
    meta: dict[str, Any] = {
        "source": "GOOGLE/Research/open-buildings-temporal/v1",
        "params": {"year": year, "presence_threshold": threshold, "scale_m": scale},
        "batches": [],
    }
    if version is not None:
        meta["method_version"] = version
    path.write_text(json.dumps(meta), encoding="utf-8")
    return path


def test_growth_needs_matching_runs(tmp_path: Path) -> None:
    later = pl.DataFrame(
        {"ward_id": WC[:2], "building_count": [12.0, 5.0], "building_volume_m3": [60.0, 5.0]}
    ).with_columns(pl.lit(2020, dtype=pl.Int16).alias("boundary_year"))
    earlier = pl.DataFrame(
        {"ward_id": WC[:2], "building_count": [10.0, 0.0], "building_volume_m3": [50.0, 0.0]}
    ).with_columns(pl.lit(2020, dtype=pl.Int16).alias("boundary_year"))
    a, b = write_meta(tmp_path / "a.json", 2022), write_meta(tmp_path / "b.json", 2016)
    out = growth(later, earlier, a, b)
    assert out.columns[:2] == ["ward_id", "boundary_year"]
    assert out["count_change"].to_list() == [2.0, 5.0]
    assert out["count_ratio"].to_list() == [1.2, None]
    with pytest.raises(GrowthError, match="settings differ"):
        growth(later, earlier, a, write_meta(tmp_path / "c.json", 2016, scale=16.0))
    with pytest.raises(GrowthError, match="method version"):
        growth(later, earlier, write_meta(tmp_path / "d.json", 2022, version=None), b)
    with pytest.raises(GrowthError, match="method version '1'"):
        growth(later, earlier, write_meta(tmp_path / "e.json", 2022, version="1"), b)
    with pytest.raises(GrowthError, match="not the 2022 extract"):
        growth(later, earlier, b, a)  # metas swapped
    on_2016_wards = earlier.with_columns(pl.lit(2016).alias("boundary_year"))
    with pytest.raises(GrowthError, match="2020 wards"):
        growth(later, on_2016_wards, a, b)
    with pytest.raises(GrowthError, match="2020 wards"):
        growth(later, earlier.drop("boundary_year"), a, b)  # vintage unknown


def test_growth_accepts_a_version_3_extract_against_the_stored_version_2(tmp_path: Path) -> None:
    """Version 3 only added bands, so the 2016 Western Cape file (version 2) stays usable."""
    later = pl.DataFrame(
        {"ward_id": WC[:2], "building_count": [12.0, 5.0], "building_volume_m3": [60.0, 5.0]}
    ).with_columns(pl.lit(2020, dtype=pl.Int16).alias("boundary_year"))
    earlier = later.with_columns(pl.col("building_count") - 1)
    v3 = write_meta(tmp_path / "v3.json", 2022, version="3")
    v2 = write_meta(tmp_path / "v2.json", 2016, version="2")
    assert growth(later, earlier, v3, v2)["count_change"].to_list() == [1.0, 1.0]
    # The threshold changes neither count nor volume, so it does not block growth.
    other_cut = write_meta(tmp_path / "t.json", 2016, version="2", threshold=0.6)
    assert growth(later, earlier, v3, other_cut).height == 2


def test_the_current_buildings_method_has_a_known_count_and_volume_definition() -> None:
    from wardpop.ee.buildings import METHOD_VERSION
    from wardpop.ee.growth import COUNT_VOLUME_DEFINITION

    assert METHOD_VERSION in COUNT_VOLUME_DEFINITION


def test_groups_and_batches_are_hashable(wards: pl.DataFrame) -> None:
    for group in GROUPS.values():
        hash(group)
        for batch in plan_group(group, wards, "WC", chunk_province(wards, "WC")):
            hash(batch)


def test_registry_defines_every_feature() -> None:
    features = all_features()
    for group in GROUPS.values():
        assert {f.name for f in group.features} <= set(features)
        for f in group.features:
            assert f.unit and f.definition


def test_real_csvs_hold_only_registered_columns() -> None:
    """Local check on whatever group CSVs exist; the strict schemas guard new ones anywhere."""
    csvs = [p for p in config.EE_DIR.glob("*_*.csv") if not p.name.startswith("buildings_")]
    csvs = [p for p in csvs if p.name != "eecu-log.csv"]
    if not csvs:
        pytest.skip("no feature group CSVs on this machine")
    features = all_features()
    for csv in csvs:
        columns = pl.read_csv(csv, n_rows=1).columns
        assert columns[:2] == ["ward_id", "boundary_year"], csv.name
        unknown = set(columns[2:]) - set(features)
        assert not unknown, f"{csv.name} has unregistered columns {unknown}"


LIVE = pytest.mark.skipif(
    os.environ.get("WARDPOP_LIVE_EE") != "1", reason="set WARDPOP_LIVE_EE=1 to call Earth Engine"
)
CPT_BOX = (18.465, -33.942, 18.475, -33.932)  # central Cape Town, about 1 km2
SEA_BOX = (17.90, -34.30, 17.91, -34.29)  # Atlantic west of Cape Point: no buildings


def live_wards(box: tuple[float, float, float, float]) -> Any:
    import ee
    import shapely

    from wardpop.ee.client import initialise

    initialise(config.ee_project() or "")
    geometry = ee.Geometry(shapely.geometry.mapping(shapely.box(*box)), "EPSG:4326", False)
    return ee.FeatureCollection([ee.Feature(geometry, {"ward_id": WC[0]})])


def as_exported(rows: Any, group_key: str) -> dict[str, Any]:
    """The first row as the export sees it (same toDictionary call as the client)."""
    props: dict[str, Any] = (
        rows.map(lambda f: f.set(f.toDictionary(["ward_id", *GROUPS[group_key].raw_columns])))
        .first()
        .getInfo()["properties"]
    )
    return props


@LIVE
@pytest.mark.parametrize("key", ["lights_2022", "landcover_2021", "ghsl_2020", "terrain_srtm"])
def test_live_group_values_hold_together(key: str) -> None:
    """Raw sums on a real box: right columns, valid area equal to the box, features pass."""
    import ee
    import shapely

    from wardpop.ee.feature_groups import MODULES
    from wardpop.ee.groups import feature_schema, with_boundary_year
    from wardpop.ingest.geometry import geodesic_area_km2

    group = GROUPS[key]
    wards = live_wards(CPT_BOX)  # initialises Earth Engine
    rows = (
        MODULES[key]
        .image(group.year)
        .reduceRegions(
            collection=wards,
            reducer=ee.Reducer.sum(),
            scale=group.scale_m,
            crs="EPSG:32734",
        )
    )
    props = as_exported(rows, key)
    assert set(group.raw_columns) <= set(props)
    box_m2 = float(geodesic_area_km2(np.array([shapely.box(*CPT_BOX)]))[0]) * 1e6
    assert props["valid_area_m2"] == pytest.approx(box_m2, rel=0.02)
    if key == "landcover_2021":
        classes = sum(props[f"{n}_m2"] for n in landcover.CLASSES)
        assert classes == pytest.approx(props["valid_area_m2"], rel=1e-6)
    if key == "ghsl_2020":
        assert 0 < props["built_surface"] <= props["valid_area_m2"]
        assert props["built_surface_nres"] <= props["built_surface"]
    raw = pl.DataFrame([{c: props[c] for c in ("ward_id", *group.raw_columns)}])
    feature_schema(key, group.features).validate(with_boundary_year(group.finalise(raw)))


@LIVE
def test_live_v3_sizes_on_land_and_at_sea() -> None:
    """Bins add up on a built box; an empty box gives 0 and an empty median, not a failure."""
    land = as_exported(polygons.rows(live_wards(CPT_BOX)), "v3_sizes")
    assert land["count_total"] > 0
    assert sum(land[f"count_{b}"] for b in polygons.BINS) == land["count_total"]
    sea = as_exported(polygons.rows(live_wards(SEA_BOX)), "v3_sizes")
    assert sea["count_total"] == 0
    assert sea.get("area_median") is None


@LIVE
def test_live_dense_distance() -> None:
    """Zero inside central Cape Town; empty beyond the search radius, which stops a run."""
    import ee

    def distance(lon: float, lat: float) -> Any:
        point = ee.FeatureCollection(
            [ee.Feature(ee.Geometry.Point([lon, lat]), {"ward_id": WC[0]})]
        )
        return as_exported(context.rows(point, "EPSG:32734"), "context_dense_2022").get(
            "distance_m"
        )

    assert distance(18.47, -33.937) == 0
    assert distance(10.0, -40.0) is None  # about 800 km out in the Atlantic


@LIVE
@pytest.mark.parametrize("key", sorted(GROUPS))
def test_live_client_path_reproduces_the_csv(key: str) -> None:
    """The client's own export rows for one real ward match the value already written."""
    import dataclasses

    from wardpop.ee.client import initialise
    from wardpop.ee.groups import feature_schema, with_boundary_year
    from wardpop.wards import read_wards, ward_table_path

    csv = config.EE_DIR / f"{key}_WC.csv"
    if not ward_table_path(2020).is_file() or not csv.is_file():
        pytest.skip("needs the 2020 ward table and the Western Cape CSV")
    client = initialise(config.ee_project() or "")
    wards = read_wards(2020)
    batch = plan_group(GROUPS[key], wards, "WC", chunk_province(wards, "WC"))[0]  # Cape Town
    areas = dict(wards.select("ward_id", "area_km2").iter_rows())
    i = min(range(len(batch.ward_ids)), key=lambda j: areas[batch.ward_ids[j]])
    one = dataclasses.replace(
        batch, ward_ids=batch.ward_ids[i : i + 1], points=batch.points[i : i + 1]
    )
    row = client.group_table(one).first().getInfo()
    assert row["geometry"]["type"] == "Point"
    raw = pl.DataFrame(
        [{c: row["properties"].get(c) for c in ("ward_id", *GROUPS[key].raw_columns)}],
        schema={"ward_id": pl.String, **{c: pl.Float64 for c in GROUPS[key].raw_columns}},
    )
    got = feature_schema(key, GROUPS[key].features).validate(
        with_boundary_year(GROUPS[key].finalise(raw))
    )
    want = pl.read_csv(csv, schema_overrides={"ward_id": pl.String}).filter(
        pl.col("ward_id") == one.ward_ids[0]
    )
    for f in GROUPS[key].features:
        a, b = got[f.name].item(), want[f.name].item()
        assert (a is None and b is None) or a == pytest.approx(b, rel=1e-6, abs=1e-9), f.name


def test_scale_check_applies_both_f9_marks() -> None:
    from wardpop.ee.growth import scale_check

    ids = [f"1010100{i}" for i in range(5)]
    stored = pl.DataFrame(
        {"ward_id": ids, "building_count": [100.0] * 5, "building_volume_m3": [1000.0] * 5}
    )
    close = stored.with_columns(pl.col("building_count") * 1.0005)  # 0.05% everywhere
    assert scale_check(stored, close)["passes"] is True
    # Median fine, one ward 2% off: fails the per-ward mark.
    one_off = stored.with_columns(
        pl.when(pl.col("ward_id") == ids[0])
        .then(1020.0)
        .otherwise(1000.0)
        .alias("building_volume_m3")
    )
    out = scale_check(stored, one_off)
    assert out["passes"] is False
    assert out["building_volume_m3"]["max_ward"] == ids[0]  # type: ignore[index]
    # Every ward 0.2% off: within 1% but fails the median mark.
    drift = stored.with_columns(pl.col("building_count") * 1.002)
    assert scale_check(stored, drift)["passes"] is False
    # A ward empty at 8 m must stay empty.
    empty = stored.with_columns(pl.lit(0.0).alias("building_count"))
    assert scale_check(empty, empty)["passes"] is True
    assert (
        scale_check(empty, empty.with_columns(pl.lit(1.0).alias("building_count")))["passes"]
        is False
    )
