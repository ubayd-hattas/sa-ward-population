import json
from pathlib import Path

import polars as pl
import pytest
from conftest import EMPTY_WARD, FakeEe

from wardpop import schemas
from wardpop.ee.buildings import (
    BuildingParams,
    ExtractError,
    assemble,
    eecu_projection,
    extract_province,
    plan_batches,
    utm_crs,
)
from wardpop.ee.upload import chunk_province, upload_province

PARAMS = BuildingParams()


def quiet(_: str) -> None:
    pass


def nosleep(_: float) -> None:
    pass


@pytest.mark.parametrize(
    ("lon", "lat", "crs"),
    [(18.4, -33.9, "EPSG:32734"), (17.9, -32.0, "EPSG:32733"), (24.5, -33.0, "EPSG:32735")],
)
def test_utm_zone(lon: float, lat: float, crs: str) -> None:
    assert utm_crs(lon, lat) == crs


def test_one_batch_per_district_with_explicit_crs(wards: pl.DataFrame) -> None:
    batches = plan_batches(wards, "WC", chunk_province(wards, "WC"), PARAMS)
    assert [(b.district, b.ward_ids, b.crs) for b in batches] == [
        ("CPT", ("19100001", "19100002"), "EPSG:32734"),
        ("DC1", ("10101001", "10101002"), "EPSG:32734"),
    ]
    assert all(b.output.startswith("wardpop/buildings/2022_WC_") for b in batches)


def test_output_name_changes_with_parameters(wards: pl.DataFrame) -> None:
    chunks = chunk_province(wards, "WC")
    a = plan_batches(wards, "WC", chunks, PARAMS)[0]
    b = plan_batches(wards, "WC", chunks, BuildingParams(presence_threshold=0.6))[0]
    c = plan_batches(wards, "WC", chunks, BuildingParams(scale_m=10.0))[0]
    assert len({a.output, b.output, c.output}) == 3


def run(fake: FakeEe, wards: pl.DataFrame, tmp_path: Path, **kw: object) -> Path | None:
    chunks = upload_province(fake, wards, "WC", tmp_path / "log.csv", echo=quiet, sleep=nosleep)
    return extract_province(
        fake,
        wards,
        "WC",
        chunks,
        PARAMS,
        tmp_path / "ee",
        tmp_path / "log.csv",
        echo=quiet,
        sleep=nosleep,
        **kw,  # type: ignore[arg-type]
    )


def test_extract_writes_one_checked_row_per_province_ward(
    fake: FakeEe, wards: pl.DataFrame, tmp_path: Path
) -> None:
    path = run(fake, wards, tmp_path)
    assert path == tmp_path / "ee" / "buildings_2022_WC.csv"
    table = pl.read_csv(path, schema_overrides={"ward_id": pl.String})
    table = table.with_columns(pl.col("boundary_year", "imagery_year").cast(pl.Int16))
    schemas.BUILDINGS.validate(table)
    assert table["ward_id"].to_list() == ["10101001", "10101002", "19100001", "19100002"]
    empty = table.filter(pl.col("ward_id") == EMPTY_WARD)
    assert empty["built_area_m2"].item() == 0.0
    assert empty["height_mean_m"].is_null().item()  # no buildings: no height, not zero
    full = table.filter(pl.col("ward_id") == "19100001")
    # Built volume over built area (decision F5). Unmasked volume would give 6.0.
    assert full["height_mean_m"].item() == pytest.approx(5.0)
    meta = json.loads((tmp_path / "ee" / "buildings_2022_WC.meta.json").read_text("utf-8"))
    assert meta["params"] == {"year": 2022, "presence_threshold": 0.5, "scale_m": 8.0}
    assert meta["method_version"] == "3"
    assert meta["columns"] == table.columns
    assert [b["crs"] for b in meta["batches"]] == ["EPSG:32734", "EPSG:32734"]


def test_every_export_states_crs_and_scale(
    fake: FakeEe, wards: pl.DataFrame, tmp_path: Path
) -> None:
    run(fake, wards, tmp_path)
    assert fake.batches
    for batch in fake.batches:
        assert batch.crs.startswith("EPSG:327")
        assert batch.params.scale_m == 8.0


