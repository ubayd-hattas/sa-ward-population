"""Pilot municipal interval tests on synthetic municipalities only. No real file is read.

Every ward in a municipality gets the same ratio between Stats SA's figure and the prediction,
so a municipality's log error is known exactly and the width and coverage can be worked out
by hand.
"""

import json
import math
from collections.abc import Callable
from pathlib import Path

import polars as pl
import pytest
from typer.testing import CliRunner

from wardpop import config, schemas
from wardpop.cli import app
from wardpop.models import conformal, municipal

MUNIS_PER_FOLD = (1, 5, 5, 5, 5, 5)  # fold 0 is one metro that is its own district
WARDS_PER_MUNI = 3
Error = Callable[[int, int], float]  # (fold, municipality index in fold) -> log error


def _muni(fold: int, j: int) -> str:
    return "CPT" if fold == 0 else f"WC0{fold}{j}"


def _default_error(fold: int, j: int) -> float:
    return 0.03 * (fold * 5 + j + 1)  # distinct for every municipality


def _build(
    estimate_error: Error = _default_error,
    calibration_error: Error = _default_error,
    wards_per_muni: int = WARDS_PER_MUNI,
) -> dict[str, pl.DataFrame]:
    """Wards, population, out-of-fold estimates and inner calibration rows.

    Stats SA's figure is prediction x exp(error) in every ward of a municipality, so the summed
    figure is the summed prediction x exp(error) too.
    """
    ward_rows, est_rows = [], []
    index = 0
    for fold, count in enumerate(MUNIS_PER_FOLD):
        for j in range(count):
            for w in range(wards_per_muni):
                ward_id = f"1{index:07d}"
                index += 1
                population = 1000.0 + 97.0 * index + 13.0 * w
                ward_rows.append(
                    {
                        "ward_id": ward_id,
                        "boundary_year": 2020,
                        "muni_code": _muni(fold, j),
                        "district_code": "CPT" if fold == 0 else f"DC{fold}",
                        "population": population,
                        "fold": fold,
                        "j": j,
                    }
                )
                est_rows.append(
                    {
                        "ward_id": ward_id,
                        "fold": fold,
                        "predicted": population / math.exp(estimate_error(fold, j)),
                    }
                )
    wards = pl.DataFrame(ward_rows).with_columns(pl.col("boundary_year").cast(pl.Int16))
    cal_rows = []
    for r in ward_rows:
        for held_out in range(len(MUNIS_PER_FOLD)):
            if held_out == r["fold"]:
                continue
            predicted = r["population"] / math.exp(calibration_error(r["fold"], r["j"]))
            cal_rows.append(
                {
                    "ward_id": r["ward_id"],
                    "boundary_year": 2020,
                    "scheme": "pilot_wc",
                    "fold": r["fold"],
                    "calibrates_fold": held_out,
                    "predicted": predicted,
                    "score": abs(math.log(r["population"]) - math.log(predicted)),
                }
            )
    calibration = pl.DataFrame(cal_rows).with_columns(
        pl.col("boundary_year").cast(pl.Int16),
        pl.col("fold").cast(pl.Int8),
        pl.col("calibrates_fold").cast(pl.Int8),
    )
    estimates = pl.DataFrame(est_rows).with_columns(pl.col("fold").cast(pl.Int8))
    return {
        "wards": wards.select("ward_id", "boundary_year", "muni_code", "district_code"),
        "population": wards.select("ward_id", "boundary_year", "population"),
        "estimates": estimates,
        "calibration": schemas.CALIBRATION_SCORES.validate(calibration),
    }


def _run(data: dict[str, pl.DataFrame]) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    widths, scores = municipal.calibration_widths(
        data["calibration"], data["wards"], data["population"]
    )
    table = municipal.municipal_intervals(
        data["estimates"], data["wards"], data["population"], widths
    )
    return widths, scores, table


# The rank rule and the calibration set -----------------------------------------------------


def test_width_is_the_kth_smallest_municipal_score() -> None:
    widths, _, _ = _run(_build())
    total = sum(MUNIS_PER_FOLD)
    for row in widths.iter_rows(named=True):
        fold = row["fold"]
        outside = [
            _default_error(f, j)
            for f, count in enumerate(MUNIS_PER_FOLD)
            if f != fold
            for j in range(count)
        ]
        n = len(outside)
        assert n == total - MUNIS_PER_FOLD[fold] == row["calibration_municipalities"]
        k = math.ceil((n + 1) * 0.9)
        assert k == conformal.conformal_rank(n)
        assert row["width_log"] == pytest.approx(sorted(outside)[k - 1], abs=1e-12)
    # Fold 0 (one municipality) is set by the other 25: k = ceil(26 x 0.9) = 24.
    assert conformal.conformal_rank(25) == 24
    # Each other fold by 21: k = ceil(22 x 0.9) = 20, so the widest score is not the width.
    assert conformal.conformal_rank(21) == 20


