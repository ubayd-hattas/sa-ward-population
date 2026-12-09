"""Pilot export tests on synthetic wards only. No real population or ward file is read."""

import datetime
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pandera.errors
import polars as pl
import pytest
import shapely
from shapely.geometry import Polygon
from typer.testing import CliRunner

from wardpop import config
from wardpop.cli import app
from wardpop.export import pilot

runner = CliRunner()
N = 12
WARD = "private/ward_estimates.json"
WARD_IDS = [f"1{i:07d}" for i in range(N)]
HASHES = {
    "folds_file_sha256": "a" * 64,
    "folds_content_sha256": "b" * 64,
    "features_sha256": "c" * 64,
    "population_sha256": "d" * 64,
}
METRICS = {
    "wards": 12.0,
    "median_abs_pct_error": 0.3,
    "rmse_log_density": 0.6,
    "mean_signed_log_error": -0.1,
    "within_10pct": 0.1,
    "within_25pct": 0.4,
    "within_50pct": 0.7,
    "municipalities": 4.0,
    "median_abs_municipal_error": 0.15,
}


def _predicted(i: int) -> float:
    return 1000.0 + 37.31 * i


def _write_json(path: Path, document: object) -> None:
    path.write_text(json.dumps(document), encoding="utf-8")


def _results(names: list[str], scale: float = 1.0) -> list[dict[str, Any]]:
    return [
        {"baseline": n, **{k: v * scale if k.endswith("error") else v for k, v in METRICS.items()}}
        for n in names
    ]


def _coverage() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = [
        {
            "district_code": f"D{f}",
            "fold": f,
            "wards": 4,
            "calibration_wards": 8,
            "width_log": 0.7,
            "coverage": 0.75,
            "below": 0,
            "above": 1,
            "median_width_pct": 1.4,
        }
        for f in range(3)
    ]
    rows.append(
        {
            "district_code": "All",
            "fold": None,
            "wards": 12,
            "calibration_wards": None,
            "width_log": None,
            "coverage": 0.75,
            "below": 0,
            "above": 3,
            "median_width_pct": 1.4,
        }
    )
    return rows


def _municipal_summary() -> list[dict[str, Any]]:
    """D0 holds 1 municipality and D1 holds 2: counted in All, never listed (W11)."""
    # municipalities, inside, below, above
    counts = {0: (1, 0, 1, 0), 1: (2, 2, 0, 0), 2: (3, 2, 0, 1)}
    rows: list[dict[str, Any]] = [
        {
            "district_code": f"D{f}",
            "fold": f,
            "municipalities": n,
            "calibration_municipalities": 6 - n,
            "inside": inside,
            "below": below,
            "above": above,
            "coverage": inside / n,
            "median_width_pct": 2.0,
        }
        for f, (n, inside, below, above) in counts.items()
    ]
    rows.append(
        {
            "district_code": "All",
            "fold": None,
            "municipalities": 6,
            "calibration_municipalities": None,
            "inside": 4,
            "below": 1,
            "above": 1,
            "coverage": 4 / 6,
            "median_width_pct": 2.0,
        }
    )
    return rows