def test_rerun_skips_finished_exports(fake: FakeEe, wards: pl.DataFrame, tmp_path: Path) -> None:
    run(fake, wards, tmp_path)
    started = len(fake.started)
    assert run(fake, wards, tmp_path) is not None
    assert len(fake.started) == started


def test_district_pilot_writes_no_province_csv(
    fake: FakeEe, wards: pl.DataFrame, tmp_path: Path
) -> None:
    assert run(fake, wards, tmp_path, districts=["CPT"]) is None
    assert [b.district for b in fake.batches] == ["CPT"]
    assert not (tmp_path / "ee" / "buildings_2022_WC.csv").exists()


def test_unknown_district_is_refused(fake: FakeEe, wards: pl.DataFrame, tmp_path: Path) -> None:
    with pytest.raises(ExtractError, match="no districts"):
        run(fake, wards, tmp_path, districts=["DC9"])


def good_rows(wards: pl.DataFrame) -> list[dict[str, object]]:
    areas = dict(wards.select("ward_id", "area_km2").iter_rows())
    return [
        {
            "ward_id": w,
            "building_count": 10.0,
            "built_area_m2": 100.0,
            "building_volume_m3": 500.0,
            "building_volume_built_m3": 400.0,
            "presence_area_m2": 120.0,
            "valid_area_m2": areas[w] * 1e6,
            "height_p90_m": 7.0,
        }
        for w in ["10101001", "10101002", "19100001", "19100002"]
    ]


def test_assemble_accepts_good_rows(wards: pl.DataFrame) -> None:
    assert assemble(good_rows(wards), wards, "WC", PARAMS).height == 4


def test_missing_ward_fails(wards: pl.DataFrame) -> None:
    with pytest.raises(ExtractError, match="ward codes differ"):
        assemble(good_rows(wards)[1:], wards, "WC", PARAMS)


def test_null_sum_fails_instead_of_becoming_zero(wards: pl.DataFrame) -> None:
    rows = good_rows(wards)
    rows[0]["building_count"] = None
    with pytest.raises(ExtractError, match="no data must not become zero"):
        assemble(rows, wards, "WC", PARAMS)


def test_ward_without_layer_coverage_fails(wards: pl.DataFrame) -> None:
    rows = good_rows(wards)
    rows[2]["valid_area_m2"] = float(str(rows[2]["valid_area_m2"])) * 0.5
    with pytest.raises(ExtractError, match="covers less or more"):
        assemble(rows, wards, "WC", PARAMS)


def test_negative_value_fails_the_schema(wards: pl.DataFrame) -> None:
    rows = good_rows(wards)
    rows[0]["presence_area_m2"] = -1.0
    with pytest.raises(ExtractError, match="failed its schema"):
        assemble(rows, wards, "WC", PARAMS)


def test_built_volume_above_unmasked_volume_fails(wards: pl.DataFrame) -> None:
    rows = good_rows(wards)
    rows[1]["building_volume_built_m3"] = 501.0  # a subset of the pixels cannot sum to more
    with pytest.raises(ExtractError, match="bands are mixed up"):
        assemble(rows, wards, "WC", PARAMS)


def test_missing_new_band_fails_instead_of_becoming_zero(wards: pl.DataFrame) -> None:
    rows = good_rows(wards)
    rows[0].pop("presence_area_m2")
    with pytest.raises(ExtractError, match="no data must not become zero"):
        assemble(rows, wards, "WC", PARAMS)


def test_every_buildings_column_is_registered_with_unit_and_definition() -> None:
    from wardpop.ee.feature_groups import BUILDINGS_FEATURES

    ids = {"ward_id", "boundary_year", "imagery_year"}
    columns = [c for c in schemas.BUILDINGS.columns if c not in ids]
    assert [f.name for f in BUILDINGS_FEATURES] == columns
    assert all(f.unit and f.definition for f in BUILDINGS_FEATURES)
    nullable = {f.name for f in BUILDINGS_FEATURES if f.nullable}
    assert nullable == {c for c in columns if schemas.BUILDINGS.columns[c].nullable}


