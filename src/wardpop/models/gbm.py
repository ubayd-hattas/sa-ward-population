"""The buildings-only LightGBM model, Western Cape pilot (task T3.0, decisions M1, M2, M13).

Target: log population density, ln(population / ward area in km²) (M1). The model sees the
allow-listed features and nothing else (F7). Each fold's model is trained on the other folds
and predicts only its own held-out wards, so every prediction is out-of-fold (M2). The
settings are `config.PILOT_LGBM_PARAMS`, fixed in T2.2 before anything was scored, and are
not tuned here (M13). A predicted log density turns back into people as exp(prediction) times
ward area; with the L1 objective that is a median.

The shuffled-target check (review checklist A7) shuffles ward population across wards,
recomputes density from the shuffled population and the true area, and runs the same folds.
The model must not beat B0b on that shuffled target by more than 2 points of median error.
"""

import datetime
import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path

import lightgbm as lgb
import numpy as np
import polars as pl

from wardpop import config, schemas
from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.models import baselines
from wardpop.models.baselines import TARGET
from wardpop.validation.metrics import median_abs_pct_error

MODEL_NAME = "LightGBM"
# Fixed on 17 November 2026 before the check was first run on real data, and never changed
# after (P3). The shuffle uses SHA-256 order, like the folds, so anyone can reproduce it.
SHUFFLE_SEED = 2022
SHUFFLE_MARGIN = 0.02


class ModelError(ValueError):
    """The model cannot be trained or applied to these rows."""


def _matrix(rows: pl.DataFrame, features: Sequence[str] = MODEL_FEATURES) -> np.ndarray:
    """The given features in the given order. Empty values become NaN for LightGBM."""
    return rows.select(features).cast(pl.Float64).to_numpy()


def check_features(features: Sequence[str]) -> None:
    """Refuse a feature list that is empty, repeats a name or goes beyond the allow-list (F7).

    A shorter list is allowed: the T3.3 ablations train on the allow-list minus a group.
    """
    if not features:
        raise ModelError("no features to train on")
    if len(set(features)) != len(features):
        raise ModelError("a feature is listed twice")
    outside = [f for f in features if f not in MODEL_FEATURES]
    if outside:
        raise ModelError(f"not on the allow-list (F7): {', '.join(outside)}")


def fit_fold(
    train: pl.DataFrame,
    params: Mapping[str, object] = config.PILOT_LGBM_PARAMS,
    rounds: int = config.PILOT_LGBM_ROUNDS,
    features: Sequence[str] = MODEL_FEATURES,
) -> lgb.Booster:
    """Train on training rows: the features plus population, and ward area for the target.

    Ward area divides the population into a density whether or not it is also a feature.
    """
    check_features(features)
    if train.height == 0:
        raise ModelError("no training rows")
    rows = train.sort("ward_id")  # bagging depends on row order
    pop = rows[TARGET].to_numpy()
    area = rows["ward_area_km2"].to_numpy()
    if (pop <= 0).any() or (area <= 0).any():
        raise ModelError("population and ward area must be above 0 for a log density")
    data = lgb.Dataset(
        _matrix(rows, features), label=np.log(pop / area), feature_name=list(features)
    )
    return lgb.train(dict(params), data, num_boost_round=rounds)


def predict_fold(
    booster: lgb.Booster, rows: pl.DataFrame, features: Sequence[str] = MODEL_FEATURES
) -> list[float]:
    """People per held-out ward. Rows must not carry the population."""
    check_features(features)
    if TARGET in rows.columns:
        raise ModelError("held-out rows must not carry the population column")
    if booster.feature_name() != list(features):
        raise ModelError("the booster was trained on other features than the ones given")
    log_density = np.asarray(booster.predict(_matrix(rows, features)), dtype=float)
    area = rows["ward_area_km2"].to_numpy()
    return [math.exp(d) * a for d, a in zip(log_density.tolist(), area.tolist(), strict=True)]


