"""Pilot prediction intervals: grouped split-conformal in log space (task T4.0, M12, M22).

An interval here is a range around a ward's estimate, from estimate / f to estimate x f, that
is meant to contain Stats SA's figure for about 9 wards in 10. Each held-out Western Cape
district D gets one factor f = exp(q_D), found like this:

1. Take the other five districts. For each of them, E, train the pilot model on the remaining
   four (neither D nor E) and predict E's wards. No model here has seen D, and no model has
   seen the ward it predicts.
2. Each of those wards gives a score: how far the prediction was from Stats SA's figure on the
   log scale, |ln(actual) - ln(predicted)|. Log density error equals log population error,
   because the ward area cancels.
3. q_D is the k-th smallest of the n pooled scores, with k = ceil((n + 1) x 0.9). Each ward
   counts once, whatever its district's size. This is the split-conformal rank rule.
4. Every ward in D gets estimate x exp(-q_D) to estimate x exp(q_D). The estimate is T3.0's
   out-of-fold prediction for that ward, from a model trained on all five other districts.

T3.0's own out-of-fold residuals are not used. There, the model that predicted district E was
trained on D, so a width built from those residuals would rest on models that saw the district
it covers (decision M12, review checklist C1).

The rank rule gives at least 90% coverage when the calibration and covered wards are
exchangeable (drawn alike, in any order) and scored by the same model. Neither holds exactly
here. Districts are not exchangeable (decision M11): a held-out district can differ from all
five that calibrate it, so coverage is measured on held-out districts and reported as
measured. And the inner models train on four districts while the estimate's model trains on
five, so the calibration scores come from slightly weaker models, which errs wide.
"""

import datetime
import json
import math
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import lightgbm as lgb
import polars as pl

from wardpop import config, schemas
from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.models import baselines, gbm
from wardpop.models.baselines import TARGET
from wardpop.validation.metrics import log_errors

# Fixed on 18 November 2026 in task T4.0, before the first real run, and never changed after
# (P3, decision M22). The target applies to coverage over all pilot wards (decision M11).
LEVEL = 0.90
COVERAGE_TARGET = (0.88, 0.92)
SCHEME = "pilot_wc"  # Western Cape pilot only; T4.1 replaces these intervals (M12)
# So a (n + 1) x level that is whole in exact arithmetic stays whole: 100 x 0.55 comes out as
# 55.00000000000001. At 0.9 this never happens below n = 2,000; it guards other levels.
_RANK_SLACK = 1e-9

Predictor = Callable[[pl.DataFrame], list[float]]
Fitter = Callable[[pl.DataFrame], Predictor]


class ConformalError(ValueError):
    """Intervals cannot be computed for these rows."""


def conformal_rank(n: int, level: float = LEVEL) -> int:
    """Which of n sorted scores is the width: k = ceil((n + 1) x level), counted from 1."""
    if not 0 < level < 1:
        raise ConformalError(f"level must be between 0 and 1, got {level}")
    if n < 1:
        raise ConformalError("no calibration scores")
    k = math.ceil((n + 1) * level - _RANK_SLACK)
    if k > n:
        raise ConformalError(
            f"{n} calibration scores are too few for a finite {100 * level:.0f}% interval"
        )
    return k


def conformal_quantile(scores: Sequence[float], level: float = LEVEL) -> float:
    """The k-th smallest score, k from `conformal_rank`."""
    values = sorted(scores)
    for value in values:
        if not (math.isfinite(value) and value >= 0):
            raise ConformalError(f"scores must be finite and at least 0, got {value}")
    return values[conformal_rank(len(values), level) - 1]


def log_scores(actual: Sequence[float], predicted: Sequence[float]) -> list[float]:
    """|ln(actual) - ln(predicted)| per ward."""
    return [abs(e) for e in log_errors(actual, predicted)]


def gbm_fitter(train: pl.DataFrame) -> Predictor:
    """The pilot model with `config.PILOT_LGBM_PARAMS`, unchanged (M13)."""
    booster = gbm.fit_fold(train)

    def predict(rows: pl.DataFrame) -> list[float]:
        return gbm.predict_fold(booster, rows)

    return predict


def _folds(rows: pl.DataFrame, scheme: str) -> list[int]:
    folds: list[int] = sorted(rows[scheme].unique().to_list())
    if len(folds) < 3:
        raise ConformalError(f"{scheme}: need at least three folds, found {len(folds)}")
    return folds


