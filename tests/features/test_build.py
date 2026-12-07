import json
from pathlib import Path

import polars as pl
import pytest
from feature_inputs import (
    AREA_KM2,
    BUILDING_COUNT,
    BUILDINGS_RUN,
    EC_IDS,
    IDS,
    PRESENCE_M2,
    VOLUME_M3,
    fake_tables,
    write_inputs,
    write_ward_table,
)

from wardpop.ee.feature_groups import GROUPS, MODEL_FEATURES, table_features
from wardpop.features.build import (
    FeaturesError,
    build_features,
    check_sources,
    model_feature_table,
    run_features,
    sources,
)


def test_columns_are_ids_then_registered_features_in_order() -> None:
    table = build_features(fake_tables(), IDS)
    assert table.columns == ["ward_id", "boundary_year", *(f.name for f in table_features())]
    assert table.height == len(IDS)
    assert table.schema["ward_id"] == pl.String


def test_derived_features_divide_scale_stable_columns() -> None:
    table = build_features(fake_tables(), IDS).sort("ward_id")
    by_id = {r["ward_id"]: r for r in table.iter_rows(named=True)}
    for i, ward in enumerate(IDS):
        row = by_id[ward]
        assert row["building_count_per_km2"] == pytest.approx(BUILDING_COUNT[i] / AREA_KM2[i])
        assert row["building_volume_m3_per_km2"] == pytest.approx(VOLUME_M3[i] / AREA_KM2[i])
        assert row["presence_area_m2_per_km2"] == pytest.approx(PRESENCE_M2[i] / AREA_KM2[i])


def test_volume_per_building_is_empty_where_there_are_no_buildings() -> None:
    table = build_features(fake_tables(), IDS)
    by_id = {r["ward_id"]: r["volume_per_building_m3"] for r in table.iter_rows(named=True)}
    assert by_id["19100001"] == pytest.approx(40.0)
    assert by_id["10101002"] is None


def test_ward_set_must_match_the_ward_table() -> None:
    with pytest.raises(FeaturesError, match="ward codes differ"):
        build_features(fake_tables(), IDS[:3])
    tables = fake_tables()
    tables["lights_2022"] = tables["lights_2022"].head(3)
    with pytest.raises(FeaturesError, match="lights_2022"):
        build_features(tables, IDS)


def test_every_table_must_be_on_the_2020_wards() -> None:
    tables = fake_tables()
    tables["growth"] = tables["growth"].with_columns(
        pl.lit(2016, dtype=pl.Int16).alias("boundary_year")
    )
    with pytest.raises(FeaturesError, match="2020 wards"):
        build_features(tables, IDS)


def test_an_unregistered_column_cannot_enter_the_table() -> None:
    tables = fake_tables()
    tables["buildings"] = tables["buildings"].with_columns(pl.lit(1.0).alias("population"))
    with pytest.raises(FeaturesError, match="extra"):
        build_features(tables, IDS)


def test_a_column_in_two_tables_is_refused() -> None:
    tables = fake_tables()
    tables["lights_2022"] = tables["lights_2022"].with_columns(pl.lit(1.0).alias("building_count"))
    with pytest.raises(FeaturesError, match="also in an earlier table"):
        build_features(tables, IDS)


def test_non_finite_values_fail_the_schema() -> None:
    tables = fake_tables()
    tables["lights_2022"] = tables["lights_2022"].with_columns(
        pl.Series("lights_mean", [1.0, float("inf"), 1.0, 1.0])
    )
    with pytest.raises(FeaturesError, match="schema"):
        build_features(tables, IDS)


def test_model_table_is_exactly_the_allow_list() -> None:
    table = build_features(fake_tables(), IDS)
    model = model_feature_table(table)
    assert model.columns == list(MODEL_FEATURES)
    for kept_out in ("ward_id", "boundary_year", "valid_area_m2", "coverage", "lc_other_share"):
        assert kept_out not in model.columns


def test_a_stray_column_never_reaches_the_model_table() -> None:
    table = build_features(fake_tables(), IDS).with_columns(pl.lit(1.0).alias("population"))
    assert "population" not in model_feature_table(table).columns


def test_model_table_fails_if_an_allow_listed_column_is_missing() -> None:
    table = build_features(fake_tables(), IDS).drop("lights_mean")
    with pytest.raises(FeaturesError, match="lights_mean"):
        model_feature_table(table)


def test_check_sources_accepts_consistent_inputs(tmp_path: Path) -> None:
    write_inputs(tmp_path)
    metas = check_sources(sources("WC", tmp_path))
    assert set(metas) == {"buildings", "growth", "context_local", *GROUPS}


def test_a_missing_input_is_reported(tmp_path: Path) -> None:
    write_inputs(tmp_path)
    (tmp_path / "lights_2022_WC.csv").unlink()
    with pytest.raises(FeaturesError, match=r"lights_2022_WC\.csv"):
        check_sources(sources("WC", tmp_path))


def test_buildings_must_be_method_version_3(tmp_path: Path) -> None:
    write_inputs(tmp_path)
    meta_path = tmp_path / "buildings_2022_WC.meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["method_version"] = "2"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(FeaturesError, match="method version"):
        check_sources(sources("WC", tmp_path))