def out_of_fold(
    table: pl.DataFrame,
    scheme: str,
    params: Mapping[str, object] = config.PILOT_LGBM_PARAMS,
    rounds: int = config.PILOT_LGBM_ROUNDS,
) -> tuple[pl.DataFrame, list[str]]:
    """Out-of-fold predictions and the feature list the boosters were trained on."""
    rows = table.drop_nulls(scheme)
    folds = sorted(rows[scheme].unique().to_list())
    if len(folds) < 2:
        raise ModelError(f"{scheme}: need at least two folds, found {len(folds)}")
    parts = []
    used: list[str] = []
    for fold in folds:
        train = rows.filter(pl.col(scheme) != fold).select("ward_id", TARGET, *MODEL_FEATURES)
        held_out = rows.filter(pl.col(scheme) == fold).sort("ward_id")
        booster = fit_fold(train, params, rounds)
        used = booster.feature_name()
        parts.append(
            pl.DataFrame(
                {
                    "ward_id": held_out["ward_id"],
                    "fold": held_out[scheme].cast(pl.Int8),
                    "predicted": predict_fold(booster, held_out.select(MODEL_FEATURES)),
                }
            )
        )
    return pl.concat(parts).sort("ward_id"), used


def _order(seed: int, ward_id: str) -> str:
    return hashlib.sha256(f"{seed}:{ward_id}".encode()).hexdigest()


def shuffle_population(table: pl.DataFrame, seed: int = SHUFFLE_SEED) -> pl.DataFrame:
    """Each ward gets another ward's population; areas and features stay where they are."""
    ordered = table.sort("ward_id")
    ids = ordered["ward_id"].to_list()
    by_hash = sorted(ids, key=lambda w: _order(seed, w))
    moved = dict(zip(by_hash, ordered[TARGET].to_list(), strict=True))
    return ordered.with_columns(
        pl.col("ward_id").replace_strict(moved, return_dtype=pl.Float64).alias(TARGET)
    )


def shuffled_target_check(table: pl.DataFrame, scheme: str) -> dict[str, float | bool]:
    """Model and B0b on the shuffled population, same folds (review checklist A7)."""
    shuffled = shuffle_population(table)
    truth = dict(zip(shuffled["ward_id"].to_list(), shuffled[TARGET].to_list(), strict=True))
    model, _ = out_of_fold(shuffled, scheme)
    floor = baselines.out_of_fold(shuffled, scheme, names=("B0b",))

    def error(predictions: pl.DataFrame) -> float:
        actual = [truth[w] for w in predictions["ward_id"].to_list()]
        return median_abs_pct_error(actual, predictions["predicted"].to_list())

    model_error, floor_error = error(model), error(floor)
    return {
        "model_median_abs_pct_error": model_error,
        "b0b_median_abs_pct_error": floor_error,
        "margin": SHUFFLE_MARGIN,
        "passes": model_error >= floor_error - SHUFFLE_MARGIN,
    }


# Running on the stored files ---------------------------------------------------------------


def _baseline_predictions(
    scheme: str, hashes: Mapping[str, str], *, national: bool
) -> pl.DataFrame:
    """The stored baseline predictions, only if they came from the same data and folds.

    `national` picks the national files or the pilot ones (`baselines.predictions_path`).
    """
    path = baselines.predictions_path(scheme, national=national)
    meta_path = path.with_suffix(".meta.json")
    if not path.is_file() or not meta_path.is_file():
        raise ModelError(f"no baselines for {scheme}: run `wardpop train --model baselines` first")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    stale = [key for key, value in hashes.items() if meta.get(key) != value]
    if stale:
        raise ModelError(
            f"baselines for {scheme} were run on other data ({', '.join(stale)}): rerun them"
        )
    return pl.read_parquet(path)


def data_hashes() -> dict[str, str]:
    """SHA-256 of the folds, features and population files a run reads."""
    from wardpop.validation.folds import fold_hashes, folds_path

    folds = fold_hashes(folds_path())
    return {
        "folds_file_sha256": folds.file_sha256,
        "folds_content_sha256": folds.content_sha256,
        "features_sha256": baselines._sha256(config.PROCESSED_DIR / "features.parquet"),
        "population_sha256": baselines._sha256(config.INTERIM_DIR / baselines.POPULATION_FILE),
    }