def test_no_calibration_municipality_comes_from_the_held_out_district() -> None:
    _, scores, _ = _run(_build())
    assert scores.filter(pl.col("fold") == pl.col("calibrates_fold")).height == 0
    for fold, count in enumerate(MUNIS_PER_FOLD):
        own = {_muni(fold, j) for j in range(count)}
        used = set(scores.filter(pl.col("calibrates_fold") == fold)["muni_code"])
        assert not own & used
        assert len(used) == sum(MUNIS_PER_FOLD) - count  # every other municipality, once


def test_a_held_out_municipality_in_its_own_calibration_is_refused() -> None:
    data = _build()
    # A ward of fold 1 relabelled as calibrating fold 1 (the schema would refuse it; the
    # municipal code must refuse it too).
    bad = data["calibration"].with_columns(
        pl.when((pl.col("fold") == 1) & (pl.col("calibrates_fold") == 2))
        .then(pl.lit(1, dtype=pl.Int8))
        .otherwise(pl.col("calibrates_fold"))
        .alias("calibrates_fold")
    )
    with pytest.raises(municipal.MunicipalError, match="own municipalities"):
        municipal.calibration_widths(bad, data["wards"], data["population"])


# Estimates and rounding --------------------------------------------------------------------


def test_estimate_is_the_sum_of_out_of_fold_ward_predictions() -> None:
    data = _build()
    _, _, table = _run(data)
    sums = (
        data["estimates"]
        .join(data["wards"], on="ward_id")
        .group_by("muni_code")
        .agg(pl.col("predicted").sum())
    )
    expected = dict(zip(sums["muni_code"], sums["predicted"], strict=True))
    assert table.height == sum(MUNIS_PER_FOLD)
    for r in table.iter_rows(named=True):
        assert r["predicted"] == pytest.approx(expected[r["muni_code"]], rel=1e-12)
        assert r["estimate"] == math.floor(r["predicted"] + 0.5)
        assert r["wards"] == WARDS_PER_MUNI


def test_rounding_never_narrows_the_interval() -> None:
    _, _, table = _run(_build())
    for r in table.iter_rows(named=True):
        factor = math.exp(r["width_log"])
        assert r["interval_low"] <= r["predicted"] / factor
        assert r["interval_high"] >= r["predicted"] * factor
        assert r["interval_low"] <= r["estimate"] <= r["interval_high"]


# Refusals ----------------------------------------------------------------------------------


def test_a_missing_ward_is_refused() -> None:
    data = _build()
    dropped = data["estimates"]["ward_id"][4]
    with pytest.raises(municipal.MunicipalError, match="missing wards"):
        municipal.municipal_intervals(
            data["estimates"].filter(pl.col("ward_id") != dropped),
            data["wards"],
            data["population"],
            _run(data)[0],
        )
    with pytest.raises(municipal.MunicipalError, match="missing wards"):
        municipal.calibration_widths(
            data["calibration"].filter(
                ~((pl.col("ward_id") == dropped) & (pl.col("calibrates_fold") == 3))
            ),
            data["wards"],
            data["population"],
        )


def test_a_municipality_with_fewer_than_two_wards_is_refused() -> None:
    data = _build(wards_per_muni=1)
    with pytest.raises(municipal.MunicipalError, match="fewer than 2 wards"):
        municipal.calibration_widths(data["calibration"], data["wards"], data["population"])


def test_a_ward_without_a_stats_sa_figure_is_refused() -> None:
    data = _build()
    population = data["population"].slice(1)
    with pytest.raises(municipal.MunicipalError, match="population"):
        municipal.calibration_widths(data["calibration"], data["wards"], population)


# Coverage known in advance -----------------------------------------------------------------


def test_coverage_when_every_municipality_errs_alike_is_complete() -> None:
    """Same log error everywhere: every width equals it and every total sits inside."""
    data = _build(estimate_error=lambda f, j: 0.2, calibration_error=lambda f, j: 0.2)
    widths, _, table = _run(data)
    assert widths["width_log"].to_list() == pytest.approx([0.2] * len(MUNIS_PER_FOLD))
    summary = municipal.summary_table(table, widths)
    overall = summary.filter(pl.col("district_code") == "All").row(0, named=True)
    assert overall["inside"] == overall["municipalities"] == sum(MUNIS_PER_FOLD)
    assert overall["coverage"] == 1.0
    assert overall["median_width_pct"] == pytest.approx(math.exp(0.2) - math.exp(-0.2), rel=1e-3)