def calibration_scores(
    table: pl.DataFrame, scheme: str, held_out: int, fit: Fitter = gbm_fitter
) -> pl.DataFrame:
    """The scores that set fold `held_out`'s width: inner leave-one-fold-out over the others.

    For each other fold E, a model trained on every fold except `held_out` and E predicts E.
    """
    rows = table.drop_nulls(scheme)
    folds = _folds(rows, scheme)
    if held_out not in folds:
        raise ConformalError(f"{scheme}: no fold {held_out}")
    parts = []
    for inner in (f for f in folds if f != held_out):
        train = rows.filter(~pl.col(scheme).is_in([held_out, inner])).select(
            "ward_id", TARGET, *MODEL_FEATURES
        )
        target = rows.filter(pl.col(scheme) == inner).sort("ward_id")
        predicted = fit(train)(target.select(MODEL_FEATURES))
        parts.append(
            pl.DataFrame(
                {
                    "ward_id": target["ward_id"],
                    "fold": target[scheme].cast(pl.Int8),
                    "calibrates_fold": pl.Series([held_out] * target.height, dtype=pl.Int8),
                    "predicted": pl.Series(predicted, dtype=pl.Float64),
                    "score": log_scores(target[TARGET].to_list(), predicted),
                }
            )
        )
    return pl.concat(parts).sort("ward_id")


