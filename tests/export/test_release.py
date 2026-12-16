"""National release export tests (task T4.4), on synthetic wards only. No real file is read."""

import datetime
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pandera
import polars as pl
import pytest
import shapely
from shapely.geometry import Polygon
from typer.testing import CliRunner

from wardpop import config
from wardpop.cli import app
from wardpop.evaluate import errors, typology
from wardpop.export import pilot, release
from wardpop.export.pilot import ExportError

runner = CliRunner()
ROOT = Path(__file__).resolve().parents[2]
SCHEME = "district_5fold"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
TODAY = datetime.date(2026, 12, 9)
# 24 wards: 6 municipalities of 4 wards, 3 districts, 2 provinces, 3 folds (one per district).
N = 24
WARD_IDS = [f"{1 if i < 12 else 2}{i:07d}" for i in range(N)]
MUNIS = [f"M{i // 4}" for i in range(N)]
DISTRICTS = [f"D{i // 8}" for i in range(N)]
FOLDS = [i // 8 for i in range(N)]
PROVINCES = ["WC" if i < 12 else "EC" for i in range(N)]
TYPES = ["suburban", "small_town", "rural_village", "farmland"]
LEVELS = (0.5, 0.8, 0.9)
HASHES = {
    "folds_file_sha256": "a" * 64,
    "folds_content_sha256": "b" * 64,
    "features_sha256": "c" * 64,
}
METRICS = {
    "wards": 24.0,
    "median_abs_pct_error": 0.3,
    "rmse_log_density": 0.6,
    "mean_signed_log_error": -0.1,
    "within_10pct": 0.1,
    "within_25pct": 0.4,
    "within_50pct": 0.7,
    "municipalities": 6.0,
    "median_abs_municipal_error": 0.15,
}


def _predicted(i: int) -> float:
    return 1000.0 + 37.31 * i + 0.25


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_json(path: Path, document: object) -> None:
    path.write_text(json.dumps(document), encoding="utf-8")


def _meta(path: Path) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(path.with_suffix(".meta.json").read_text("utf-8"))
    return document


def _set_meta(path: Path, **changes: Any) -> None:
    document = _meta(path)
    document.update(changes)
    _write_json(path.with_suffix(".meta.json"), document)


def _coverage_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for level in LEVELS:
        base = {
            "scheme": SCHEME,
            "level": level,
            "covered": 20,
            "below": 2,
            "above": 2,
            "coverage": 20 / 24,
            "coverage_before_widening": 19 / 24,
            "median_width_pct": 1.2 * level,
            "calibration_wards": None,
            "adjustment_log": None,
        }
        rows.append({**base, "grouping": "all", "group": "All wards", "wards": 24})
        # A breakdown row that must never reach the manifest.
        rows.append(
            {
                **base,
                "grouping": "province",
                "group": "Eastern Cape",
                "wards": 24,
            }
        )
    return rows


def _municipal_summary() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = [
        {
            "fold": f,
            "municipalities": 2,
            "calibration_municipalities": 4,
            "width_log": 0.4,
            "inside": 2,
            "below": 0,
            "above": 0,
            "coverage": 1.0,
            "median_width_pct": 0.8,
        }
        for f in range(3)
    ]
    rows.append(
        {
            "fold": None,
            "municipalities": 6,
            "calibration_municipalities": None,
            "width_log": None,
            "inside": 5,
            "below": 1,
            "above": 0,
            "coverage": 5 / 6,
            "median_width_pct": 0.8,
        }
    )
    return rows


@pytest.fixture
def inputs(tmp_path: Path) -> tuple[Path, Path]:
    """(processed_dir, interim_dir) holding a tiny synthetic national run."""
    processed, interim = tmp_path / "processed", tmp_path / "interim"
    predictions = processed / "predictions"
    predictions.mkdir(parents=True)
    interim.mkdir()
    year = pl.Series([2020] * N, dtype=pl.Int16)

    population_path = interim / "ward_population_2022.parquet"
    population = [_predicted(i) * (1.15 if i % 5 else 0.9) + 0.5 for i in range(N)]
    population[3] = 1234.5  # a half: rounds up to 1235
    pl.DataFrame(
        {"ward_id": WARD_IDS, "boundary_year": year, "population": population}
    ).write_parquet(population_path)
    hashes = {**HASHES, "population_sha256": _sha(population_path)}

    estimates_path = predictions / "gbm_national_district_5fold.parquet"
    pl.DataFrame(
        {
            "ward_id": WARD_IDS,
            "boundary_year": year,
            "scheme": [SCHEME] * N,
            "fold": pl.Series(FOLDS, dtype=pl.Int8),
            "model": ["LightGBM"] * N,
            "predicted": [_predicted(i) for i in range(N)],
        }
    ).write_parquet(estimates_path)
    _write_json(
        estimates_path.with_suffix(".meta.json"),
        {
            "scheme": SCHEME,
            "task": "T3.2",
            **hashes,
            "fixed_search": True,
            "search_sha256": config.NATIONAL_SEARCH_SHA256,
            "tuning_code_sha256": errors.tuning_code_sha256(),
            "mlflow_run_id": "model-run-1",
            "results": [
                {"baseline": "LightGBM", **METRICS},
                {"baseline": "B1", **METRICS},
            ],
        },
    )
    estimates_sha = _sha(estimates_path)

    rows = []
    for level in LEVELS:
        width = {0.5: 0.2, 0.8: 0.4, 0.9: 0.6}[level]
        for i in range(N):
            p = _predicted(i)
            rows.append(
                {
                    "ward_id": WARD_IDS[i],
                    "boundary_year": 2020,
                    "scheme": SCHEME,
                    "fold": FOLDS[i],
                    "model": "LightGBM",
                    "level": level,
                    "predicted": p,
                    "band_low_log_density": -width,
                    "band_high_log_density": width,
                    "adjustment_log": 0.05,
                    "interval_low": p * math.exp(-width) + 0.3,
                    "interval_high": p * math.exp(width) - 0.3,
                    "collapsed": False,
                    "widened": False,
                }
            )
    intervals_path = predictions / "intervals_national_district_5fold.parquet"
    pl.DataFrame(rows).with_columns(
        pl.col("boundary_year").cast(pl.Int16), pl.col("fold").cast(pl.Int8)
    ).sort("level", "ward_id").write_parquet(intervals_path)
    _write_json(
        intervals_path.with_suffix(".meta.json"),
        {
            "scheme": SCHEME,
            "task": "T4.1",
            **hashes,
            "fixed_fitter": True,
            "method_sha256": config.NATIONAL_INTERVAL_SHA256,
            "national_predictions_sha256": estimates_sha,
            "mlflow_run_id": "interval-run-1",
            "publication_stops": [],
            "coverage": _coverage_rows(),
        },
    )

    municipal_path = interim / "municipal_population_2022.parquet"
    totals = {
        m: sum(p for p, mm in zip(population, MUNIS, strict=True) if mm == m)
        for m in sorted(set(MUNIS))
    }
    pl.DataFrame(
        {
            "muni_code": list(totals),
            "muni_name": [f"Municipality {m}" for m in totals],
            "population": list(totals.values()),
        }
    ).write_parquet(municipal_path)
    municipal_rows = []
    for m, total in totals.items():
        members = [i for i in range(N) if MUNIS[i] == m]
        est = sum(_predicted(i) for i in members)
        municipal_rows.append(
            {
                "muni_code": m,
                "district_code": DISTRICTS[members[0]],
                "boundary_year": 2020,
                "scheme": SCHEME,
                "fold": FOLDS[members[0]],
                "wards": len(members),
                "level": 0.9,
                "predicted": est,
                "width_log": 0.4,
                "interval_low": math.floor(est * math.exp(-0.4)),
                "estimate": math.floor(est + 0.5),
                "interval_high": math.ceil(est * math.exp(0.4)),
                "statssa_total": total,
            }
        )
    municipal_out = predictions / "municipal_national_district_5fold.parquet"
    pl.DataFrame(municipal_rows).with_columns(
        pl.col("boundary_year").cast(pl.Int16), pl.col("fold").cast(pl.Int8)
    ).write_parquet(municipal_out)
    _write_json(
        municipal_out.with_suffix(".meta.json"),
        {
            "scheme": SCHEME,
            "task": "T4.3",
            **hashes,
            "fixed_fitter": True,
            "method_sha256": config.NATIONAL_MUNICIPAL_SHA256,
            "national_predictions_sha256": estimates_sha,
            "census_sha256": _sha(municipal_path),
            "publication_stops": [],
            "summary": _municipal_summary(),
        },
    )

    constrained = []
    for i in range(N):
        members = [j for j in range(N) if MUNIS[j] == MUNIS[i]]
        scale = totals[MUNIS[i]] / sum(_predicted(j) for j in members)
        constrained.append(
            {
                "ward_id": WARD_IDS[i],
                "boundary_year": 2020,
                "scheme": SCHEME,
                "fold": FOLDS[i],
                "muni_code": MUNIS[i],
                "predicted": _predicted(i),
                "census_total": totals[MUNIS[i]],
                "scale": scale,
                "estimate_constrained_unrounded": _predicted(i) * scale,
                "estimate_constrained": math.floor(_predicted(i) * scale + 0.5),
            }
        )
    pl.DataFrame(constrained).with_columns(
        pl.col("boundary_year").cast(pl.Int16), pl.col("fold").cast(pl.Int8)
    ).write_parquet(predictions / "constrained_national_district_5fold.parquet")

    types_path = processed / "settlement_types.parquet"
    pl.DataFrame(
        {
            "ward_id": WARD_IDS,
            "boundary_year": year,
            "settlement_type": [TYPES[i % 4] for i in range(N)],
        }
    ).write_parquet(types_path)
    _write_json(
        types_path.with_suffix(".meta.json"),
        {
            "rules_sha256": typology.RULES_SHA256,
            "typology_code_sha256": typology.code_sha256(),
            "features_sha256": HASHES["features_sha256"],
        },
    )

    # The ward table has a geometry column to prove the export never reads it.
    pl.DataFrame(
        {
            "ward_id": WARD_IDS,
            "boundary_year": year,
            "ward_no": pl.Series([i % 4 + 1 for i in range(N)], dtype=pl.Int16),
            "muni_code": MUNIS,
            "district_code": DISTRICTS,
            "province_code": ["1" if i < 12 else "2" for i in range(N)],
            "province": PROVINCES,
            "geometry": [b"SECRET-POLYGON-BYTES"] * N,
        }
    ).write_parquet(interim / "wards_2020.parquet")
    return processed, interim


def _write(tmp_path: Path, inputs: tuple[Path, Path], **kwargs: Any) -> tuple[Path, Path]:
    return release.write_release(
        out_dir=tmp_path / "data" / "release" / "v0.9.0",
        private_out=tmp_path / "data" / "release-private" / "v0.9.0",
        processed_dir=inputs[0],
        interim_dir=inputs[1],
        today=TODAY,
        commit=COMMIT,
        license_path=ROOT / "LICENSE-DATA.md",
        **kwargs,
    )


def _files(folder: Path) -> list[str]:
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def _table(out: Path) -> pl.DataFrame:
    return pl.read_parquet(out / release.PARQUET_FILE)


def _load(out: Path, name: str) -> Any:
    return json.loads((out / name).read_text(encoding="utf-8"))


# What is written where ----------------------------------------------------------------------


def test_the_public_folder_holds_exactly_the_contract_files(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, hidden = _write(tmp_path, inputs)
    ward_files = [f"api-static/v1/wards/{w}.json" for w in WARD_IDS]
    assert _files(out) == sorted([*release.PUBLIC_FILES, *ward_files])
    assert _files(hidden) == ["manifest.json", "ward_estimates_constrained_2022.csv"]
    assert (out / "LICENSE-DATA.md").read_bytes() == (ROOT / "LICENSE-DATA.md").read_bytes()


def test_the_written_files_validate_against_schema_json(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, _ = _write(tmp_path, inputs)
    assert release.check_release(out) == []


def test_the_public_folder_holds_no_geometry_or_constrained_figure(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, _ = _write(tmp_path, inputs)
    for name in _files(out):
        assert not name.endswith((".geojson", ".pmtiles", ".fgb", ".shp", ".gpkg")), name
        assert "constrained" not in name, name
    tables = _load(out, "schema.json")["tables"]
    for table, names in (
        ("ward_estimates", (release.CSV_FILE, release.PARQUET_FILE)),
        ("municipality_estimates", (release.MUNICIPAL_CSV_FILE, release.MUNICIPAL_PARQUET_FILE)),
    ):
        for name in names:
            frame = release.read_table(out / name, tables[table]["columns"])
            assert not [c for c in frame.columns if "constrained" in c], name
    for name in _files(out):
        if name.endswith(".parquet"):
            continue
        text = (out / name).read_text(encoding="utf-8")
        assert "SECRET-POLYGON" not in text
        assert '"coordinates"' not in text and "FeatureCollection" not in text
    # The public files name the withheld items in words only, never with a value.
    ward = _load(out, f"api-static/v1/wards/{WARD_IDS[0]}.json")["ward"]
    assert "estimate_constrained" not in ward
    columns = [c["name"] for c in _load(out, "schema.json")["tables"]["ward_estimates"]["columns"]]
    assert "estimate_constrained" not in columns


def test_columns_are_the_contract_less_m8_and_constrained(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, _ = _write(tmp_path, inputs)
    assert _table(out).columns == [
        "ward_id",
        "boundary_year",
        "ward_number",
        "municipality_code",
        "municipality_name",
        "district_code",
        "province_code",
        "estimate_year",
        "estimate",
        "interval_low",
        "interval_high",
        "reference_population",
        "difference_pct",
        "settlement_type",
        "model_version",
        "kind",
    ]
    dropped = {"estimate_informed", "informed_low", "informed_high", "population_2011"}
    assert not dropped & set(_table(out).columns)
    assert "negative_growth_flag" not in _table(out).columns


def test_ward_rows(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out, _ = _write(tmp_path, inputs)
    table = _table(out)
    assert table["ward_id"].to_list() == sorted(WARD_IDS)
    assert table["ward_id"].dtype == pl.String
    assert set(table["kind"].to_list()) == {"model_estimate"}
    assert set(table["boundary_year"].to_list()) == {2020}
    assert set(table["estimate_year"].to_list()) == {2022}
    assert set(table["model_version"].to_list()) == {"0.9.0"}
    assert table["province_code"].to_list() == PROVINCES
    assert table["ward_number"].to_list() == [str(i % 4 + 1) for i in range(N)]
    row = table.row(3, named=True)
    assert row["reference_population"] == 1235  # 1234.5 rounds half up
    assert row["difference_pct"] == round((row["estimate"] - 1235) / 1235, 4)


# The public municipal file (decision W13) ------------------------------------------------------

MUNICIPAL_PATH = "predictions/municipal_national_district_5fold.parquet"


def _munis(out: Path) -> pl.DataFrame:
    return pl.read_parquet(out / release.MUNICIPAL_PARQUET_FILE)


def test_the_municipal_file(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out, _ = _write(tmp_path, inputs)
    assert release.check_release(out) == []
    munis = _munis(out)
    assert munis.columns == [
        "municipality_code",
        "boundary_year",
        "municipality_name",
        "estimate_year",
        "estimate",
        "interval_low",
        "interval_high",
        "reference_population",
        "model_version",
        "kind",
    ]
    # W3: sorted by code, and no difference or rank field in either table.
    assert munis["municipality_code"].to_list() == [f"M{i}" for i in range(6)]
    assert _table(out)["ward_id"].to_list() == sorted(WARD_IDS)
    for frame in (munis, _table(out)):
        assert not [c for c in frame.columns if "rank" in c or "order" in c]
    assert not [c for c in munis.columns if "difference" in c]
    assert set(munis["kind"].to_list()) == {"model_estimate"}
    assert set(munis["boundary_year"].to_list()) == {2020}
    assert set(munis["estimate_year"].to_list()) == {2022}
    assert set(munis["model_version"].to_list()) == {"0.9.0"}

    stored = pl.read_parquet(inputs[0] / MUNICIPAL_PATH).sort("muni_code")
    population = pl.read_parquet(inputs[1] / "ward_population_2022.parquet")
    for r, s in zip(munis.iter_rows(named=True), stored.iter_rows(named=True), strict=True):
        assert r["municipality_name"] == f"Municipality {s['muni_code']}"
        assert (r["estimate"], r["interval_low"], r["interval_high"]) == (
            s["estimate"],
            s["interval_low"],
            s["interval_high"],
        )
        assert r["interval_low"] <= r["estimate"] <= r["interval_high"]
        members = [i for i in range(N) if MUNIS[i] == s["muni_code"]]
        assert r["reference_population"] == math.floor(
            sum(population["population"][i] for i in members) + 0.5
        )
    # A reader who sums the ward table by municipality gets the published figures, to rounding.
    summed = (
        _table(out)
        .group_by("municipality_code")
        .agg(pl.col("estimate", "reference_population").sum(), pl.len().alias("wards"))
        .sort("municipality_code")
    )
    for r, s in zip(munis.iter_rows(named=True), summed.iter_rows(named=True), strict=True):
        assert abs(r["estimate"] - s["estimate"]) <= s["wards"] / 2 + 0.5
        assert abs(r["reference_population"] - s["reference_population"]) <= s["wards"] / 2 + 0.5

    columns = _load(out, "schema.json")["tables"]["municipality_estimates"]["columns"]
    csv = release.read_table(out / release.MUNICIPAL_CSV_FILE, columns)
    assert csv.equals(munis, null_equal=True)
    described = {c["name"]: c["description"] for c in columns}
    for name in ("interval_low", "interval_high"):
        assert "Covers model error only" in described[name]
    assert "Ward Level Small Area Population Estimates 2022" in described["reference_population"]
    ward = _load(out, f"api-static/v1/wards/{WARD_IDS[0]}.json")["ward"]
    assert set(ward) == set(release.COLUMN_NAMES)


def test_the_municipal_file_refuses_estimate_constrained(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, _ = _write(tmp_path, inputs)
    columns = _load(out, "schema.json")["tables"]["municipality_estimates"]["columns"]
    leaked = _munis(out).with_columns(pl.lit(1).alias("estimate_constrained"))
    with pytest.raises(pandera.errors.SchemaError):
        release.MUNICIPAL_FRAME.validate(leaked)
    assert release.table_errors(leaked, columns, "t") == [
        "t: estimate_constrained is private (decision W14)"
    ]
    leaked.write_parquet(out / release.MUNICIPAL_PARQUET_FILE)
    leaked.write_csv(out / release.MUNICIPAL_CSV_FILE)
    faults = release.check_release(out)
    assert f"{release.MUNICIPAL_PARQUET_FILE}: estimate_constrained is private (decision W14)" in (
        faults
    )
    # A schema.json that lists the column does not make it public.
    schema = _load(out, "schema.json")
    schema["tables"]["municipality_estimates"]["columns"].append(
        {**columns[4], "name": "estimate_constrained"}
    )
    _write_json(out / "schema.json", schema)
    faults = release.check_release(out)
    assert "schema.json: estimate_constrained is private (decision W14)" in faults


def test_the_municipal_file_refuses_an_interval_that_does_not_hold_the_estimate(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, _ = _write(tmp_path, inputs)
    estimates = pl.read_parquet(inputs[0] / "predictions/gbm_national_district_5fold.parquet")
    population = pl.read_parquet(inputs[1] / "ward_population_2022.parquet")
    names = pl.read_parquet(inputs[1] / "municipal_population_2022.parquet")
    sums = release.ward_sums(_table(out), estimates, population)
    stored = pl.read_parquet(inputs[0] / MUNICIPAL_PATH)
    assert release.municipal_table(stored, names, sums).height == 6
    below = stored.with_columns(
        pl.when(pl.col("muni_code") == "M2")
        .then(pl.col("estimate") - 1)
        .otherwise(pl.col("interval_high"))
        .alias("interval_high")
    )
    with pytest.raises(pandera.errors.SchemaError, match="low <= estimate <= high"):
        release.municipal_table(below, names, sums)

    # The same fault in a file edited on disk.
    columns = _load(out, "schema.json")["tables"]["municipality_estimates"]["columns"]
    broken = _munis(out).with_columns(
        pl.when(pl.col("municipality_code") == "M2")
        .then(pl.col("estimate") + 1)
        .otherwise(pl.col("interval_low"))
        .alias("interval_low")
    )
    assert release.table_errors(broken, columns, "t") == [
        "t: 1 rows have an interval that does not hold the estimate"
    ]
    broken.write_parquet(out / release.MUNICIPAL_PARQUET_FILE)
    broken.write_csv(out / release.MUNICIPAL_CSV_FILE)
    faults = release.check_release(out)
    assert (
        f"{release.MUNICIPAL_PARQUET_FILE}: 1 rows have an interval that does not hold the "
        "estimate" in faults
    )


def test_the_ward_table_refuses_an_interval_that_does_not_hold_the_estimate_on_disk(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, _ = _write(tmp_path, inputs)
    broken = _table(out).with_columns(pl.col("interval_high").clip(upper_bound=1000))
    broken.write_parquet(out / release.PARQUET_FILE)
    broken.write_csv(out / release.CSV_FILE)
    faults = release.check_release(out)
    assert any("have an interval that does not hold the estimate" in f for f in faults)


def test_municipal_figures_that_are_not_the_ward_sums_are_refused(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    path = inputs[0] / MUNICIPAL_PATH
    original = pl.read_parquet(path)
    original.with_columns(pl.col("estimate") + 1, pl.col("interval_high") + 1).write_parquet(path)
    with pytest.raises(ExportError, match="not the sums of the ward estimates"):
        _write(tmp_path, inputs)
    original.with_columns(pl.col("statssa_total") + 1).write_parquet(path)
    with pytest.raises(ExportError, match="not the sums of the ward figures"):
        _write(tmp_path, inputs)
    original.filter(pl.col("muni_code") != "M5").write_parquet(path)
    with pytest.raises(ExportError, match="other municipalities"):
        _write(tmp_path, inputs)
    assert not (tmp_path / "data" / "release").exists()


def test_check_release_refuses_municipalities_that_differ_from_the_ward_table(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, _ = _write(tmp_path, inputs)
    fewer = _munis(out).filter(pl.col("municipality_code") != "M5")
    fewer.write_parquet(out / release.MUNICIPAL_PARQUET_FILE)
    fewer.write_csv(out / release.MUNICIPAL_CSV_FILE)
    faults = release.check_release(out)
    assert any("the municipalities are not exactly the ward table's" in f for f in faults)


def test_a_reference_of_zero_gives_an_empty_difference_in_every_file(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    path = inputs[1] / "ward_population_2022.parquet"
    frame = pl.read_parquet(path)
    population = frame["population"].to_list()
    population[5] = 0.3  # rounds to 0 people
    frame.with_columns(pl.Series("population", population)).write_parquet(path)
    for name in (
        "gbm_national_district_5fold",
        "intervals_national_district_5fold",
        "municipal_national_district_5fold",
    ):
        _set_meta(inputs[0] / "predictions" / f"{name}.parquet", population_sha256=_sha(path))
    # The municipal run sums the same ward figures (M29), so its total moves with them.
    municipal = inputs[0] / "predictions" / "municipal_national_district_5fold.parquet"
    totals = {m: sum(p for p, mm in zip(population, MUNIS, strict=True) if mm == m) for m in MUNIS}
    pl.read_parquet(municipal).with_columns(
        pl.col("muni_code").replace_strict(totals, return_dtype=pl.Float64).alias("statssa_total")
    ).write_parquet(municipal)
    out, _ = _write(tmp_path, inputs)
    row = _table(out).row(5, named=True)
    assert row["reference_population"] == 0 and row["difference_pct"] is None
    assert _load(out, f"api-static/v1/wards/{WARD_IDS[5]}.json")["ward"]["difference_pct"] is None
    csv_line = (out / release.CSV_FILE).read_text(encoding="utf-8").splitlines()[6]
    assert f",{row['estimate']},{row['interval_low']},{row['interval_high']},0,," in csv_line
    assert release.check_release(out) == []


def test_the_90_percent_interval_is_used_and_rounding_never_narrows_it(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, _ = _write(tmp_path, inputs)
    stored = pl.read_parquet(
        inputs[0] / "predictions" / "intervals_national_district_5fold.parquet"
    ).filter(pl.col("level") == 0.9)
    for r, s in zip(
        _table(out).iter_rows(named=True), stored.sort("ward_id").iter_rows(named=True), strict=True
    ):
        assert r["interval_low"] <= s["interval_low"] < r["interval_low"] + 1
        assert r["interval_high"] - 1 < s["interval_high"] <= r["interval_high"]
        assert r["interval_low"] <= r["estimate"] <= r["interval_high"]
        assert r["estimate"] == math.floor(s["predicted"] + 0.5)


def test_csv_and_parquet_hold_the_same_values_with_string_codes(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, _ = _write(tmp_path, inputs)
    columns = _load(out, "schema.json")["tables"]["ward_estimates"]["columns"]
    csv = release.read_table(out / release.CSV_FILE, columns)
    assert csv.equals(_table(out), null_equal=True)
    assert csv["ward_id"].dtype == pl.String and csv["ward_number"].dtype == pl.String


def test_schema_json_describes_every_column(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out, _ = _write(tmp_path, inputs)
    schema = _load(out, "schema.json")
    assert set(schema["tables"]) == {"ward_estimates", "municipality_estimates"}
    keys = {"name", "type", "nullable", "unit", "description", "constraints"}
    for table in schema["tables"].values():
        for column in table["columns"]:
            assert set(column) == keys
            assert column["description"] and column["unit"]
    assert (
        "Ward Level Small Area Population Estimates 2022" in schema["reference_population_source"]
    )
    withheld = {w["item"]: w["decisions"] for w in schema["withheld"]}
    assert withheld["estimate_constrained"] == "W14, W2, M16"
    assert not [item for item in withheld if "municipal" in item]


def test_schema_json_catches_a_broken_file(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out, _ = _write(tmp_path, inputs)
    frame = _table(out).with_columns(pl.lit("official").alias("kind"))
    frame.write_parquet(out / release.PARQUET_FILE)
    faults = release.check_release(out)
    assert any("kind" in f for f in faults)
    assert any("do not hold the same values" in f for f in faults)


def test_schema_json_catches_a_lost_leading_digit_and_a_stray_column(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, _ = _write(tmp_path, inputs)
    columns = _load(out, "schema.json")["tables"]["ward_estimates"]["columns"]
    lost = _table(out).with_columns(pl.col("ward_id").str.slice(1))
    assert any("ward_id" in f for f in release.table_errors(lost, columns, "t"))
    extra = _table(out).with_columns(pl.lit(1).alias("estimate_constrained"))
    assert release.table_errors(extra, columns, "t")


def _patterns(node: Any) -> list[str]:
    """Every string `pattern` anywhere in a JSON document. A property named `pattern` (the
    manifest's ward_json block) holds a schema, not a string, and is walked into instead."""
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "pattern" and isinstance(value, str):
                found.append(value)
            else:
                found.extend(_patterns(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_patterns(item))
    return found


# Python `re` syntax that ECMA-262 (JSON Schema's regex dialect) refuses or reads differently:
# inline flags such as (?s), named groups written (?P<...>), atomic groups, possessive
# quantifiers, and the \A, \Z, \z anchors.
_NOT_ECMA = re.compile(r"\(\?(?![:=!]|<[=!]|<[A-Za-z])|\\[AZz]|[*+?}][+]")


def ecma_faults(pattern: str) -> list[str]:
    return [m.group(0) for m in _NOT_ECMA.finditer(pattern)]


def test_the_non_ecma_check_catches_inline_flags_and_python_only_syntax() -> None:
    for bad in ("(?s).*2022.*", "(?i)abc", "(?P<x>a)", r"\Aabc\Z", "a*+", "(?>a)"):
        assert ecma_faults(bad), bad
    for good in (".*2022.*", r"^\d{4}-\d{2}-\d{2}$", "(?:a|b)", "(?=a)", "(?<!a)b", "(?<x>a)"):
        assert not ecma_faults(good), good


def test_every_schema_json_pattern_is_valid_ecma_262(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    """JSON Schema patterns are ECMA-262 regexes, so a JavaScript validator must compile them
    (R3 should change 2). Runs in CI's python job without Node."""
    out, _ = _write(tmp_path, inputs)
    patterns = _patterns(_load(out, "schema.json"))
    assert ".*2022.*" in patterns
    assert len(patterns) >= 8
    for pattern in patterns:
        assert not ecma_faults(pattern), pattern
        re.compile(pattern)


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_every_schema_json_pattern_compiles_in_node(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    """The same patterns through a real JavaScript engine, where one is installed."""
    out, _ = _write(tmp_path, inputs)
    patterns = _patterns(_load(out, "schema.json"))
    script = (
        "const ps = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "const bad = [];"
        "for (const p of ps) { try { new RegExp(p, 'u'); } catch (e) { bad.push(p); } }"
        "process.stdout.write(JSON.stringify(bad));"
    )
    done = subprocess.run(
        ["node", "-e", script],
        input=json.dumps(patterns),
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(done.stdout) == []
    refused = subprocess.run(
        ["node", "-e", script],
        input=json.dumps(["(?s).*2022.*"]),
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(refused.stdout) == ["(?s).*2022.*"]


def test_each_ward_file_carries_the_interval_note_and_the_method_link(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    """R3 should change 3: C.6 wants the model-error sentence wherever an interval is shown,
    and architecture.md (API) wants a link to the method page in every response."""
    out, _ = _write(tmp_path, inputs)
    results = (ROOT / "docs" / "results.md").read_text(encoding="utf-8")
    assert release.INTERVAL_NOTE in results  # the wording results.md already uses
    for ward_id in WARD_IDS:
        document = _load(out, f"api-static/v1/wards/{ward_id}.json")
        assert document["interval_note"] == release.INTERVAL_NOTE
        assert document["method_link"] == "/method"
    schema = _load(out, "schema.json")["files"]["api-static/v1/wards/{ward_id}.json"]
    assert {"interval_note", "method_link"} <= set(schema["required"])
    assert schema["properties"]["interval_note"]["const"] == release.INTERVAL_NOTE
    assert "site-relative" in schema["properties"]["method_link"]["description"]
    assert (ROOT / "web" / "src" / "app" / "method").is_dir()


@pytest.mark.parametrize("field", ["interval_note", "method_link"])
def test_a_ward_file_without_its_note_or_link_is_caught(
    tmp_path: Path, inputs: tuple[Path, Path], field: str
) -> None:
    out, _ = _write(tmp_path, inputs)
    path = out / f"api-static/v1/wards/{WARD_IDS[0]}.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    del document[field]
    path.write_text(json.dumps(document), encoding="utf-8")
    assert any(f"missing {field}" in f for f in release.check_release(out))


def test_an_interval_low_of_0_is_refused(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    """R3 should change 6: schema.json sets minimum 1 and the checker enforces it."""
    out, _ = _write(tmp_path, inputs)
    schema = _load(out, "schema.json")
    columns = schema["tables"]["ward_estimates"]["columns"]
    low = next(c for c in columns if c["name"] == "interval_low")
    assert low["constraints"]["minimum"] == 1
    ward = schema["files"]["api-static/v1/wards/{ward_id}.json"]["properties"]["ward"]
    assert ward["properties"]["interval_low"]["minimum"] == 1
    zero = _table(out).with_columns(
        pl.when(pl.col("ward_id") == WARD_IDS[0])
        .then(0)
        .otherwise(pl.col("interval_low"))
        .alias("interval_low")
    )
    assert any("interval_low: 0 is below 1" in f for f in release.table_errors(zero, columns, "t"))
    one = zero.with_columns(pl.col("interval_low").clip(lower_bound=1))
    assert release.table_errors(one, columns, "t") == []
    zero.write_parquet(out / release.PARQUET_FILE)
    zero.write_csv(out / release.CSV_FILE)
    assert any("interval_low: 0 is below 1" in f for f in release.check_release(out))


def test_a_ward_json_that_differs_from_the_table_is_caught(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, _ = _write(tmp_path, inputs)
    path = out / f"api-static/v1/wards/{WARD_IDS[0]}.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["ward"]["estimate"] += 1
    path.write_text(json.dumps(document), encoding="utf-8")
    assert any("differs from the table row" in f for f in release.check_release(out))


def test_the_manifest(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out, _ = _write(tmp_path, inputs)
    manifest = _load(out, "manifest.json")
    assert manifest["release_version"] == "0.9.0"
    assert manifest["written"] == "2026-12-09"
    assert manifest["git_commit"] == COMMIT
    for name, digest in manifest["files"].items():
        assert _sha(out / name) == digest, name
    assert set(manifest["files"]) == {
        "ward_estimates_2022.csv",
        "ward_estimates_2022.parquet",
        "municipality_estimates_2022.csv",
        "municipality_estimates_2022.parquet",
        "schema.json",
        "LICENSE-DATA.md",
    }
    assert manifest["municipal_published"] is True
    assert manifest["ward_json"]["files"] == N
    lines = "".join(
        f"api-static/v1/wards/{w}.json {_sha(out / 'api-static/v1/wards' / f'{w}.json')}\n"
        for w in sorted(WARD_IDS)
    )
    assert manifest["ward_json"]["sha256"] == hashlib.sha256(lines.encode()).hexdigest()
    assert manifest["inputs"]["gbm_national_district_5fold.parquet"] == _sha(
        inputs[0] / "predictions" / "gbm_national_district_5fold.parquet"
    )
    assert "wards_2020.parquet" in manifest["inputs"]
    assert manifest["runs"]["model"]["mlflow_run_id"] == "model-run-1"
    assert manifest["runs"]["intervals"]["mlflow_run_id"] == "interval-run-1"
    assert manifest["runs"]["municipal"]["mlflow_run_id"] is None
    population = inputs[1] / "ward_population_2022.parquet"
    assert manifest["run_data"] == {**HASHES, "population_sha256": _sha(population)}
    assert manifest["run_data"]["folds_file_sha256"] == "a" * 64


def test_a_manifest_that_breaks_its_schema_stops_before_any_public_file(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out = tmp_path / "data" / "release" / "v0.9.0"
    with pytest.raises(ExportError, match=r"manifest.json .*git_commit"):
        release.write_release(
            out_dir=out,
            private_out=tmp_path / "data" / "release-private" / "v0.9.0",
            processed_dir=inputs[0],
            interim_dir=inputs[1],
            today=TODAY,
            commit="not-a-commit",
            license_path=ROOT / "LICENSE-DATA.md",
        )
    assert not out.exists() or _files(out) == []
    assert not (tmp_path / "data" / "release-private").exists()


def test_the_metrics_summary_is_overall_only(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out, _ = _write(tmp_path, inputs)
    metrics = _load(out, "manifest.json")["metrics"]
    assert metrics["model"] == METRICS
    assert [r["level"] for r in metrics["interval_coverage"]] == [0.5, 0.8, 0.9]
    assert all(r["wards"] == 24 for r in metrics["interval_coverage"])
    assert metrics["municipal_summary"] == {
        "municipalities": 6,
        "inside": 5,
        "below": 1,
        "above": 0,
        "coverage": 5 / 6,
        "median_width_pct": 0.8,
    }
    text = (out / "manifest.json").read_text(encoding="utf-8")
    assert "Eastern Cape" not in text and "Municipality M" not in text


def test_the_manifest_schema_says_fractions_not_percent_for_every_metrics_block(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    """`median_width_pct` is a fraction (0.8 is 80%) in all three blocks, despite its name."""
    out, _ = _write(tmp_path, inputs)
    metrics = _load(out, "schema.json")["files"]["manifest.json"]["properties"]["metrics"]
    properties = metrics["properties"]
    coverage = properties["interval_coverage"]["items"]
    for block in (properties["model"], coverage, properties["municipal_summary"]):
        assert "Fractions, not percent" in block["description"]
    assert "median_width_pct" in coverage["description"]
    assert "median_width_pct" in properties["municipal_summary"]["description"]
    assert "coverage_before_widening" in coverage["description"]


def test_schema_text_for_r3_should_change_4_5_and_8(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    """Description text only: ward intervals do not add up, coverage counts are unrounded,
    and the municipal run is not tracked in MLflow."""
    out, _ = _write(tmp_path, inputs)
    schema = _load(out, "schema.json")
    columns = {c["name"]: c for c in schema["tables"]["ward_estimates"]["columns"]}
    for name in ("interval_low", "interval_high"):
        assert "do not add up to a municipal interval" in columns[name]["description"]
        assert release.INTERVAL_NOTE in columns[name]["description"]  # G10a, R3 recheck
    manifest = schema["files"]["manifest.json"]["properties"]
    coverage = manifest["metrics"]["properties"]["interval_coverage"]["items"]
    assert "unrounded" in coverage["description"]
    assert "a ward or so" in coverage["description"]
    municipal = manifest["runs"]["properties"]["municipal"]
    assert "not tracked in MLflow" in municipal["description"]
    assert "not tracked in MLflow" in municipal["properties"]["mlflow_run_id"]["description"]
    assert municipal["required"] == ["task", "scheme", "mlflow_run_id"]


def _assert_municipal_files_withheld(out: Path) -> None:
    """The ward files are released and the municipal files are not (W17)."""
    files = _files(out)
    assert release.MUNICIPAL_CSV_FILE not in files
    assert release.MUNICIPAL_PARQUET_FILE not in files
    assert release.CSV_FILE in files and release.PARQUET_FILE in files
    assert len([f for f in files if f.startswith("api-static/v1/wards/")]) == N
    manifest = _load(out, "manifest.json")
    assert manifest["municipal_published"] is False
    assert "municipal_summary" not in manifest["metrics"]
    assert not set(release.MUNICIPAL_FILES) & set(manifest["files"])
    withheld = {w["item"]: w["decisions"] for w in manifest["withheld"]}
    item = f"{release.MUNICIPAL_CSV_FILE}, {release.MUNICIPAL_PARQUET_FILE}"
    assert withheld[item] == "M29, W11, W17"
    # The fixture's municipal counts (5 inside, 1 below) appear nowhere.
    assert '"inside"' not in (out / "manifest.json").read_text(encoding="utf-8")
    assert release.check_release(out) == []


def test_an_m29_stop_withholds_the_municipal_files_only(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    path = inputs[0] / MUNICIPAL_PATH
    _set_meta(path, publication_stops=["every total falls below its interval"])
    out, hidden = _write(tmp_path, inputs)
    _assert_municipal_files_withheld(out)
    assert "every total falls below" not in (out / "manifest.json").read_text(encoding="utf-8")
    assert _files(hidden) == ["manifest.json", "ward_estimates_constrained_2022.csv"]


def test_a_stopped_municipal_run_gives_a_withheld_section_then_a_ward_only_release(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    """One stopped meta file drives both halves of `wardpop all` after the stop (W17): the
    results.md section from `train-municipal`, then the export."""
    from wardpop.models import municipal_national as mn

    path = inputs[0] / MUNICIPAL_PATH
    stops = ["every one of the 6 municipal totals falls below its interval"]
    _set_meta(path, publication_stops=stops)
    meta = _meta(path)
    run = mn.MunicipalRun(pl.DataFrame(), meta, path)
    section = mn.summary_markdown(run)
    assert section == mn.withheld_markdown(release.SCHEME)
    assert "`municipality_estimates_2022.csv` and `.parquet` are left out" in section
    assert stops[0] not in section and "below" not in section
    out, _ = _write(tmp_path, inputs)
    _assert_municipal_files_withheld(out)


def test_a_stopped_rerun_removes_municipal_files_an_earlier_run_wrote(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, _ = _write(tmp_path, inputs)
    assert (out / release.MUNICIPAL_CSV_FILE).is_file()
    _set_meta(inputs[0] / MUNICIPAL_PATH, publication_stops=["fewer than 30 municipalities"])
    _write(tmp_path, inputs)
    _assert_municipal_files_withheld(out)


def test_check_release_refuses_a_missing_municipal_file_without_a_stop(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, _ = _write(tmp_path, inputs)
    assert _load(out, "manifest.json")["municipal_published"] is True
    (out / release.MUNICIPAL_CSV_FILE).unlink()
    (out / release.MUNICIPAL_PARQUET_FILE).unlink()
    faults = release.check_release(out)
    assert f"{release.MUNICIPAL_CSV_FILE}: missing" in faults
    assert f"{release.MUNICIPAL_PARQUET_FILE}: missing" in faults
    # Saying the files were withheld does not pass while the run's municipal counts are there.
    manifest = _load(out, "manifest.json")
    manifest["municipal_published"] = False
    for name in release.MUNICIPAL_FILES:
        del manifest["files"][name]
    _write_json(out / "manifest.json", manifest)
    faults = release.check_release(out)
    assert "manifest.json: municipal_published is False but metrics has municipal_summary" in (
        faults
    )
    # A manifest without the flag needs the files.
    del manifest["municipal_published"]
    _write_json(out / "manifest.json", manifest)
    faults = release.check_release(out)
    assert "manifest.json $: missing municipal_published" in faults
    assert f"{release.MUNICIPAL_CSV_FILE}: missing" in faults


def test_check_release_refuses_a_municipal_file_left_in_a_stopped_release(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    _set_meta(inputs[0] / MUNICIPAL_PATH, publication_stops=["fewer than 30 municipalities"])
    out, _ = _write(tmp_path, inputs)
    (out / release.MUNICIPAL_CSV_FILE).write_text("x", encoding="utf-8")
    assert release.check_release(out) == [f"{release.MUNICIPAL_CSV_FILE}: not a release file"]


def test_check_release_refuses_a_stopped_release_whose_withheld_list_omits_the_stop(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    _set_meta(inputs[0] / MUNICIPAL_PATH, publication_stops=["fewer than 30 municipalities"])
    out, _ = _write(tmp_path, inputs)
    manifest = _load(out, "manifest.json")
    item = release.MUNICIPAL_STOP_WITHHELD["item"]
    fault = "manifest.json: municipal_published is False but withheld does not name the "
    fault += "municipal stop"
    # An entry with the right item but other text (an older reason, say) is not the stop entry.
    for entry in manifest["withheld"]:
        if entry["item"] == item:
            entry["reason"] = "edited"
    _write_json(out / "manifest.json", manifest)
    assert release.check_release(out) == [fault]
    manifest["withheld"] = [w for w in manifest["withheld"] if w["item"] != item]
    _write_json(out / "manifest.json", manifest)
    assert release.check_release(out) == [fault]


def test_check_release_refuses_a_published_release_whose_withheld_list_names_the_stop(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, _ = _write(tmp_path, inputs)
    manifest = _load(out, "manifest.json")
    assert manifest["municipal_published"] is True
    manifest["withheld"].append(dict(release.MUNICIPAL_STOP_WITHHELD))
    _write_json(out / "manifest.json", manifest)
    assert release.check_release(out) == [
        "manifest.json: municipal_published is True but withheld names the municipal stop"
    ]


def _drop_meta_key(path: Path, key: str) -> None:
    document = _meta(path)
    del document[key]
    _write_json(path.with_suffix(".meta.json"), document)


def _assert_no_coverage(out: Path) -> None:
    metrics = _load(out, "manifest.json")["metrics"]
    assert "interval_coverage" not in metrics
    text = (out / "manifest.json").read_text(encoding="utf-8")
    # 19/24 is the fixture's coverage before widening; 20/24 equals the municipal 5/6.
    assert str(19 / 24) not in text and "coverage_before_widening" not in text
    assert release.check_release(out) == []


def test_interval_coverage_stays_out_when_m28_stops_it(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    path = inputs[0] / "predictions" / "intervals_national_district_5fold.parquet"
    _set_meta(path, publication_stops=["a group holds fewer than 30 wards"])
    out, _ = _write(tmp_path, inputs)
    _assert_no_coverage(out)
    assert "a group holds" not in (out / "manifest.json").read_text(encoding="utf-8")
    assert "municipal_summary" in _load(out, "manifest.json")["metrics"]


@pytest.mark.parametrize("missing", [None, "absent"])
def test_a_run_without_a_publication_stop_list_counts_as_stopped(
    tmp_path: Path, inputs: tuple[Path, Path], missing: str | None
) -> None:
    def unlist(name: str) -> None:
        path = inputs[0] / "predictions" / f"{name}.parquet"
        if missing is None:
            _set_meta(path, publication_stops=None)
        else:
            _drop_meta_key(path, "publication_stops")

    unlist("intervals_national_district_5fold")
    out, _ = _write(tmp_path, inputs)
    _assert_no_coverage(out)
    shutil.rmtree(tmp_path / "data")
    unlist("municipal_national_district_5fold")
    out, _ = _write(tmp_path, inputs)
    _assert_municipal_files_withheld(out)


def test_publication_stopped_fails_closed() -> None:
    assert release.publication_stopped({"publication_stops": []}) is False
    for meta in ({}, {"publication_stops": None}, {"publication_stops": "none"}):
        assert release.publication_stopped(meta) is True, meta
    assert release.publication_stopped({"publication_stops": ["x"]}) is True


def test_the_private_files(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    _, hidden = _write(tmp_path, inputs)
    constrained = pl.read_csv(
        hidden / "ward_estimates_constrained_2022.csv", schema_overrides={"ward_id": pl.String}
    )
    assert constrained["ward_id"].to_list() == sorted(WARD_IDS)
    manifest = _load(hidden, "manifest.json")
    assert manifest["private_notice"].startswith("PRIVATE")
    for name, digest in manifest["files"].items():
        assert _sha(hidden / name) == digest


def test_the_private_folder_cannot_sit_inside_the_public_one(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    with pytest.raises(ExportError, match="private folder"):
        release.write_release(
            out_dir=tmp_path / "out",
            private_out=tmp_path / "out" / "private",
            processed_dir=inputs[0],
            interim_dir=inputs[1],
            commit=COMMIT,
            license_path=ROOT / "LICENSE-DATA.md",
        )


def test_a_rerun_removes_files_an_earlier_run_left(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, hidden = _write(tmp_path, inputs)
    # Files under the names used before W15 put 2022 in them.
    (out / "municipality_estimates.csv").write_text("x", encoding="utf-8")
    (out / "ward_estimates.csv").write_text("x", encoding="utf-8")
    (hidden / "ward_estimates_constrained.csv").write_text("x", encoding="utf-8")
    (out / "api-static/v1/wards/99999999.json").write_text("{}", encoding="utf-8")
    (hidden / "wards_simplified.geojson").write_text("{}", encoding="utf-8")
    _write(tmp_path, inputs)
    assert not (out / "municipality_estimates.csv").exists()
    assert not (out / "ward_estimates.csv").exists()
    assert not (hidden / "ward_estimates_constrained.csv").exists()
    assert not (out / "api-static/v1/wards/99999999.json").exists()
    assert not (hidden / "wards_simplified.geojson").exists()
    assert release.check_release(out) == []


def test_check_release_refuses_a_file_the_release_does_not_define(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, _ = _write(tmp_path, inputs)
    (out / "wards_simplified.geojson").write_text("{}", encoding="utf-8")
    (out / "municipality_estimates.csv").write_text("x", encoding="utf-8")
    (out / "ward_estimates.parquet").write_text("x", encoding="utf-8")
    faults = release.check_release(out)
    assert any("wards_simplified.geojson: a geometry file" in f for f in faults)
    assert any("municipality_estimates.csv: not a release file" in f for f in faults)
    assert any("ward_estimates.parquet: not a release file" in f for f in faults)


@pytest.mark.parametrize("name", ["10000000.json.bak", "notes.txt", "1000000.json", "x.json"])
def test_check_release_refuses_a_stray_file_in_the_ward_folder(
    tmp_path: Path, inputs: tuple[Path, Path], name: str
) -> None:
    out, _ = _write(tmp_path, inputs)
    (out / "api-static/v1/wards" / name).write_text("{}", encoding="utf-8")
    faults = release.check_release(out)
    assert f"api-static/v1/wards/{name}: not a release file" in faults


def test_check_release_refuses_a_ward_file_altered_after_writing(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, _ = _write(tmp_path, inputs)
    path = out / f"api-static/v1/wards/{WARD_IDS[0]}.json"
    # Same values, other bytes: only the hash can catch it.
    path.write_bytes(json.dumps(json.loads(path.read_bytes())).encode("utf-8"))
    faults = release.check_release(out)
    assert faults == [
        "api-static/v1/wards: the ward files on disk do not match the manifest digest"
    ]


@pytest.mark.parametrize(
    "name",
    [
        "LICENSE-DATA.md",
        "schema.json",
        "ward_estimates_2022.csv",
        "municipality_estimates_2022.csv",
    ],
)
def test_check_release_refuses_a_listed_file_altered_after_writing(
    tmp_path: Path, inputs: tuple[Path, Path], name: str
) -> None:
    out, _ = _write(tmp_path, inputs)
    with (out / name).open("ab") as handle:
        handle.write(b"\n")
    faults = release.check_release(out)
    assert f"{name}: the bytes on disk do not match the manifest hash" in faults


def test_check_release_refuses_a_missing_licence(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out, _ = _write(tmp_path, inputs)
    (out / "LICENSE-DATA.md").unlink()
    assert release.check_release(out) == ["LICENSE-DATA.md: listed in the manifest but missing"]


def test_check_release_refuses_a_manifest_that_lists_other_files(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out, _ = _write(tmp_path, inputs)
    manifest = _load(out, "manifest.json")
    del manifest["files"]["LICENSE-DATA.md"]
    manifest["ward_json"]["files"] = N + 1
    _write_json(out / "manifest.json", manifest)
    faults = release.check_release(out)
    assert any(f.startswith("manifest.json: files lists") for f in faults)
    assert any("ward_json.files is 25" in f for f in faults)


def test_a_wrongly_named_release_folder_is_refused_before_anything_is_written(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    pilot_file = tmp_path / "data" / "release" / "pilot-0.2.0" / "results.json"
    pilot_file.parent.mkdir(parents=True)
    pilot_file.write_text("{}", encoding="utf-8")
    with pytest.raises(ExportError, match=r"must be named v0.9.0"):
        release.write_release(
            out_dir=tmp_path / "data" / "release",
            private_out=tmp_path / "data" / "release-private" / "v0.9.0",
            processed_dir=inputs[0],
            interim_dir=inputs[1],
            commit=COMMIT,
            license_path=ROOT / "LICENSE-DATA.md",
        )
    assert pilot_file.is_file()


def test_the_manifest_schema_refuses_a_named_row(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out, _ = _write(tmp_path, inputs)
    schema = _load(out, "schema.json")["files"]["manifest.json"]
    manifest = _load(out, "manifest.json")
    assert pilot.schema_errors(manifest, schema) == []
    for change in (
        {"municipal_summary": {**manifest["metrics"]["municipal_summary"], "name": "Cape Town"}},
        {"interval_coverage": [{**manifest["metrics"]["interval_coverage"][0], "group": "WC"}]},
        {"by_province": []},
        {"model": {**manifest["metrics"]["model"], "wards": "all"}},
    ):
        broken = {**manifest, "metrics": {**manifest["metrics"], **change}}
        assert pilot.schema_errors(broken, schema), change


def test_output_is_reproducible(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out, _ = _write(tmp_path, inputs)
    first = {n: _sha(out / n) for n in _files(out)}
    _write(tmp_path, inputs)
    assert {n: _sha(out / n) for n in _files(out)} == first


# Wording (docs/responsible-ai.md) ------------------------------------------------------------


def _banned() -> list[str]:
    spec = importlib.util.spec_from_file_location("copy_rules", ROOT / "tests" / "test_copy.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    text = (ROOT / "docs" / "responsible-ai.md").read_text(encoding="utf-8")
    phrases: list[str] = module.banned_phrases(text)
    assert phrases
    return phrases


def test_no_public_text_uses_a_banned_phrase(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out, _ = _write(tmp_path, inputs)
    banned = _banned()
    ward_file = f"api-static/v1/wards/{WARD_IDS[0]}.json"
    # The ward file's own text, the interval note and the method link included, is scanned.
    assert release.INTERVAL_NOTE in (out / ward_file).read_text(encoding="utf-8")
    for name in ("schema.json", "manifest.json", ward_file):
        text = (out / name).read_text(encoding="utf-8").lower()
        for phrase in banned:
            assert phrase.lower() not in text, (name, phrase)


# Refusals -----------------------------------------------------------------------------------


def test_intervals_around_other_estimates_are_refused(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    path = inputs[0] / "predictions" / "intervals_national_district_5fold.parquet"
    _set_meta(path, national_predictions_sha256="e" * 64)
    with pytest.raises(ExportError, match="other estimates"):
        _write(tmp_path, inputs)


def test_intervals_from_another_method_or_a_stand_in_fitter_are_refused(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    path = inputs[0] / "predictions" / "intervals_national_district_5fold.parquet"
    _set_meta(path, fixed_fitter=False)
    with pytest.raises(ExportError, match="M28"):
        _write(tmp_path, inputs)
    _set_meta(path, fixed_fitter=True, method_sha256="f" * 64)
    with pytest.raises(ExportError, match="M28"):
        _write(tmp_path, inputs)


def test_runs_from_different_data_are_refused(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    path = inputs[0] / "predictions" / "municipal_national_district_5fold.parquet"
    _set_meta(path, folds_content_sha256="9" * 64)
    with pytest.raises(ExportError, match="different data"):
        _write(tmp_path, inputs)


def test_a_changed_population_file_is_refused(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    path = inputs[1] / "ward_population_2022.parquet"
    pl.read_parquet(path).with_columns(pl.col("population") + 1).write_parquet(path)
    with pytest.raises(ExportError, match="not the file the runs were made from"):
        _write(tmp_path, inputs)


def test_estimates_outside_the_fixed_search_are_refused(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    path = inputs[0] / "predictions" / "gbm_national_district_5fold.parquet"
    _set_meta(path, fixed_search=False)
    with pytest.raises(ExportError, match="fixed search"):
        _write(tmp_path, inputs)


def test_stale_settlement_types_are_refused(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    _set_meta(inputs[0] / "settlement_types.parquet", features_sha256="0" * 64)
    with pytest.raises(ExportError, match="settlement types"):
        _write(tmp_path, inputs)


def test_a_constrained_file_from_other_estimates_is_refused(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    path = inputs[0] / "predictions" / "constrained_national_district_5fold.parquet"
    frame = pl.read_parquet(path)
    frame.with_columns(pl.col("predicted") * 1.01).write_parquet(path)
    with pytest.raises(ExportError, match="constrained"):
        _write(tmp_path, inputs)


def test_a_ward_from_another_vintage_is_refused(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    path = inputs[1] / "wards_2020.parquet"
    pl.read_parquet(path).with_columns(
        pl.lit(2016, dtype=pl.Int16).alias("boundary_year")
    ).write_parquet(path)
    with pytest.raises(ExportError, match="boundary_year"):
        _write(tmp_path, inputs)


def test_a_missing_input_is_named(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    (inputs[0] / "settlement_types.parquet").unlink()
    with pytest.raises(ExportError, match=r"settlement_types.parquet"):
        _write(tmp_path, inputs)


def test_the_written_out_file_names_match_the_municipal_module() -> None:
    """release.py does not import models/municipal_national.py (rule 6 guard), so its copies
    of the file names are checked here."""
    from wardpop.models import municipal_national

    assert release.MUNICIPAL_STEM == municipal_national.OUTPUT_STEM
    assert release.CONSTRAINED_STEM == municipal_national.CONSTRAINED_STEM
    assert release.MUNICIPAL_FILE == municipal_national.MUNICIPAL_FILE
    assert release.SCHEME == municipal_national.CONSTRAINED_SCHEME


def _git(repo: Path, *args: str) -> None:
    """Run git in a temp repo, cut off from the user's global config, hooks and signing."""
    empty = repo.parent / "empty.gitconfig"
    empty.write_text("", encoding="utf-8")
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": str(empty),
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.com",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "core.hooksPath=",
            *args,
        ],
        cwd=repo,
        check=True,
        capture_output=True,
        env=env,
    )


def test_git_commit_refuses_uncommitted_source_but_not_other_changes(tmp_path: Path) -> None:
    """The commit in the manifest must be the source that made the files. A file the run
    itself writes (docs/results.md) must not block it."""
    repo = tmp_path / "repo"
    for name in ("src/pkg.py", "pyproject.toml", "uv.lock", "LICENSE-DATA.md", "docs/results.md"):
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text("one", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "first")
    head = release.git_commit(repo)
    assert len(head) == 40

    (repo / "docs" / "results.md").write_text("changed by the run", encoding="utf-8")
    (repo / "notes.txt").write_text("untracked, elsewhere", encoding="utf-8")
    assert release.git_commit(repo) == head

    for name in ("src/pkg.py", "pyproject.toml", "uv.lock", "LICENSE-DATA.md"):
        (repo / name).write_text("two", encoding="utf-8")
        with pytest.raises(ExportError, match=r"uncommitted changes.*commit them first"):
            release.git_commit(repo)
        (repo / name).write_text("one", encoding="utf-8")
        assert release.git_commit(repo) == head
    (repo / "src" / "new.py").write_text("untracked source", encoding="utf-8")
    with pytest.raises(ExportError, match=r"src/new\.py"):
        release.git_commit(repo)
    # A repo that hides untracked files does not hide them from the guard.
    _git(repo, "config", "status.showUntrackedFiles", "no")
    (repo / "src" / "sub").mkdir()
    (repo / "src" / "sub" / "other.py").write_text("untracked source", encoding="utf-8")
    (repo / "src" / "new.py").unlink()
    with pytest.raises(ExportError, match=r"src/sub/other\.py"):
        release.git_commit(repo)


def test_half_up() -> None:
    assert release.half_up(0.5) == 1
    assert release.half_up(1234.49) == 1234
    assert release.half_up(2.5) == 3  # not banker's rounding
    with pytest.raises(ExportError):
        release.half_up(float("nan"))


# The pilot export is unchanged (decision P16) -----------------------------------------------


def test_the_pilot_release_name_is_unchanged() -> None:
    assert pilot.release_name() == f"pilot-{config.VERSION}"
    assert release.release_name() == "v0.9.0"
    assert pilot.release_dir() != release.release_dir()


def test_a_national_export_leaves_the_pilot_folder_alone(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    folder = tmp_path / "data" / "release" / f"pilot-{config.VERSION}"
    (folder / "private").mkdir(parents=True)
    (folder / "results.json").write_text('{"pilot": true}\n', encoding="utf-8")
    (folder / "private" / "ward_estimates.json").write_text("{}\n", encoding="utf-8")
    before = {n: _sha(folder / n) for n in _files(folder)}
    _write(tmp_path, inputs)
    assert {n: _sha(folder / n) for n in _files(folder)} == before


# The command and the optional private geometry ---------------------------------------------


def _install(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "PROCESSED_DIR", inputs[0])
    monkeypatch.setattr(config, "INTERIM_DIR", inputs[1])
    monkeypatch.setattr(release, "git_commit", lambda repo: COMMIT)
    (tmp_path / "LICENSE-DATA.md").write_bytes((ROOT / "LICENSE-DATA.md").read_bytes())


def test_export_release_command(
    tmp_path: Path, inputs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    _install(monkeypatch, tmp_path, inputs)
    result = runner.invoke(app, ["export", "--release"])
    assert result.exit_code == 0, result.output
    out = tmp_path / "data" / "release" / "v0.9.0"
    assert release.check_release(out) == []
    assert (out / "municipality_estimates_2022.csv").is_file()
    assert (
        tmp_path / "data" / "release-private" / "v0.9.0" / "ward_estimates_constrained_2022.csv"
    ).is_file()


def test_export_command_reports_a_missing_input(
    tmp_path: Path, inputs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    _install(monkeypatch, tmp_path, inputs)
    (inputs[0] / "settlement_types.parquet").unlink()
    result = runner.invoke(app, ["export", "--release"])
    assert result.exit_code == 2
    assert "settlement_types.parquet" in result.output


@pytest.mark.parametrize(
    "args",
    [
        ["export", "--pilot", "--release"],
        ["export", "--pilot", "--with-private-geometry"],
        ["export", "--release", "--with-private-map"],
    ],
)
def test_export_refuses_mixed_flags(args: list[str]) -> None:
    assert runner.invoke(app, args).exit_code == 2


def _square(i: int) -> bytes:
    west, south = 18.4 + 0.03 * i, -33.95
    return shapely.to_wkb(
        Polygon(
            [(west, south), (west + 0.02, south), (west + 0.02, south + 0.02), (west, south + 0.02)]
        )
    )


def test_geometry_goes_to_the_private_folder_only_when_asked(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    path = inputs[1] / "wards_2020.parquet"
    pl.read_parquet(path).drop("geometry").with_columns(
        pl.Series("area_km2", [4.0] * N, dtype=pl.Float64),
        pl.Series("geometry", [_square(i) for i in range(N)], dtype=pl.Binary),
    ).write_parquet(path)
    out, hidden = _write(tmp_path, inputs, with_private_geometry=True)
    outlines = _load(hidden, "wards_simplified.geojson")
    assert sorted(f["properties"]["ward_id"] for f in outlines["features"]) == sorted(WARD_IDS)
    assert "wards_simplified.geojson" in _load(hidden, "manifest.json")["files"]
    assert not [n for n in _files(out) if n.endswith(".geojson")]
    assert "wards_simplified" not in (out / "manifest.json").read_text(encoding="utf-8")


def test_national_outlines_refuse_a_public_folder(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    from wardpop.ingest.private_map import PrivateMapError, write_national_outlines

    with pytest.raises(PrivateMapError, match="release-private"):
        write_national_outlines(
            inputs[1] / "wards_2020.parquet", WARD_IDS, tmp_path / "release" / "x.geojson"
        )


def test_importing_the_release_export_loads_no_geometry_library() -> None:
    """Hard rule 4: GeoPandas and shapely load only inside ingest."""
    code = (
        "import sys; import wardpop.cli, wardpop.export.release; "
        "bad = [m for m in ('geopandas', 'shapely') if m in sys.modules]; "
        "print(','.join(bad)); sys.exit(1 if bad else 0)"
    )
    run = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
    assert run.returncode == 0, f"loaded: {run.stdout} {run.stderr[-300:]}"