def test_a_shifted_district_is_not_covered_and_runs_low() -> None:
    """Fold 2's estimates are e^1 too low; every width is 0.1, so all 5 of its are above."""

    def estimate(fold: int, j: int) -> float:
        return 1.0 if fold == 2 else 0.05

    data = _build(estimate_error=estimate, calibration_error=lambda f, j: 0.02 * (j + 1))
    widths, _, table = _run(data)
    # Scores 0.02 to 0.10, five or six of each; k = 24 of 25 and 20 of 21 both land on 0.10.
    assert widths["width_log"].to_list() == pytest.approx([0.1] * len(MUNIS_PER_FOLD))
    summary = municipal.summary_table(table, widths)
    rows = {r["district_code"]: r for r in summary.iter_rows(named=True)}
    assert rows["DC2"]["above"] == 5
    assert rows["DC2"]["inside"] == 0
    assert rows["DC2"]["below"] == 0
    # Every other municipality errs by 0.05 against a width of 0.1: inside.
    assert rows["All"]["inside"] == sum(MUNIS_PER_FOLD) - 5
    assert rows["All"]["coverage"] == pytest.approx(21 / 26)
    assert rows["CPT"]["municipalities"] == 1
    assert rows["CPT"]["calibration_municipalities"] == 25


def test_summary_names_no_municipality() -> None:
    widths, _, table = _run(_build())
    summary = municipal.summary_table(table, widths)
    text = json.dumps(summary.to_dicts()) + municipal.summary_markdown(summary, 0.144)
    assert "WC0" not in text
    assert "muni_code" not in text


def test_markdown_gives_the_whole_province_only() -> None:
    """Public copy (W9): overall counts only, no district row (decision W11)."""
    widths, _, table = _run(_build())
    summary = municipal.summary_table(table, widths)
    text = municipal.summary_markdown(summary, 0.144)
    for district in ("CPT", "DC1", "DC2", "DC3", "DC4", "DC5", "All"):
        assert f"| {district} |" not in text
    assert "District" not in text
    overall = summary.filter(pl.col("district_code") == "All").row(0, named=True)
    assert f"| 26 | {overall['inside']} | {overall['below']} | {overall['above']} |" in text
    assert "Results are given for the whole province only" in text
    assert "Cape Town" not in text


# Stored widths -----------------------------------------------------------------------------


def _ward_intervals(data: dict[str, pl.DataFrame]) -> pl.DataFrame:
    """Ward intervals as T4.0 would store them, from the calibration file."""
    widths = {
        fold: conformal.conformal_quantile(
            data["calibration"].filter(pl.col("calibrates_fold") == fold)["score"].to_list()
        )
        for fold in range(len(MUNIS_PER_FOLD))
    }
    return data["estimates"].with_columns(
        pl.col("fold").replace_strict(widths, return_dtype=pl.Float64).alias("width_log")
    )


def test_the_stored_ward_widths_are_reproduced() -> None:
    data = _build()
    intervals = _ward_intervals(data)
    municipal.check_stored_widths(data["calibration"], intervals, data["population"])
    changed = intervals.with_columns(
        pl.when(pl.col("fold") == 3)
        .then(pl.col("width_log") + 1e-6)
        .otherwise(pl.col("width_log"))
        .alias("width_log")
    )
    with pytest.raises(municipal.MunicipalError, match="stored ward width"):
        municipal.check_stored_widths(data["calibration"], changed, data["population"])
    other = data["population"].with_columns(pl.col("population") * 1.01)
    with pytest.raises(municipal.MunicipalError, match="another population file"):
        municipal.check_stored_widths(data["calibration"], intervals, other)


# The command, on synthetic files -----------------------------------------------------------