def calibrate(
    table: pl.DataFrame, scheme: str, level: float = LEVEL, fit: Fitter = gbm_fitter
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """One width per fold (`fold`, `calibration_wards`, `width_log`) and the scores behind them."""
    rows = table.drop_nulls(scheme)
    widths = []
    scores = []
    for fold in _folds(rows, scheme):
        part = calibration_scores(rows, scheme, fold, fit)
        widths.append(
            {
                "fold": fold,
                "calibration_wards": part.height,
                "width_log": conformal_quantile(part["score"].to_list(), level),
            }
        )
        scores.append(part)
    frame = pl.DataFrame(
        widths, schema={"fold": pl.Int8, "calibration_wards": pl.Int64, "width_log": pl.Float64}
    )
    return frame, pl.concat(scores).sort("calibrates_fold", "ward_id")


def attach_intervals(estimates: pl.DataFrame, widths: pl.DataFrame) -> pl.DataFrame:
    """Add `width_log`, `interval_low` and `interval_high` to `ward_id`, `fold`, `predicted`."""
    joined = estimates.join(
        widths.select("fold", "width_log"),
        on="fold",
        how="left",
        validate="m:1",
        maintain_order="left",
    )
    if joined["width_log"].null_count():
        raise ConformalError(f"{joined['width_log'].null_count()} wards have no width")
    return joined.with_columns(
        (pl.col("predicted") * (-pl.col("width_log")).exp()).alias("interval_low"),
        (pl.col("predicted") * pl.col("width_log").exp()).alias("interval_high"),
    )


COVERAGE_COLUMNS = {
    "district_code": pl.String,
    "fold": pl.Int8,
    "wards": pl.Int64,
    "calibration_wards": pl.Int64,
    "width_log": pl.Float64,
    "coverage": pl.Float64,
    "below": pl.Int64,
    "above": pl.Int64,
    "median_width_pct": pl.Float64,
}


def coverage_table(
    intervals: pl.DataFrame,
    actual: pl.DataFrame,
    widths: pl.DataFrame,
    districts: pl.DataFrame,
) -> pl.DataFrame:
    """Coverage per fold and over all wards, from the intervals and Stats SA's figures.

    A ward is covered when low <= actual <= high. `below` counts wards whose figure is under
    the interval, `above` those over it. Width is (high - low) / estimate. The last row,
    district "All", has no fold, calibration count or single width.
    """
    joined = intervals.join(
        actual.select("ward_id", TARGET), on="ward_id", how="left", validate="1:1"
    ).join(districts.select("ward_id", "district_code"), on="ward_id", how="left", validate="1:1")
    for column in (TARGET, "district_code"):
        if joined[column].null_count():
            raise ConformalError(f"{joined[column].null_count()} interval wards have no {column}")
    joined = joined.with_columns(
        (pl.col(TARGET) < pl.col("interval_low")).alias("is_below"),
        (pl.col(TARGET) > pl.col("interval_high")).alias("is_above"),
        ((pl.col("interval_high") - pl.col("interval_low")) / pl.col("predicted")).alias("w"),
    )
    calibration = dict(zip(widths["fold"], widths["calibration_wards"], strict=True))

    def row(part: pl.DataFrame, district: str, fold: int | None) -> dict[str, object]:
        below, above = int(part["is_below"].sum()), int(part["is_above"].sum())
        return {
            "district_code": district,
            "fold": fold,
            "wards": part.height,
            "calibration_wards": None if fold is None else calibration[fold],
            "width_log": None if fold is None else float(part["width_log"][0]),
            "coverage": 1 - (below + above) / part.height,
            "below": below,
            "above": above,
            "median_width_pct": float(part["w"].median()),  # type: ignore[arg-type]
        }

    rows = []
    for fold in sorted(joined["fold"].unique().to_list()):
        part = joined.filter(pl.col("fold") == fold)
        codes = part["district_code"].unique().to_list()
        if len(codes) != 1:
            raise ConformalError(f"fold {fold} holds {len(codes)} districts, expected one")
        rows.append(row(part, codes[0], fold))
    rows.append(row(joined, "All", None))
    return pl.DataFrame(rows, schema=COVERAGE_COLUMNS)


def coverage_markdown(coverage: pl.DataFrame, level: float = LEVEL) -> str:
    """The coverage table and the sentences that must stand beside it (checklist C6, C7)."""
    pct = f"{100 * level:.0f}%"
    lines = [
        f"| District | Fold | Wards | Calibration wards | Interval, times the estimate "
        f"| Coverage of the {pct} interval | Below the interval | Above the interval "
        "| Median width, % of the estimate |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in coverage.iter_rows(named=True):
        if r["fold"] is None:
            fold = calibration = interval = ""
        else:
            fold, calibration = str(r["fold"]), str(r["calibration_wards"])
            q = r["width_log"]
            interval = f"{math.exp(-q):.2f} to {math.exp(q):.2f}"
        lines.append(
            f"| {r['district_code']} | {fold} | {r['wards']} | {calibration} | {interval} "
            f"| {100 * r['coverage']:.1f}% | {r['below']} | {r['above']} "
            f"| {100 * r['median_width_pct']:.0f}% |"
        )
    overall = coverage.filter(pl.col("fold").is_null()).row(0, named=True)
    districts = coverage.filter(pl.col("fold").is_not_null())
    low, high = COVERAGE_TARGET
    inside = low <= overall["coverage"] <= high
    verdict = "inside" if inside else "outside"
    smallest = int(districts["wards"].min())  # type: ignore[arg-type]
    return "\n".join(
        [
            *lines,
            "",
            f"Coverage of the {pct} interval over all {overall['wards']} wards is "
            f"{100 * overall['coverage']:.1f}%, {verdict} the {100 * low:.0f} to "
            f"{100 * high:.0f}% target (decision M11). It was measured in held-out districts: "
            "each district's width comes only from the other five, through models that never "
            "saw it. Per-district coverage has no mark of its own (decision M22).",
            "",
            f"With {districts.height} districts these coverage figures are rough. Any two "
            f"districts share {districts.height - 2} of their {districts.height - 1} "
            f"calibration districts, and in the smallest district ({smallest} wards) one ward "
            f"moves coverage by {100 / smallest:.1f} points.",
            "",
            "The interval covers model error only. It does not cover uncertainty in Stats SA's "
            "ward figures or in the census itself.",
        ]
    )


# Running on the stored files ---------------------------------------------------------------


def _stored_estimates(scheme: str, hashes: Mapping[str, str]) -> pl.DataFrame:
    """T3.0's stored predictions, only if they came from the same data and folds."""
    path = config.PROCESSED_DIR / "predictions" / f"gbm_{scheme}.parquet"
    meta_path = path.with_suffix(".meta.json")
    if not path.is_file() or not meta_path.is_file():
        raise ConformalError(f"no model predictions for {scheme}: run `wardpop train --model gbm`")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    stale = [key for key, value in hashes.items() if meta.get(key) != value]
    if stale:
        raise ConformalError(
            f"model predictions for {scheme} were made from other data ({', '.join(stale)})"
        )
    return pl.read_parquet(path)


def _check_same_estimates(stored: pl.DataFrame, recomputed: pl.DataFrame) -> None:
    """The stored estimates must be what the code and settings give now."""
    a = stored.select("ward_id", "fold", "predicted").sort("ward_id")
    b = recomputed.select("ward_id", "fold", "predicted").sort("ward_id")
    same_rows = a["ward_id"].equals(b["ward_id"]) and a["fold"].equals(b["fold"])
    if not same_rows or any(
        abs(x - y) > 1e-9 * y for x, y in zip(a["predicted"], b["predicted"], strict=True)
    ):
        raise ConformalError(
            "the stored model predictions differ from what the pilot model gives now: "
            "find out why before rerunning `wardpop train --model gbm`"
        )


def _district_codes() -> pl.DataFrame:
    from wardpop.validation.folds import read_folds

    return read_folds().select("ward_id", "district_code")


def run_intervals(
    scheme: str = SCHEME, track: bool = True
) -> tuple[pl.DataFrame, dict[str, object], Path]:
    """Widths, intervals and coverage for the pilot wards, written and logged."""
    if scheme != SCHEME:
        raise ConformalError(f"pilot intervals are for the {SCHEME} scheme only (decision M12)")
    table = baselines.load_table(scheme, columns=MODEL_FEATURES)
    hashes = gbm.data_hashes()
    stored = _stored_estimates(scheme, hashes)
    recomputed, used = gbm.out_of_fold(table, scheme)
    if used != list(MODEL_FEATURES):
        raise ConformalError("the model was trained on other features than the allow-list")
    _check_same_estimates(stored, recomputed)

    widths, scores = calibrate(table, scheme)
    frame = (
        attach_intervals(stored.select("ward_id", "fold", "predicted"), widths)
        .with_columns(
            pl.lit(2020, dtype=pl.Int16).alias("boundary_year"),
            pl.lit(scheme).alias("scheme"),
            pl.lit(gbm.MODEL_NAME).alias("model"),
            pl.lit(LEVEL).alias("level"),
        )
        .select(*schemas.MODEL_INTERVALS.columns)
        .sort("ward_id")
    )
    intervals: pl.DataFrame = schemas.MODEL_INTERVALS.validate(frame)
    calibration: pl.DataFrame = schemas.CALIBRATION_SCORES.validate(
        scores.with_columns(
            pl.lit(2020, dtype=pl.Int16).alias("boundary_year"), pl.lit(scheme).alias("scheme")
        ).select(*schemas.CALIBRATION_SCORES.columns)
    )
    if intervals.height != table.height:
        raise ConformalError(f"{intervals.height} intervals for {table.height} wards")
    coverage = coverage_table(intervals, table, widths, _district_codes())
    overall = coverage.filter(pl.col("fold").is_null()).row(0, named=True)

    meta: dict[str, object] = {
        "written": datetime.date.today().isoformat(),
        "scheme": scheme,
        "wards": intervals.height,
        "level": LEVEL,
        "coverage_target": list(COVERAGE_TARGET),
        "lightgbm_version": lgb.__version__,
        "params": dict(config.PILOT_LGBM_PARAMS),
        "rounds": config.PILOT_LGBM_ROUNDS,
        **hashes,
        "estimates_sha256": baselines._sha256(
            config.PROCESSED_DIR / "predictions" / f"gbm_{scheme}.parquet"
        ),
        "conformal_code_sha256": baselines._sha256(Path(__file__)),
        "widths": widths.to_dicts(),
        "coverage": coverage.to_dicts(),
    }
    if track:
        from wardpop.models.tracking import log_run

        per_fold = coverage.filter(pl.col("fold").is_not_null())
        metrics = {
            "coverage": float(overall["coverage"]),
            "median_width_pct": float(overall["median_width_pct"]),
        }
        for r in per_fold.iter_rows(named=True):
            metrics[f"coverage_fold_{r['fold']}"] = float(r["coverage"])
            metrics[f"width_log_fold_{r['fold']}"] = float(r["width_log"])
        meta["mlflow_run_id"] = log_run(
            run_name=f"pilot-intervals-{scheme}",
            params={
                **dict(config.PILOT_LGBM_PARAMS),
                "rounds": config.PILOT_LGBM_ROUNDS,
                "level": LEVEL,
            },
            tags={"scheme": scheme, "task": "T4.0", **hashes},
            metrics=metrics,
            documents={"coverage": {"rows": coverage.to_dicts()}},
        )
    # Written only after tracking succeeded, so the files and the meta never disagree.
    out_dir = config.PROCESSED_DIR / "predictions"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"intervals_{scheme}.parquet"
    intervals.write_parquet(path)
    calibration.write_parquet(out_dir / f"intervals_{scheme}_calibration.parquet")
    path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return coverage, meta, path