def test_growth_built_from_an_older_buildings_run_is_refused(tmp_path: Path) -> None:
    write_inputs(tmp_path)
    meta_path = tmp_path / "growth_2016_2022_WC.meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["inputs"]["buildings_2022_WC.meta.json"]["created_utc"] = "2026-11-15T00:00:00+00:00"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(FeaturesError, match="different buildings run"):
        check_sources(sources("WC", tmp_path))
    assert BUILDINGS_RUN != "2026-11-15T00:00:00+00:00"


def test_a_group_from_another_version_is_refused(tmp_path: Path) -> None:
    write_inputs(tmp_path)
    meta_path = tmp_path / "landcover_2021_WC.meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["group"]["version"] = "0"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(FeaturesError, match="landcover_2021"):
        check_sources(sources("WC", tmp_path))


def test_run_features_writes_the_table_and_a_meta_file(tmp_path: Path) -> None:
    ee_dir, interim, out = tmp_path / "ee", tmp_path / "interim", tmp_path / "processed"
    write_inputs(ee_dir)
    write_ward_table(interim)
    table, path = run_features("WC", ee_dir=ee_dir, interim_dir=interim, out_dir=out)
    assert path == out / "features.parquet"
    stored = pl.read_parquet(path)
    assert stored.equals(table)
    assert stored.height == len(IDS)
    meta = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["rows"] == len(IDS)
    assert meta["model_features"] == list(MODEL_FEATURES)
    assert meta["buildings_imagery_year"] == 2022


def test_run_features_needs_the_ward_table(tmp_path: Path) -> None:
    write_inputs(tmp_path / "ee")
    with pytest.raises(FeaturesError, match="wardpop ingest"):
        run_features("WC", ee_dir=tmp_path / "ee", interim_dir=tmp_path / "none", out_dir=tmp_path)


def test_national_run_stacks_every_province_and_records_them(tmp_path: Path) -> None:
    ee_dir, interim, out = tmp_path / "ee", tmp_path / "interim", tmp_path / "processed"
    write_inputs(ee_dir, "WC")
    write_inputs(ee_dir, "EC", EC_IDS)
    write_ward_table(interim)
    table, path = run_features("ZA", ee_dir=ee_dir, interim_dir=interim, out_dir=out)
    assert table["ward_id"].to_list() == sorted([*IDS, *EC_IDS])
    meta = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["province"] == "ZA"
    assert meta["provinces"] == ["EC", "WC"]
    assert meta["rows"] == len(IDS) + len(EC_IDS)
    assert "buildings_2022_EC.csv" in meta["inputs"] and "buildings_2022_WC.csv" in meta["inputs"]


def test_national_rows_equal_each_province_run_alone(tmp_path: Path) -> None:
    ee_dir, interim = tmp_path / "ee", tmp_path / "interim"
    write_inputs(ee_dir, "WC")
    write_inputs(ee_dir, "EC", EC_IDS)
    write_ward_table(interim)
    national, _ = run_features("ZA", ee_dir=ee_dir, interim_dir=interim, out_dir=tmp_path / "za")
    wc, _ = run_features("WC", ee_dir=ee_dir, interim_dir=interim, out_dir=tmp_path / "wc")
    assert national.filter(pl.col("ward_id").is_in(IDS)).equals(wc)


def test_national_run_stops_when_a_province_has_no_inputs(tmp_path: Path) -> None:
    ee_dir, interim = tmp_path / "ee", tmp_path / "interim"
    write_inputs(ee_dir, "WC")
    write_ward_table(interim)
    with pytest.raises(FeaturesError, match="buildings_2022_EC"):
        run_features("ZA", ee_dir=ee_dir, interim_dir=interim, out_dir=tmp_path / "out")
    assert not (tmp_path / "out" / "features.parquet").exists()


def test_a_province_run_refuses_to_replace_the_national_table(tmp_path: Path) -> None:
    ee_dir, interim, out = tmp_path / "ee", tmp_path / "interim", tmp_path / "processed"
    write_inputs(ee_dir, "WC")
    write_inputs(ee_dir, "EC", EC_IDS)
    write_ward_table(interim)
    national, path = run_features("ZA", ee_dir=ee_dir, interim_dir=interim, out_dir=out)
    with pytest.raises(FeaturesError, match="national table"):
        run_features("WC", ee_dir=ee_dir, interim_dir=interim, out_dir=out)
    assert pl.read_parquet(path).equals(national)


def test_national_run_applies_the_stale_checks_to_every_province(tmp_path: Path) -> None:
    ee_dir, interim = tmp_path / "ee", tmp_path / "interim"
    write_inputs(ee_dir, "WC")
    write_inputs(ee_dir, "EC", EC_IDS)
    write_ward_table(interim)
    meta_path = ee_dir / "growth_2016_2022_EC.meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["inputs"]["buildings_2022_EC.meta.json"]["created_utc"] = "2026-01-01T00:00:00+00:00"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(FeaturesError, match="growth_2016_2022_EC"):
        run_features("ZA", ee_dir=ee_dir, interim_dir=interim, out_dir=tmp_path / "out")