def test_eecu_projection_scales_by_area(fake: FakeEe, wards: pl.DataFrame, tmp_path: Path) -> None:
    lines: list[str] = []
    chunks = upload_province(fake, wards, "WC", tmp_path / "log.csv", echo=quiet, sleep=nosleep)
    extract_province(
        fake,
        wards,
        "WC",
        chunks,
        PARAMS,
        tmp_path / "ee",
        tmp_path / "log.csv",
        echo=lines.append,
        sleep=nosleep,
    )
    assert any(line.startswith("EECU: 25 s") for line in lines)  # two batches of 12.5 s
    assert any("Projected for all 5 wards" in line for line in lines)
    assert eecu_projection([], [], wards) == [
        "EECU: nothing ran in this call (all outputs already existed)."
    ]


def test_output_name_changes_with_method_version(
    wards: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    import wardpop.ee.buildings as buildings

    chunks = chunk_province(wards, "WC")
    before = plan_batches(wards, "WC", chunks, PARAMS)[0].output
    monkeypatch.setattr(buildings, "METHOD_VERSION", "test-only")
    assert plan_batches(wards, "WC", chunks, PARAMS)[0].output != before


def test_pilot_rows_are_checked(fake: FakeEe, wards: pl.DataFrame, tmp_path: Path) -> None:
    lines: list[str] = []
    chunks = upload_province(fake, wards, "WC", tmp_path / "log.csv", echo=quiet, sleep=nosleep)
    extract_province(
        fake,
        wards,
        "WC",
        chunks,
        PARAMS,
        tmp_path / "ee",
        tmp_path / "log.csv",
        districts=["CPT"],
        echo=lines.append,
        sleep=nosleep,
    )
    assert any("Pilot rows pass every check (2 wards)" in line for line in lines)
    output = fake.batches[0].output
    fake.assets[output] = fake.assets[output][:1]  # a ward went missing from the export
    with pytest.raises(ExtractError, match="ward codes differ"):
        extract_province(
            fake,
            wards,
            "WC",
            chunks,
            PARAMS,
            tmp_path / "ee",
            tmp_path / "log.csv",
            districts=["CPT"],
            echo=quiet,
            sleep=nosleep,
        )


def test_whole_numbers_first_do_not_truncate_later_floats(wards: pl.DataFrame) -> None:
    rows = good_rows(wards)
    for row in rows[:3]:
        row["built_area_m2"] = 100  # an integer, as Earth Engine may return for whole values
    rows[3]["built_area_m2"] = 9.7
    rows[3].pop("height_p90_m")  # Earth Engine may drop empty properties
    table = assemble(rows, wards, "WC", PARAMS)
    assert table.filter(pl.col("ward_id") == "19100002")["built_area_m2"].item() == 9.7


def test_budget_guard_stops_before_any_export(
    fake: FakeEe, wards: pl.DataFrame, tmp_path: Path
) -> None:
    from datetime import UTC, datetime

    from wardpop.ee.budget import BudgetError

    log = tmp_path / "log.csv"
    chunks = upload_province(fake, wards, "WC", log, echo=quiet, sleep=nosleep)
    started = len(fake.started)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    with log.open("a", encoding="utf-8") as f:
        f.write(f"{now},spent,spent,COMPLETED,{110 * 3600}\n")  # the month's guard is used up
    with pytest.raises(BudgetError):
        extract_province(
            fake, wards, "WC", chunks, PARAMS, tmp_path / "ee", log, echo=quiet, sleep=nosleep
        )
    assert len(fake.started) == started  # no building export was started


def test_a_run_at_another_scale_never_overwrites_the_stored_file(tmp_path: Path) -> None:
    from wardpop.ee.buildings import output_paths

    stored, _ = output_paths("WC", BuildingParams(year=2016), tmp_path)
    check, check_meta = output_paths("WC", BuildingParams(year=2016, scale_m=16.0), tmp_path)
    assert stored.name == "buildings_2016_WC.csv"
    assert (check.name, check_meta.name) == (
        "buildings_2016_WC_s16.csv",
        "buildings_2016_WC_s16.meta.json",
    )