def run_model(scheme: str, track: bool = True) -> tuple[pl.DataFrame, dict[str, object], Path]:
    """Train out-of-fold, score beside the baselines, run the shuffled check, write and log."""
    table = baselines.load_table(scheme, columns=MODEL_FEATURES)
    if baselines.run_scope(table, scheme).national:
        raise ModelError(
            f"the pilot model trains on Western Cape wards only, but {scheme} here holds "
            "wards outside it (the national features table). For a national run use "
            "`uv run wardpop train --model national`"
        )
    hashes = data_hashes()
    stored = _baseline_predictions(
        scheme, {**hashes, "baselines_code_sha256": baselines.code_sha256()}, national=False
    )

    predictions, used = out_of_fold(table, scheme)
    if used != list(MODEL_FEATURES):
        raise ModelError("the model was trained on other features than the allow-list")
    validated: pl.DataFrame = schemas.MODEL_PREDICTIONS.validate(
        predictions.with_columns(
            pl.lit(2020, dtype=pl.Int16).alias("boundary_year"),
            pl.lit(scheme).alias("scheme"),
            pl.lit(MODEL_NAME).alias("model"),
        ).select("ward_id", "boundary_year", "scheme", "fold", "model", "predicted")
    )
    combined = pl.concat(
        [
            validated.select("ward_id", pl.col("model").alias("baseline"), "predicted"),
            stored.select("ward_id", "baseline", "predicted"),
        ]
    )
    results = baselines.score(table, combined, names=(MODEL_NAME, *baselines.BASELINES))
    check = shuffled_target_check(table, scheme)

    meta: dict[str, object] = {
        "written": datetime.date.today().isoformat(),
        "scheme": scheme,
        "wards": table.height,
        "lightgbm_version": lgb.__version__,
        "params": dict(config.PILOT_LGBM_PARAMS),
        "rounds": config.PILOT_LGBM_ROUNDS,
        "features_used": used,
        **hashes,
        "results": results.to_dicts(),
        "shuffled_target_check": check,
    }
    if track:
        model_row = results.filter(pl.col("baseline") == MODEL_NAME).row(0, named=True)
        from wardpop.models.tracking import log_run

        meta["mlflow_run_id"] = log_run(
            run_name=f"pilot-gbm-{scheme}",
            params={**dict(config.PILOT_LGBM_PARAMS), "rounds": config.PILOT_LGBM_ROUNDS},
            tags={"scheme": scheme, "task": "T3.0", **hashes},
            metrics={
                **{k: float(v) for k, v in model_row.items() if k != "baseline"},
                "shuffled_model_median_abs_pct_error": float(check["model_median_abs_pct_error"]),
                "shuffled_b0b_median_abs_pct_error": float(check["b0b_median_abs_pct_error"]),
            },
            documents={
                "features_used": {"features": used},
                "results": {"rows": results.to_dicts()},
            },
        )
    # Written only after tracking succeeded, so predictions and meta never disagree.
    out_dir = config.PROCESSED_DIR / "predictions"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"gbm_{scheme}.parquet"
    validated.write_parquet(path)
    path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return results, meta, path


def shuffled_check_line(check: Mapping[str, object]) -> str:
    """One sentence for results.md."""
    model = float(check["model_median_abs_pct_error"])  # type: ignore[arg-type]
    floor = float(check["b0b_median_abs_pct_error"])  # type: ignore[arg-type]
    verdict = "passes" if check["passes"] else "FAILS"
    return (
        f"Shuffled-target check {verdict}: on shuffled ward populations the model's median "
        f"error is {100 * model:.1f}% against {100 * floor:.1f}% for B0b on the same folds "
        f"(mark: the model may not be more than {100 * SHUFFLE_MARGIN:.0f} points lower)."
    )
