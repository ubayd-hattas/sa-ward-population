"""Pilot export tests on synthetic wards only. No real population or ward file is read."""

import datetime
import hashlib
import json
from pathlib import Path
from typing import Any

import pandera.errors
import polars as pl
import pytest
from typer.testing import CliRunner

from wardpop import config
from wardpop.cli import app
from wardpop.export import pilot

runner = CliRunner()
N = 12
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

    estimates_sha = hashlib.sha256((predictions / "gbm_pilot_wc.parquet").read_bytes()).hexdigest()
    _write_json(
        predictions / "gbm_pilot_wc.meta.json",
        {"scheme": "pilot_wc", **HASHES, "results": _results(["LightGBM", "B0b", "B1"])},
    )
    _write_json(
        predictions / "gbm_random_5fold.meta.json",
        {
            "scheme": "random_5fold",
            **HASHES,
            "results": _results(["LightGBM", "B0b", "B1"], scale=0.7),
        },
    )
    _write_json(
        predictions / "baselines_pilot_wc.meta.json",
        {"scheme": "pilot_wc", **HASHES, "results": _results(["B0b", "B1"])},
    )
    _write_json(
        predictions / "intervals_pilot_wc.meta.json",
        {
            "scheme": "pilot_wc",
            **HASHES,
            "level": 0.9,
            "coverage_target": [0.88, 0.92],
            "estimates_sha256": estimates_sha,
            "coverage": _coverage(),
        },
    )

    pl.DataFrame(
        {
            "ward_id": WARD_IDS,
            "population": [_predicted(i) * 1.1 + 0.4 for i in range(N)],
        }
    ).write_parquet(interim / "ward_population_2022.parquet")
    # The ward table here has a geometry column to prove the export never reads it.
    pl.DataFrame(
        {
            "ward_id": WARD_IDS,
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
    assert sorted(p.name for p in out.iterdir()) == sorted(pilot.FILES)
    assert pilot.check_release(out) == []


def test_ward_records(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out = _write(tmp_path, inputs)
    document = _load(out, "ward_estimates.json")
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
    for path in out.iterdir():
        text = path.read_text(encoding="utf-8")
        assert "SECRET-POLYGON-BYTES" not in text
        assert "coordinates" not in text.lower()
        if path.name != "schema.json":  # the schema's description says "No geometry."
            assert "geometry" not in text.lower()
    ward = _load(out, "schema.json")["files"]["ward_estimates.json"]["properties"]["wards"]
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
    assert sorted(manifest["files"]) == ["results.json", "schema.json", "ward_estimates.json"]
    for name, digest in manifest["files"].items():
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
    before = {p.name: p.read_bytes() for p in first.iterdir()}
    second = _write(tmp_path, inputs)
    assert {p.name: p.read_bytes() for p in second.iterdir()} == before


# The schema checker ------------------------------------------------------------------------


def test_schema_catches_broken_files(tmp_path: Path, inputs: tuple[Path, Path]) -> None:
    out = _write(tmp_path, inputs)
    schema = _load(out, "schema.json")["files"]["ward_estimates.json"]
    document = _load(out, "ward_estimates.json")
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
    assert "2022" in schema["files"]["ward_estimates.json"]["properties"]["title"]["pattern"]
    assert (
        "2022"
        in schema["files"]["ward_estimates.json"]["properties"]["wards"]["items"]["properties"][
            "estimate"
        ]["description"]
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
    pl.DataFrame({"ward_id": WARD_IDS[:-1], "population": [1000.0] * (N - 1)}).write_parquet(
        inputs[1] / "ward_population_2022.parquet"
    )
    with pytest.raises(pilot.ExportError, match="population"):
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


def test_export_without_pilot_is_not_built() -> None:
    result = runner.invoke(app, ["export"])
    assert result.exit_code == 0
    assert "--pilot" in result.output