@pytest.fixture
def inputs(tmp_path: Path) -> tuple[Path, Path]:
    """(processed_dir, interim_dir) holding a tiny synthetic pilot."""
    processed, interim = tmp_path / "processed", tmp_path / "interim"
    predictions = processed / "predictions"
    predictions.mkdir(parents=True)
    interim.mkdir()
    folds = [i // 4 for i in range(N)]
    estimates = pl.DataFrame(
        {
            "ward_id": WARD_IDS,
            "boundary_year": pl.Series([2020] * N, dtype=pl.Int16),
            "scheme": ["pilot_wc"] * N,
            "fold": pl.Series(folds, dtype=pl.Int8),
            "model": ["LightGBM"] * N,
            "predicted": [_predicted(i) for i in range(N)],
        }
    )
    estimates.write_parquet(predictions / "gbm_pilot_wc.parquet")
    width = 0.7
    intervals = estimates.with_columns(
        pl.lit(width).alias("width_log"),
        pl.lit(0.9).alias("level"),
        (pl.col("predicted") * pl.lit(-width).exp()).alias("interval_low"),
        (pl.col("predicted") * pl.lit(width).exp()).alias("interval_high"),
    ).select(
        "ward_id",
        "boundary_year",
        "scheme",
        "fold",
        "model",
        "level",
        "predicted",
        "width_log",
        "interval_low",
        "interval_high",
    )
    intervals.write_parquet(predictions / "intervals_pilot_wc.parquet")

    pl.DataFrame(
        {
            "ward_id": WARD_IDS,
            "boundary_year": pl.Series([2020] * N, dtype=pl.Int16),
            "population": [_predicted(i) * 1.1 + 0.4 for i in range(N)],
        }
    ).write_parquet(interim / "ward_population_2022.parquet")
    population_sha = hashlib.sha256((interim / "ward_population_2022.parquet").read_bytes())
    hashes = {**HASHES, "population_sha256": population_sha.hexdigest()}
    estimates_sha = hashlib.sha256((predictions / "gbm_pilot_wc.parquet").read_bytes()).hexdigest()
    _write_json(
        predictions / "gbm_pilot_wc.meta.json",
        {"scheme": "pilot_wc", **hashes, "results": _results(["LightGBM", "B0b", "B1"])},
    )
    _write_json(
        predictions / "gbm_random_5fold.meta.json",
        {
            "scheme": "random_5fold",
            **hashes,
            "results": _results(["LightGBM", "B0b", "B1"], scale=0.7),
        },
    )
    _write_json(
        predictions / "baselines_pilot_wc.meta.json",
        {"scheme": "pilot_wc", **hashes, "results": _results(["B0b", "B1"])},
    )
    _write_json(
        predictions / "intervals_pilot_wc.meta.json",
        {
            "scheme": "pilot_wc",
            **hashes,
            "level": 0.9,
            "coverage_target": [0.88, 0.92],
            "estimates_sha256": estimates_sha,
            "coverage": _coverage(),
        },
    )

    _write_json(
        predictions / "municipal_pilot_wc.meta.json",
        {
            "scheme": "pilot_wc",
            **hashes,
            "level": 0.9,
            "estimates_sha256": estimates_sha,
            "intervals_sha256": hashlib.sha256(
                (predictions / "intervals_pilot_wc.parquet").read_bytes()
            ).hexdigest(),
            "median_abs_municipal_error": METRICS["median_abs_municipal_error"],
            # Kept in the meta file, never exported: the export copies counts only.
            "widths": [
                {"fold": f, "calibration_municipalities": 2, "width_log": 0.9} for f in range(3)
            ],
            "summary": _municipal_summary(),
        },
    )

    # The ward table here has a geometry column to prove the export never reads it.
    pl.DataFrame(
        {
            "ward_id": WARD_IDS,
            "boundary_year": pl.Series([2020] * N, dtype=pl.Int16),
            "ward_no": pl.Series([i % 4 + 1 for i in range(N)], dtype=pl.Int16),
            "muni_code": [f"M{i // 4}" for i in range(N)],
            "district_code": [f"D{i // 4}" for i in range(N)],
            "geometry": [b"SECRET-POLYGON-BYTES"] * N,
        }
    ).write_parquet(interim / "wards_2020.parquet")
    pl.DataFrame(
        {"muni_code": ["M0", "M1", "M2"], "muni_name": ["Alpha", "Beta", "Gamma"]}
    ).write_parquet(interim / "municipal_population_2022.parquet")
    return processed, interim


def _write(tmp_path: Path, inputs: tuple[Path, Path]) -> Path:
    return pilot.write_pilot(
        out_dir=tmp_path / "out",
        processed_dir=inputs[0],
        interim_dir=inputs[1],
        today=datetime.date(2026, 11, 20),
    )


def _all_files(out: Path) -> list[str]:
    return [p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()]


def _repoint_population(inputs: tuple[Path, Path]) -> None:
    """After a test rewrites the population file, make the stored runs name the new file."""
    digest = hashlib.sha256((inputs[1] / "ward_population_2022.parquet").read_bytes()).hexdigest()
    for name in (
        "gbm_pilot_wc",
        "gbm_random_5fold",
        "baselines_pilot_wc",
        "intervals_pilot_wc",
        "municipal_pilot_wc",
    ):
        meta = inputs[0] / "predictions" / f"{name}.meta.json"
        document = json.loads(meta.read_text(encoding="utf-8"))
        document["population_sha256"] = digest
        _write_json(meta, document)


def _load(out: Path, name: str) -> Any:
    return json.loads((out / name).read_text(encoding="utf-8"))


# Rounding ----------------------------------------------------------------------------------


def test_rounding_never_narrows_the_interval() -> None:
    assert pilot.round_interval(99.2, 100.4, 101.1) == (99, 100, 102)
    assert pilot.round_interval(99.0, 100.5, 101.0) == (99, 101, 101)
    low, estimate, high = pilot.round_interval(0.2, 0.6, 0.9)
    assert (low, estimate, high) == (0, 1, 1)
    assert low <= estimate <= high


@pytest.mark.parametrize(
    ("low", "estimate", "high"),
    [(5.0, 4.0, 6.0), (1.0, 7.0, 6.0), (-1.0, 0.0, 1.0), (1.0, float("nan"), 3.0)],
)
def test_bad_intervals_are_refused(low: float, estimate: float, high: float) -> None:
    with pytest.raises(pilot.ExportError):
        pilot.round_interval(low, estimate, high)


# The files ---------------------------------------------------------------------------------


def test_files_are_written_and_fit_their_schema(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out = _write(tmp_path, inputs)
    assert sorted(p.name for p in out.iterdir()) == [
        "manifest.json",
        "private",
        "results.json",
        "schema.json",
    ]
    assert [p.name for p in (out / "private").iterdir()] == ["ward_estimates.json"]
    assert sorted(_all_files(out)) == sorted(pilot.FILES)
    assert pilot.check_release(out) == []


def test_ward_records(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out = _write(tmp_path, inputs)
    document = _load(out, WARD)
    assert document["pilot"] is True
    assert document["estimate_year"] == 2022
    assert "2022" in document["title"]
    assert document["pilot_notice"].startswith("Pilot: Western Cape only, 406 wards")
    wards = document["wards"]
    assert [w["ward_code"] for w in wards] == WARD_IDS
    for i, ward in enumerate(wards):
        raw_low, raw_high = _predicted(i) * 0.4965853037914095, _predicted(i) * 2.0137527074704766
        assert ward["interval_low"] <= raw_low  # rounded down: never narrower
        assert ward["interval_high"] >= raw_high  # rounded up
        assert ward["interval_low"] <= ward["estimate"] <= ward["interval_high"]
        assert ward["kind"] == "model_estimate"
        assert ward["pilot"] is True
        assert ward["model_version"] == f"pilot-{config.VERSION}"
        assert ward["difference"] == ward["estimate"] - ward["statssa_figure"]
        assert ward["difference_pct"] == pytest.approx(ward["difference"] / ward["statssa_figure"])
    first = wards[0]
    assert first["municipality_name"] == "Alpha"
    assert first["district_code"] == "D0"
    assert first["ward_number"] == 1
    assert first["estimate"] == 1000
    assert first["statssa_figure"] == 1100  # 1100.4 rounded
    # The official figure and the estimate are named apart, never one unlabelled field.
    assert {"estimate", "statssa_figure"} <= set(first)
    assert "population" not in first


def test_no_geometry_anywhere(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out = _write(tmp_path, inputs)
    for path in (out / name for name in pilot.FILES):
        text = path.read_text(encoding="utf-8")
        assert "SECRET-POLYGON-BYTES" not in text
        assert "coordinates" not in text.lower()
        if path.name != "schema.json":  # the schema's description says "No geometry."
            assert "geometry" not in text.lower()
    ward = _load(out, "schema.json")["files"][WARD]["properties"]["wards"]
    assert "geometry" not in ward["items"]["properties"]


def test_results_tables(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    results = _load(_write(tmp_path, inputs), "results.json")
    assert results["pilot"] is True
    assert "2022" in results["title"]
    assert [r["method"] for r in results["baselines"]] == ["B0b", "B1"]
    assert [r["method"] for r in results["model"]] == ["LightGBM"]
    assert [r["method"] for r in results["model_beside_baselines"]] == ["LightGBM", "B0b", "B1"]
    random = {r["method"]: r for r in results["random_vs_spatial"]}
    assert random["LightGBM"]["pilot_wc_median_abs_pct_error"] == pytest.approx(0.3)
    assert random["LightGBM"]["random_5fold_median_abs_pct_error"] == pytest.approx(0.21)
    districts = results["coverage_by_district"]
    assert [r["district_code"] for r in districts] == ["D0", "D1", "D2", "All"]
    assert districts[-1]["fold"] is None
    assert results["interval_level"] == 0.9


def test_manifest_hashes_match_the_files(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out = _write(tmp_path, inputs)
    manifest = _load(out, "manifest.json")
    assert manifest["written"] == "2026-11-20"
    assert sorted(manifest["files"]) == ["results.json", "schema.json"]
    assert list(manifest["private_files"]) == [WARD]
    for name, digest in {**manifest["files"], **manifest["private_files"]}.items():
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest
    assert "wards_2020.parquet" in manifest["inputs"]
    assert "intervals_pilot_wc.parquet" in manifest["inputs"]
    population = inputs[1] / "ward_population_2022.parquet"
    assert (
        manifest["inputs"]["ward_population_2022.parquet"]
        == hashlib.sha256(population.read_bytes()).hexdigest()
    )


def test_output_is_reproducible(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    first = _write(tmp_path, inputs)
    before = {n: (first / n).read_bytes() for n in pilot.FILES}
    second = _write(tmp_path, inputs)
    assert {n: (second / n).read_bytes() for n in pilot.FILES} == before


# The schema checker ------------------------------------------------------------------------


def test_schema_catches_broken_files(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out = _write(tmp_path, inputs)
    schema = _load(out, "schema.json")["files"][WARD]
    document = _load(out, WARD)
    assert pilot.schema_errors(document, schema) == []

    def broken(change: dict[str, Any]) -> list[str]:
        copy = json.loads(json.dumps(document))
        copy["wards"][0].update(change)
        return pilot.schema_errors(copy, schema)

    assert broken({"ward_code": 10000000}) != []  # integer, not a string
    assert broken({"ward_code": "123"}) != []
    assert broken({"kind": "official"}) != []
    assert broken({"pilot": False}) != []
    assert broken({"estimate": 10.5}) != []
    assert broken({"estimate": -1}) != []
    assert broken({"geometry": "POLYGON"}) != []  # no extra fields
    copy = json.loads(json.dumps(document))
    del copy["wards"][0]["statssa_figure"]
    assert pilot.schema_errors(copy, schema) != []
    copy = json.loads(json.dumps(document))
    copy["title"] = "Population of the Western Cape"  # no 2022
    assert pilot.schema_errors(copy, schema) != []
    copy = json.loads(json.dumps(document))
    copy["wards"][0]["difference_pct"] = float("nan")
    assert pilot.schema_errors(copy, schema) != []


def test_schema_descriptions_say_2022() -> None:
    schema = pilot.build_schema()
    assert "2022" in schema["title"]
    assert "2022" in schema["files"][WARD]["properties"]["title"]["pattern"]
    assert (
        "2022"
        in schema["files"][WARD]["properties"]["wards"]["items"]["properties"]["estimate"][
            "description"
        ]
    )


# Refusals ----------------------------------------------------------------------------------


def test_stale_intervals_are_refused(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    meta = inputs[0] / "predictions" / "intervals_pilot_wc.meta.json"
    document = json.loads(meta.read_text(encoding="utf-8"))
    document["estimates_sha256"] = "0" * 64
    _write_json(meta, document)
    with pytest.raises(pilot.ExportError, match="other model predictions"):
        _write(tmp_path, inputs)
    assert not (tmp_path / "out").exists()


def test_runs_from_different_data_are_refused(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    meta = inputs[0] / "predictions" / "gbm_random_5fold.meta.json"
    document = json.loads(meta.read_text(encoding="utf-8"))
    document["features_sha256"] = "e" * 64
    _write_json(meta, document)
    with pytest.raises(pilot.ExportError, match="different data"):
        _write(tmp_path, inputs)


def test_missing_input_is_named(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    (inputs[1] / "wards_2020.parquet").unlink()
    with pytest.raises(pilot.ExportError, match=r"wards_2020\.parquet"):
        _write(tmp_path, inputs)


def test_ward_without_a_municipality_name_is_refused(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    pl.DataFrame({"muni_code": ["M0"], "muni_name": ["Alpha"]}).write_parquet(
        inputs[1] / "municipal_population_2022.parquet"
    )
    with pytest.raises(pilot.ExportError, match="muni_name"):
        _write(tmp_path, inputs)


def test_ward_without_a_stats_sa_figure_is_refused(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    pl.DataFrame(
        {
            "ward_id": WARD_IDS[:-1],
            "boundary_year": pl.Series([2020] * (N - 1), dtype=pl.Int16),
            "population": [1000.0] * (N - 1),
        }
    ).write_parquet(inputs[1] / "ward_population_2022.parquet")
    _repoint_population(inputs)
    with pytest.raises(pilot.ExportError, match="have no population"):
        _write(tmp_path, inputs)


def test_estimate_outside_its_interval_is_refused(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    path = inputs[0] / "predictions" / "intervals_pilot_wc.parquet"
    # Breaks the interval schema's own row check.
    pl.read_parquet(path).with_columns(pl.col("interval_low") * 10).write_parquet(path)
    with pytest.raises((pilot.ExportError, pandera.errors.SchemaError)):
        _write(tmp_path, inputs)


# The command -------------------------------------------------------------------------------


def test_export_command_writes_the_release(
    tmp_path: Path, inputs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "PROCESSED_DIR", inputs[0])
    monkeypatch.setattr(config, "INTERIM_DIR", inputs[1])
    result = runner.invoke(app, ["export", "--pilot"])
    assert result.exit_code == 0, result.output
    out = tmp_path / "data" / "release" / f"pilot-{config.VERSION}"
    assert pilot.check_release(out) == []
    assert "4 files" in result.output


def test_export_command_reports_a_missing_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "PROCESSED_DIR", tmp_path / "p")
    monkeypatch.setattr(config, "INTERIM_DIR", tmp_path / "i")
    result = runner.invoke(app, ["export", "--pilot"])
    assert result.exit_code == 2
    assert "export stopped" in result.output


# Boundary year (hard rule 5), hashes, private folder, stricter checks ------------------------


def test_every_record_carries_boundary_year_2020(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out = _write(tmp_path, inputs)
    assert {w["boundary_year"] for w in _load(out, WARD)["wards"]} == {2020}
    schema = _load(out, "schema.json")["files"][WARD]["properties"]["wards"]["items"]
    assert schema["properties"]["boundary_year"]["const"] == 2020
    document = _load(out, WARD)
    document["wards"][0]["boundary_year"] = 2016
    assert pilot.schema_errors(document, _load(out, "schema.json")["files"][WARD]) != []
    del document["wards"][0]["boundary_year"]
    assert pilot.schema_errors(document, _load(out, "schema.json")["files"][WARD]) != []


@pytest.mark.parametrize("file", ["ward_population_2022.parquet", "wards_2020.parquet"])
def test_a_ward_input_from_another_vintage_is_refused(
    tmp_path: Path, inputs: tuple[Path, Path], file: str
) -> None:
    path = inputs[1] / file
    frame = pl.read_parquet(path).with_columns(pl.lit(2016, dtype=pl.Int16).alias("boundary_year"))
    frame.write_parquet(path)
    _repoint_population(inputs)
    with pytest.raises(pilot.ExportError, match="boundary_year"):
        _write(tmp_path, inputs)


def test_a_changed_population_file_is_refused(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    path = inputs[1] / "ward_population_2022.parquet"
    pl.read_parquet(path).with_columns(pl.col("population") + 1).write_parquet(path)
    with pytest.raises(pilot.ExportError, match="not the file the stored runs"):
        _write(tmp_path, inputs)
    assert not (tmp_path / "out").exists()


def test_baselines_from_other_data_are_refused(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    meta = inputs[0] / "predictions" / "baselines_pilot_wc.meta.json"
    document = json.loads(meta.read_text(encoding="utf-8"))
    document["features_sha256"] = "e" * 64
    _write_json(meta, document)
    with pytest.raises(pilot.ExportError, match="different data"):
        _write(tmp_path, inputs)


def test_the_ward_table_is_listed_as_private(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out = _write(tmp_path, inputs)
    manifest = _load(out, "manifest.json")
    assert WARD not in manifest["files"]
    assert WARD in manifest["private_files"]
    # Everything outside private/ is safe to copy to a public folder.
    for path in out.iterdir():
        if path.is_file():
            assert WARD_IDS[0] not in path.read_text(encoding="utf-8")


def test_anchored_patterns_must_match_the_whole_string(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out = _write(tmp_path, inputs)
    schema = _load(out, "schema.json")["files"][WARD]
    document = _load(out, WARD)
    document["wards"][0]["ward_code"] = document["wards"][0]["ward_code"] + "\n"
    assert pilot.schema_errors(document, schema) != []


def test_empty_ward_list_and_empty_source_fail_the_schema(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out = _write(tmp_path, inputs)
    schema = _load(out, "schema.json")["files"][WARD]
    document = _load(out, WARD)
    assert pilot.schema_errors({**document, "wards": []}, schema) != []
    assert pilot.schema_errors({**document, "statssa_source": ""}, schema) != []


def test_schema_description_names_the_rules_it_does_not_check(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    description = _load(_write(tmp_path, inputs), "schema.json")["description"]
    assert "pandera" in description
    assert "not by check_release" in description


def test_a_value_json_cannot_hold_is_an_export_error() -> None:
    with pytest.raises(pilot.ExportError, match="cannot be written"):
        pilot._dump({"x": float("nan")})


# The municipal summary (decisions M23, W11) ------------------------------------------------


def test_municipal_summary_is_counts_only(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    results = _load(_write(tmp_path, inputs), "results.json")
    assert results["municipal_summary"] == {
        "municipalities": 6,
        "inside": 4,
        "below": 1,
        "above": 1,
        "coverage": pytest.approx(4 / 6),
        "median_width_pct": 2.0,
        "median_abs_municipal_error": 0.15,
        "interval_level": 0.9,
    }
    assert list(results["municipal_summary"]) == list(pilot.MUNICIPAL_SUMMARY_KEYS)
    assert all(
        isinstance(v, int | float) and not isinstance(v, bool)
        for v in results["municipal_summary"].values()
    )


def test_only_overall_municipal_counts_are_published(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    """The meta file holds per-district rows (D0 has 1 municipality); none is exported."""
    results = _load(_write(tmp_path, inputs), "results.json")
    municipal_keys = [k for k in results if "municipal" in k]
    assert municipal_keys == ["municipal_summary"]
    block = results["municipal_summary"]
    assert not any(isinstance(v, list | dict | str) for v in block.values())  # no rows, no codes
    assert "district_code" not in json.dumps(block)
    assert "fold" not in block
    assert "width_log" not in json.dumps(block)
    assert "municipal_coverage_by_district" not in json.dumps(pilot.build_schema())


def test_a_name_in_the_municipal_block_is_refused() -> None:
    good = {
        "municipalities": 25,
        "inside": 22,
        "below": 3,
        "above": 0,
        "coverage": 0.88,
        "median_width_pct": 4.69,
        "median_abs_municipal_error": 0.144,
        "interval_level": 0.9,
    }
    assert pilot.municipal_summary_block(good) == good
    with pytest.raises(pilot.ExportError, match="not a number"):
        pilot.municipal_summary_block({**good, "inside": "City of Cape Town"})
    with pytest.raises(pilot.ExportError, match="exactly"):
        pilot.municipal_summary_block({**good, "district_code": "CPT"})
    with pytest.raises(pilot.ExportError, match="exactly"):
        pilot.municipal_summary_block({k: v for k, v in good.items() if k != "above"})
    with pytest.raises(pilot.ExportError, match="add up"):
        pilot.municipal_summary_block({**good, "inside": 21})


@pytest.mark.parametrize(
    "change",
    [
        {"below": -1, "inside": 25 - 2},  # adds up, but a negative count
        {"inside": 22.0},  # a float where a whole count belongs
        {"municipalities": 25.0},
    ],
)
def test_municipal_counts_must_be_whole_and_not_negative(change: dict[str, Any]) -> None:
    good = {
        "municipalities": 25,
        "inside": 22,
        "below": 3,
        "above": 0,
        "coverage": 0.88,
        "median_width_pct": 4.69,
        "median_abs_municipal_error": 0.144,
        "interval_level": 0.9,
    }
    with pytest.raises(pilot.ExportError, match="whole count"):
        pilot.municipal_summary_block({**good, **change})


def test_the_written_files_are_checked_against_schema_json(
    tmp_path: Path, inputs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    checked: list[Path] = []
    real = pilot.check_release

    def spy(directory: Path) -> list[str]:
        checked.append(directory)
        return real(directory)

    monkeypatch.setattr(pilot, "check_release", spy)
    out = _write(tmp_path, inputs)
    assert checked == [out]


def test_a_written_file_that_breaks_schema_json_fails_loudly(
    tmp_path: Path, inputs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pilot, "check_release", lambda directory: ["results.json $: broken"])
    with pytest.raises(pilot.ExportError, match=r"written files break schema\.json"):
        _write(tmp_path, inputs)


def test_the_web_key_lists_match_the_schema() -> None:
    """prepare-data and parseResults allow exactly the schema's top-level keys (W11)."""
    import re

    web = Path(__file__).resolve().parents[2] / "web"
    files = pilot.build_schema()["files"]
    lib = (web / "scripts" / "prepare-data-lib.mjs").read_text(encoding="utf-8")
    for name in ("results.json", "manifest.json"):
        block = re.search(re.escape(f"'{name}': [") + r"(.*?)\]", lib, re.S)
        assert block is not None, name
        assert re.findall(r"'([a-z_]+)'", block.group(1)) == list(files[name]["properties"])
    results_ts = (web / "src" / "lib" / "results.ts").read_text(encoding="utf-8")
    block = re.search(r"RESULTS_KEYS = \[(.*?)\]", results_ts, re.S)
    assert block is not None
    assert re.findall(r"'([a-z_]+)'", block.group(1)) == list(files["results.json"]["properties"])


def test_a_name_in_the_stored_overall_row_is_refused(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    meta = inputs[0] / "predictions" / "municipal_pilot_wc.meta.json"
    document = json.loads(meta.read_text(encoding="utf-8"))
    document["summary"][-1]["below"] = "Alpha"
    _write_json(meta, document)
    with pytest.raises(pilot.ExportError, match="not a number"):
        _write(tmp_path, inputs)
    assert not (tmp_path / "out").exists()


def test_results_name_no_ward_or_municipality(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    import re

    out = _write(tmp_path, inputs)
    text = (out / "results.json").read_text(encoding="utf-8")
    results = json.loads(text)
    # No ward code: 8 digits standing alone (a long decimal fraction does not count).
    assert re.search(r"(?<![\d.])\d{8}(?![\d.])", text) is None
    assert re.search(r"WC0\d\d", text) is None  # no Western Cape local municipality code
    # District codes are allowed: they label the WARD coverage table (coverage_by_district).
    # On the real data CPT is both a district code there and the metro's municipality code,
    # so district codes are excluded from the municipality-code check on purpose.
    districts = {r["district_code"] for r in results["coverage_by_district"]}
    municipalities = pl.read_parquet(inputs[1] / "municipal_population_2022.parquet")
    for code, name in municipalities.iter_rows():
        if code not in districts:
            assert f'"{code}"' not in text
        assert name not in text
    assert "pattern" not in json.dumps(
        pilot.build_schema()["files"]["results.json"]["properties"]["municipal_summary"]
    )


def test_schema_refuses_a_named_municipality(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out = _write(tmp_path, inputs)
    schema = _load(out, "schema.json")["files"]["results.json"]
    document = _load(out, "results.json")
    assert pilot.schema_errors(document, schema) == []
    named = json.loads(json.dumps(document))
    named["municipal_summary"]["municipality_name"] = "Alpha"
    assert pilot.schema_errors(named, schema) != []
    named = json.loads(json.dumps(document))
    named["municipal_coverage_by_district"] = [{"district_code": "D2", "inside": 2}]
    assert pilot.schema_errors(named, schema) != []
    named = json.loads(json.dumps(document))
    named["municipal_summary"]["estimate"] = 1000
    assert pilot.schema_errors(named, schema) != []
    del document["municipal_summary"]
    assert pilot.schema_errors(document, schema) != []


def test_a_municipal_summary_from_other_intervals_is_refused(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    meta = inputs[0] / "predictions" / "municipal_pilot_wc.meta.json"
    document = json.loads(meta.read_text(encoding="utf-8"))
    document["intervals_sha256"] = "0" * 64
    _write_json(meta, document)
    with pytest.raises(pilot.ExportError, match="other intervals"):
        _write(tmp_path, inputs)
    assert not (tmp_path / "out").exists()


def test_a_municipal_error_that_disagrees_is_refused(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    meta = inputs[0] / "predictions" / "municipal_pilot_wc.meta.json"
    document = json.loads(meta.read_text(encoding="utf-8"))
    document["median_abs_municipal_error"] = 0.2
    _write_json(meta, document)
    with pytest.raises(pilot.ExportError, match="disagree on municipal error"):
        _write(tmp_path, inputs)


def test_a_missing_municipal_run_is_named(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    (inputs[0] / "predictions" / "municipal_pilot_wc.meta.json").unlink()
    with pytest.raises(pilot.ExportError, match="municipal_pilot_wc"):
        _write(tmp_path, inputs)


def test_the_manifest_lists_the_municipal_run(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    manifest = _load(_write(tmp_path, inputs), "manifest.json")
    meta = inputs[0] / "predictions" / "municipal_pilot_wc.meta.json"
    assert manifest["inputs"]["municipal_pilot_wc.meta.json"] == (
        hashlib.sha256(meta.read_bytes()).hexdigest()
    )


def test_export_without_pilot_exits_2() -> None:
    result = runner.invoke(app, ["export"])
    assert result.exit_code == 2
    assert "--pilot" in result.output


# The private map (task T5.4m, decision P11) -------------------------------------------------

MAP_FILE = "private/wards_wc_simplified.geojson"


def _wavy_square(i: int) -> bytes:
    """A 2 km square near Cape Town with a wobbly top edge, as WKB in lon/lat."""
    west, south = 18.4 + 0.03 * i, -33.95
    top = [(west + 0.02 * k / 40, south + 0.018 + 0.00001 * (k % 2)) for k in range(40, -1, -1)]
    ring = [(west, south), (west + 0.02, south), *top]
    return shapely.to_wkb(Polygon(ring))


def _real_geometry(interim: Path) -> None:
    path = interim / "wards_2020.parquet"
    wards = pl.read_parquet(path).drop("geometry")
    wards.with_columns(
        pl.Series("area_km2", [4.0] * N, dtype=pl.Float64),
        pl.Series("geometry", [_wavy_square(i) for i in range(N)], dtype=pl.Binary),
    ).write_parquet(path)


def test_the_default_export_writes_no_geometry_and_no_map_file(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    _real_geometry(inputs[1])
    out = _write(tmp_path, inputs)
    assert sorted(_all_files(out)) == sorted(pilot.FILES)
    assert not list(out.rglob("*.geojson"))
    for name in pilot.FILES:
        text = (out / name).read_text(encoding="utf-8").lower()
        assert "wards_wc_simplified" not in text
        assert "geojson" not in text
        assert "private-map" not in text


def test_export_command_without_the_flag_writes_no_map(
    tmp_path: Path, inputs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    _real_geometry(inputs[1])
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "PROCESSED_DIR", inputs[0])
    monkeypatch.setattr(config, "INTERIM_DIR", inputs[1])
    result = runner.invoke(app, ["export", "--pilot"])
    assert result.exit_code == 0, result.output
    out = tmp_path / "data" / "release" / f"pilot-{config.VERSION}"
    assert not (out / MAP_FILE).exists()
    assert not list(out.rglob("*.geojson"))


def test_the_flag_writes_the_map_only_under_private(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    _real_geometry(inputs[1])
    out = pilot.write_pilot(
        out_dir=tmp_path / "out",
        processed_dir=inputs[0],
        interim_dir=inputs[1],
        today=datetime.date(2026, 11, 23),
        with_private_map=True,
    )
    assert sorted(_all_files(out)) == sorted([*pilot.FILES, MAP_FILE])
    document = _load(out, MAP_FILE)
    assert [f["properties"]["ward_id"] for f in document["features"]] == WARD_IDS
    assert {f["properties"]["boundary_year"] for f in document["features"]} == {2020}
    # The public files and the manifest still say nothing about it.
    for name in pilot.PUBLIC_FILES:
        text = (out / name).read_text(encoding="utf-8").lower()
        assert "wards_wc_simplified" not in text
        assert "geojson" not in text
    assert pilot.check_release(out) == []


def test_the_flag_without_real_geometry_fails_loudly(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    # The fixture's ward file has no area_km2 column and junk bytes as geometry.
    with pytest.raises((pl.exceptions.PolarsError, pandera.errors.SchemaError, pilot.ExportError)):
        pilot.write_pilot(
            out_dir=tmp_path / "out",
            processed_dir=inputs[0],
            interim_dir=inputs[1],
            today=datetime.date(2026, 11, 23),
            with_private_map=True,
        )


def test_a_plain_export_deletes_a_map_file_left_by_an_earlier_flagged_run(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    _real_geometry(inputs[1])
    out = pilot.write_pilot(
        out_dir=tmp_path / "out",
        processed_dir=inputs[0],
        interim_dir=inputs[1],
        today=datetime.date(2026, 11, 24),
        with_private_map=True,
    )
    assert (out / MAP_FILE).is_file()
    _write(tmp_path, inputs)
    assert not (out / MAP_FILE).exists()
    assert sorted(_all_files(out)) == sorted(pilot.FILES)


def test_importing_the_cli_and_the_export_loads_no_geometry_library() -> None:
    """Hard rule 4: GeoPandas and shapely load only inside ingest, never by importing the CLI."""
    code = (
        "import sys; import wardpop.cli, wardpop.export.pilot; "
        "bad = [m for m in ('geopandas', 'shapely') if m in sys.modules]; "
        "print(','.join(bad)); sys.exit(1 if bad else 0)"
    )
    run = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
    assert run.returncode == 0, f"loaded: {run.stdout} {run.stderr[-300:]}"


# The private residual layer (decisions P11, M25) ------------------------------------------

RESIDUAL_FILE = "private/ward_residuals.json"


def _residuals(processed: Path, ids: list[str]) -> None:
    folder = processed / "errors"
    folder.mkdir()
    pl.DataFrame(
        {
            "ward_id": ids,
            "boundary_year": pl.Series([2020] * len(ids), dtype=pl.Int16),
            "log_error": [0.01 * (i - 5) for i in range(len(ids))],
        }
    ).write_parquet(folder / "residuals_district_5fold.parquet")


def _flagged(tmp_path: Path, inputs: tuple[Path, Path]) -> Path:
    return pilot.write_pilot(
        out_dir=tmp_path / "out",
        processed_dir=inputs[0],
        interim_dir=inputs[1],
        today=datetime.date(2026, 12, 8),
        with_private_map=True,
    )


def test_the_flag_writes_the_residual_layer_under_private_outside_the_manifest(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    _real_geometry(inputs[1])
    _residuals(inputs[0], [*WARD_IDS, "20000001"])  # a ward outside the pilot is left out
    out = _flagged(tmp_path, inputs)
    assert sorted(_all_files(out)) == sorted([*pilot.FILES, MAP_FILE, RESIDUAL_FILE])
    document = _load(out, RESIDUAL_FILE)
    assert [w["ward_code"] for w in document["wards"]] == WARD_IDS
    assert document["wards"][0]["log_error"] == pytest.approx(-0.05)
    assert {k for w in document["wards"] for k in w} == {"ward_code", "boundary_year", "log_error"}
    assert "coordinates" not in json.dumps(document)
    for name in pilot.PUBLIC_FILES:
        text = (out / name).read_text(encoding="utf-8").lower()
        assert "ward_residuals" not in text
    assert pilot.check_release(out) == []


def test_the_flag_without_a_residual_file_writes_the_map_alone(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    _real_geometry(inputs[1])
    out = _flagged(tmp_path, inputs)
    assert sorted(_all_files(out)) == sorted([*pilot.FILES, MAP_FILE])


def test_a_residual_file_missing_a_pilot_ward_stops_the_export(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    _real_geometry(inputs[1])
    _residuals(inputs[0], WARD_IDS[:-1])
    with pytest.raises(pilot.ExportError, match="no log error"):
        _flagged(tmp_path, inputs)


def test_a_plain_export_deletes_a_residual_file_left_by_a_flagged_run(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    _real_geometry(inputs[1])
    _residuals(inputs[0], WARD_IDS)
    out = _flagged(tmp_path, inputs)
    assert (out / RESIDUAL_FILE).is_file()
    _write(tmp_path, inputs)
    assert not (out / RESIDUAL_FILE).exists()
    assert sorted(_all_files(out)) == sorted(pilot.FILES)


def test_the_default_export_carries_no_residuals(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    _real_geometry(inputs[1])
    _residuals(inputs[0], WARD_IDS)
    out = _write(tmp_path, inputs)
    assert sorted(_all_files(out)) == sorted(pilot.FILES)
    for name in pilot.FILES:
        assert "residual" not in (out / name).read_text(encoding="utf-8").lower()


# The pilot release stays as it is (decision P16, task G7) ----------------------------------

# SHA-256 of the pilot files this fixture gives, taken on main at 01da3a7 before the national
# export was added. A change here means the pilot export changed, which P16 rules out. The
# manifest is left out: it holds hashes of parquet inputs, whose bytes depend on the polars
# version.
PINNED_PILOT_FILES = {
    WARD: "b8fcb8cea66286a90caef9d859e1276420baf85f9ecdbbaaf76640d8ab676ff8",
    "results.json": "8074a2033e0d7079d63450a55ac33d2e6752dc7d0184ddf229475cabf23d6f58",
    # Also the schema.json hash in docs/review-notes/RP-redeploy.md (6e593883...fcf9).
    "schema.json": "6e5938834aa597bb0d5767c4a22f02bc40925ef40f0b08052b9ee8b0bc71fcf9",
}


def test_the_pilot_files_are_byte_for_byte_unchanged(
    tmp_path: Path, inputs: tuple[Path, Path]
) -> None:
    out = _write(tmp_path, inputs)
    found = {
        name: hashlib.sha256((out / name).read_bytes()).hexdigest() for name in PINNED_PILOT_FILES
    }
    assert found == PINNED_PILOT_FILES