def _sha(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def stored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The files `train --model municipal` reads, written from the synthetic pilot."""
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "PROCESSED_DIR", tmp_path / "data" / "processed")
    monkeypatch.setattr(config, "INTERIM_DIR", tmp_path / "data" / "interim")
    data = _build()
    predictions = config.PROCESSED_DIR / "predictions"
    predictions.mkdir(parents=True)
    config.INTERIM_DIR.mkdir(parents=True)
    n = data["estimates"].height
    estimates = data["estimates"].with_columns(
        pl.Series("boundary_year", [2020] * n, dtype=pl.Int16),
        pl.lit("pilot_wc").alias("scheme"),
        pl.lit("LightGBM").alias("model"),
    )
    estimates.select(*schemas.MODEL_PREDICTIONS.columns).write_parquet(
        predictions / "gbm_pilot_wc.parquet"
    )
    intervals = (
        _ward_intervals(data)
        .join(estimates.select("ward_id", "boundary_year", "scheme", "model"), on="ward_id")
        .with_columns(
            pl.lit(0.9).alias("level"),
            (pl.col("predicted") * (-pl.col("width_log")).exp()).alias("interval_low"),
            (pl.col("predicted") * pl.col("width_log").exp()).alias("interval_high"),
        )
        .select(*schemas.MODEL_INTERVALS.columns)
    )
    intervals.write_parquet(predictions / "intervals_pilot_wc.parquet")
    data["calibration"].write_parquet(predictions / "intervals_pilot_wc_calibration.parquet")
    data["population"].write_parquet(config.INTERIM_DIR / "ward_population_2022.parquet")
    data["wards"].with_columns(pl.lit(b"SECRET-POLYGON-BYTES").alias("geometry")).write_parquet(
        config.INTERIM_DIR / "wards_2020.parquet"
    )
    _, _, table = _run(data)
    hashes = {
        "folds_file_sha256": "a" * 64,
        "folds_content_sha256": "b" * 64,
        "features_sha256": "c" * 64,
        "population_sha256": _sha(config.INTERIM_DIR / "ward_population_2022.parquet"),
    }
    (predictions / "intervals_pilot_wc.meta.json").write_text(
        json.dumps({**hashes, "estimates_sha256": _sha(predictions / "gbm_pilot_wc.parquet")}),
        encoding="utf-8",
    )
    (predictions / "gbm_pilot_wc.meta.json").write_text(
        json.dumps(
            {
                **hashes,
                "results": [
                    {
                        "baseline": "LightGBM",
                        "median_abs_municipal_error": municipal.median_abs_error(table),
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return predictions


def test_train_municipal_writes_the_table_and_meta(stored: Path) -> None:
    result = CliRunner().invoke(
        app, ["train", "--model", "municipal", "--no-write-results", "--no-track"]
    )
    assert result.exit_code == 0, result.output
    table = schemas.MUNICIPAL_INTERVALS.validate(
        pl.read_parquet(stored / "municipal_pilot_wc.parquet")
    )
    assert table.height == sum(MUNIS_PER_FOLD)
    meta = json.loads((stored / "municipal_pilot_wc.meta.json").read_text(encoding="utf-8"))
    for name, file in (
        ("calibration_sha256", "intervals_pilot_wc_calibration.parquet"),
        ("estimates_sha256", "gbm_pilot_wc.parquet"),
    ):
        assert meta[name] == _sha(stored / file)
    assert meta["population_sha256"] == _sha(config.INTERIM_DIR / "ward_population_2022.parquet")
    assert meta["municipalities"] == 26
    assert meta["summary"][-1]["district_code"] == "All"
    assert "WC0" not in json.dumps(meta["summary"])
    assert "SECRET-POLYGON-BYTES" not in result.output
    assert "inside the 90% interval" in result.output


def test_train_municipal_refuses_changed_ward_widths(stored: Path) -> None:
    path = stored / "intervals_pilot_wc.parquet"
    pl.read_parquet(path).with_columns(pl.col("width_log") * 1.5).with_columns(
        (pl.col("predicted") * (-pl.col("width_log")).exp()).alias("interval_low"),
        (pl.col("predicted") * pl.col("width_log").exp()).alias("interval_high"),
    ).write_parquet(path)
    result = CliRunner().invoke(
        app, ["train", "--model", "municipal", "--no-write-results", "--no-track"]
    )
    assert result.exit_code == 2
    assert "stored ward width" in result.output
    assert not (stored / "municipal_pilot_wc.parquet").exists()


def test_train_municipal_refuses_a_changed_population_file(stored: Path) -> None:
    path = config.INTERIM_DIR / "ward_population_2022.parquet"
    pl.read_parquet(path).with_columns(pl.col("population") + 1).write_parquet(path)
    result = CliRunner().invoke(
        app, ["train", "--model", "municipal", "--no-write-results", "--no-track"]
    )
    assert result.exit_code == 2
    assert "not the file the intervals used" in result.output
