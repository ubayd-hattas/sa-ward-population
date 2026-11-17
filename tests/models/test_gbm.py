"""Pilot model tests on synthetic wards only. No real population is read here."""

import json
import os
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from wardpop import config, schemas
from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.models import gbm
from wardpop.models.tracking import log_run


def _table(n: int = 160, folds: int = 4, seed: int = 0) -> pl.DataFrame:
    """Synthetic wards with every allow-listed feature and a population that depends on them."""
    rng = np.random.default_rng(seed)
    data: dict[str, object] = {name: rng.uniform(1.0, 100.0, n) for name in MODEL_FEATURES}
    area = rng.uniform(1.0, 500.0, n)
    data["ward_area_km2"] = area
    count = rng.uniform(100.0, 20000.0, n)
    data["building_count"] = count
    density = 3.0 * count / area * rng.lognormal(0.0, 0.15, n)
    data["population"] = density * area
    data["ward_id"] = [f"1{i:07d}" for i in range(n)]
    data["fold"] = [i % folds for i in range(n)]
    data["muni_code"] = [f"M{i % 6}" for i in range(n)]
    return pl.DataFrame(data).with_columns(pl.col("fold").cast(pl.Int8))


@pytest.fixture(scope="module")
def table() -> pl.DataFrame:
    return _table()


@pytest.fixture(scope="module")
def predictions(table: pl.DataFrame) -> tuple[pl.DataFrame, list[str]]:
    return gbm.out_of_fold(table, "fold")


def test_every_ward_gets_one_out_of_fold_prediction(
    table: pl.DataFrame, predictions: tuple[pl.DataFrame, list[str]]
) -> None:
    out, _ = predictions
    assert out["ward_id"].to_list() == sorted(table["ward_id"].to_list())
    joined = out.join(table.select("ward_id", pl.col("fold").alias("true")), on="ward_id")
    assert (joined["fold"] == joined["true"]).all()
    assert (out["predicted"] > 0).all()


def test_the_boosters_saw_exactly_the_allow_list(
    predictions: tuple[pl.DataFrame, list[str]],
) -> None:
    _, used = predictions
    assert used == list(MODEL_FEATURES)


def test_extra_columns_never_reach_the_model(table: pl.DataFrame) -> None:
    # An ID-like or population-like column in the table must not change any prediction.
    noisy = table.with_columns(
        pl.col("population").alias("population_2011"), pl.lit(9.0).alias("province_code")
    )
    assert gbm.out_of_fold(noisy, "fold")[0].equals(gbm.out_of_fold(table, "fold")[0])


def test_same_input_same_predictions_whatever_the_row_order(table: pl.DataFrame) -> None:
    a, _ = gbm.out_of_fold(table, "fold")
    b, _ = gbm.out_of_fold(table.sample(fraction=1.0, shuffle=True, seed=3), "fold")
    assert a.equals(b)


@pytest.mark.parametrize("held_out", [0, 2])
def test_no_fold_learns_from_its_own_held_out_population(
    table: pl.DataFrame, held_out: int
) -> None:
    changed = table.with_columns(
        pl.when(pl.col("fold") == held_out)
        .then(pl.col("population") * 100)
        .otherwise(pl.col("population"))
    )
    before, _ = gbm.out_of_fold(table, "fold")
    after, _ = gbm.out_of_fold(changed, "fold")
    own_before = before.filter(pl.col("fold") == held_out)["predicted"].to_list()
    own_after = after.filter(pl.col("fold") == held_out)["predicted"].to_list()
    assert own_before == own_after
    other = before.filter(pl.col("fold") != held_out)["predicted"]
    assert other.to_list() != after.filter(pl.col("fold") != held_out)["predicted"].to_list()


def test_predict_refuses_rows_with_population(table: pl.DataFrame) -> None:
    booster = gbm.fit_fold(table.filter(pl.col("fold") != 0))
    with pytest.raises(gbm.ModelError, match="must not carry"):
        gbm.predict_fold(booster, table.filter(pl.col("fold") == 0))


def test_shuffle_moves_population_between_wards_and_keeps_the_set(table: pl.DataFrame) -> None:
    shuffled = gbm.shuffle_population(table)
    assert sorted(shuffled["population"].to_list()) == sorted(table["population"].to_list())
    original = dict(zip(table["ward_id"], table["population"], strict=True))
    moved = sum(
        original[w] != p for w, p in zip(shuffled["ward_id"], shuffled["population"], strict=True)
    )
    assert moved > 0.9 * table.height
    assert shuffled.equals(gbm.shuffle_population(table.reverse()))


def test_shuffled_check_passes_when_features_carry_no_shuffled_target(
    table: pl.DataFrame,
) -> None:
    check = gbm.shuffled_target_check(table, "fold")
    assert check["passes"] is True


def test_shuffled_check_fails_when_a_feature_leaks_the_target(table: pl.DataFrame) -> None:
    # Positive control: plant the shuffled population itself in a feature column.
    shuffled = gbm.shuffle_population(table)
    leak = dict(zip(shuffled["ward_id"], shuffled["population"], strict=True))
    leaky = table.with_columns(
        (
            pl.col("ward_id").replace_strict(leak, return_dtype=pl.Float64)
            / pl.col("ward_area_km2")
        ).alias("lights_sum")
    )
    check = gbm.shuffled_target_check(leaky, "fold")
    assert check["passes"] is False


def test_predictions_fit_the_schema(predictions: tuple[pl.DataFrame, list[str]]) -> None:
    out, _ = predictions
    framed = out.with_columns(
        pl.lit(2020, dtype=pl.Int16).alias("boundary_year"),
        pl.lit("pilot_wc").alias("scheme"),
        pl.lit("LightGBM").alias("model"),
    ).select("ward_id", "boundary_year", "scheme", "fold", "model", "predicted")
    schemas.MODEL_PREDICTIONS.validate(framed)


def test_stale_baselines_are_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config, "PROCESSED_DIR", tmp_path)
    out = tmp_path / "predictions"
    out.mkdir()
    pl.DataFrame({"ward_id": ["10101001"]}).write_parquet(out / "baselines_pilot_wc.parquet")
    (out / "baselines_pilot_wc.meta.json").write_text(
        json.dumps({"folds_content_sha256": "old"}), encoding="utf-8"
    )
    with pytest.raises(gbm.ModelError, match="other data"):
        gbm._baseline_predictions("pilot_wc", {"folds_content_sha256": "new"})


def test_tracking_logs_a_run_without_telemetry(tmp_path: Path) -> None:
    run_id = log_run(
        run_name="test",
        params={"num_leaves": 8},
        tags={"task": "test"},
        metrics={"median_abs_pct_error": 0.5},
        documents={"features_used": {"features": list(MODEL_FEATURES)}},
        directory=tmp_path / "mlruns",
    )
    assert len(run_id) == 32
    assert (tmp_path / "mlruns" / "mlflow.db").is_file()
    assert os.environ["MLFLOW_DISABLE_TELEMETRY"] == "true"
