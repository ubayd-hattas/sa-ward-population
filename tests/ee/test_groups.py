"""Feature groups (T1.4): checks, finalise steps, growth and the registry."""

import json
import os
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from conftest import FakeEe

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
    assert table.columns == ["ward_id", "lights_mean", "lights_sum"]  # no district or province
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


def test_low_coverage_fails(wards: pl.DataFrame) -> None:
    rows = rows_for("terrain_srtm", wards)
    rows[2]["valid_area_m2"] = float(str(rows[2]["valid_area_m2"])) * 0.5
    with pytest.raises(GroupError, match="coverage"):
        assemble_group(GROUPS["terrain_srtm"], rows, wards, "WC")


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
    assert out.columns == ["ward_id", "ward_area_km2", "built_share"]
    assert out["built_share"][1] == 0.0
    with pytest.raises(ValueError, match="missing wards"):
        context.local_context(wards, buildings.head(2), "WC")


def write_meta(path: Path, year: int, version: str | None = "2", scale: float = 8.0) -> Path:
    meta: dict[str, Any] = {
        "source": "GOOGLE/Research/open-buildings-temporal/v1",
        "params": {"year": year, "presence_threshold": 0.5, "scale_m": scale},
        "batches": [],
    }
    if version is not None:
        meta["method_version"] = version
    path.write_text(json.dumps(meta), encoding="utf-8")
    return path


def test_growth_needs_matching_runs(tmp_path: Path) -> None:
    later = pl.DataFrame(
        {"ward_id": ["1", "2"], "building_count": [12.0, 5.0], "building_volume_m3": [60.0, 5.0]}
    )
    earlier = pl.DataFrame(
        {"ward_id": ["1", "2"], "building_count": [10.0, 0.0], "building_volume_m3": [50.0, 0.0]}
    )
    a, b = write_meta(tmp_path / "a.json", 2022), write_meta(tmp_path / "b.json", 2016)
    out = growth(later, earlier, a, b)
    assert out["count_change"].to_list() == [2.0, 5.0]
    assert out["count_ratio"].to_list() == [1.2, None]
    with pytest.raises(GrowthError):
        growth(later, earlier, a, write_meta(tmp_path / "c.json", 2016, scale=16.0))
    with pytest.raises(GrowthError):
        growth(later, earlier, write_meta(tmp_path / "d.json", 2022, version=None), b)


def test_registry_names_every_csv_column(tmp_path: Path) -> None:
    features = all_features()
    for group in GROUPS.values():
        assert {f.name for f in group.features} <= set(features)
        for f in group.features:
            assert f.unit and f.definition
    real = Path("data/interim/ee")
    csvs = [p for p in real.glob("*_WC.csv") if not p.name.startswith("buildings_")]
    for csv in csvs:
        columns = pl.read_csv(csv, n_rows=1).columns
        assert columns[0] == "ward_id"
        unknown = set(columns[1:]) - set(features)
        assert not unknown, f"{csv.name} has unregistered columns {unknown}"


@pytest.mark.skipif(
    os.environ.get("WARDPOP_LIVE_EE") != "1", reason="set WARDPOP_LIVE_EE=1 to call Earth Engine"
)
@pytest.mark.parametrize("key", ["lights_2022", "landcover_2021", "ghsl_2020", "terrain_srtm"])
def test_live_group_reduction_returns_its_raw_columns(key: str) -> None:
    import ee
    import shapely

    from wardpop import config
    from wardpop.ee.client import initialise
    from wardpop.ee.feature_groups import MODULES

    initialise(config.ee_project() or "")
    group = GROUPS[key]
    box = shapely.geometry.mapping(shapely.box(18.465, -33.942, 18.475, -33.932))
    wards = ee.FeatureCollection(
        [ee.Feature(ee.Geometry(box, "EPSG:4326", False), {"ward_id": "x"})]
    )
    props = (
        MODULES[key]
        .image(group.year)
        .reduceRegions(
            collection=wards, reducer=ee.Reducer.sum(), scale=group.scale_m, crs="EPSG:32734"
        )
        .first()
        .getInfo()["properties"]
    )
    assert set(group.raw_columns) <= set(props)
