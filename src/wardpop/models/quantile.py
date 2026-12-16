"""National prediction intervals: conformalized quantile regression (task T4.1).

Decisions M11, M12, M27 and M28. Every setting is in `config.py` and is pinned by one SHA-256
(`method_sha256`); the run refuses any other.

What an interval is. Each ward gets a 50%, an 80% and a 90% interval around its national model
estimate (T3.2, out-of-fold). A 90% interval is meant to contain Stats SA's figure for about 9
wards in 10. Everything below happens in log density, ln(people / ward area), the model's
target (M1); the ward area cancels in a difference, so a log density error is a log
population error.

How, for outer fold k of a grouped scheme and one level L with quantiles a and b:

1. Band. Two LightGBM models with the quantile loss, at a and b, are trained on every fold
   except k and predict k's wards. Per ward the two predictions are sorted into low and high,
   so a crossed pair never gives an inverted band.
2. Calibration scores. For each other fold j of the same scheme, two quantile models trained
   on the folds other than k and j predict j's wards. The score of a ward with log density y
   is max(low - y, y - high): how far y lies outside its band, negative when inside. No model
   behind a score saw k, j or the ward it scores, and no scored ward shares a district with k
   (M12). The outer out-of-fold residuals of T3.2 are never read: those models trained on k.
3. Adjustment. Q is the k-th smallest of the n pooled scores from all wards outside k, with
   k = ceil((n + 1) x L), each ward counted once (`conformal.conformal_rank`). This is the
   split-conformal rank rule; the scores may be negative, so a band that was too wide shrinks.
4. Interval. low - Q to high + Q. If that is empty (Q below minus half the band), both ends
   become the band's midpoint. Then an end is moved out to the T3.2 estimate where the
   estimate lies outside, so every estimate sits inside its own interval (W2, checklist C5).
   Neither step ever narrows an interval. Back in people: ward area times exp of each end.

Each level has its own models and its own Q, so a ward's 50% interval need not lie inside its
80% one. Quantile models are usually too narrow on districts they never saw; Q measures by how
much on held-out folds and corrects it. Coverage is measured in held-out folds and reported as
measured (M11): districts are not exchangeable, so the conformal guarantee does not hold.

Before any band is fitted, the run reproduces every stored T3.2 estimate to a relative 1e-9 by
refitting each outer fold's stored winning setting, as M22 does for the pilot.

`random_5fold` gets no interval: its folds split every district, so no calibration ward could
avoid the districts of the wards it covers.
"""

import datetime
import hashlib
import inspect
import json
import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import lightgbm as lgb
import numpy as np
import polars as pl

from wardpop import config, schemas
from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.evaluate import errors, typology
from wardpop.models import baselines, conformal, gbm, tuning
from wardpop.models.baselines import TARGET
from wardpop.models.conformal import ConformalError, conformal_rank

OUTPUT_STEM = "intervals_national"
COVERAGE_TARGET: tuple[float, float] = conformal.COVERAGE_TARGET  # 88 to 92%, the 90% level (M11)
REPRODUCE_TOLERANCE = 1e-9  # relative, against the stored T3.2 estimates (as M22)
MIN_PUBLIC_WARDS = errors.MIN_PUBLIC_WARDS  # the M25 rule, 30 wards
HEADLINE_LEVEL = 0.9  # the only level with a target (M11)
# The rules this module implements, in words. They enter the method hash with the settings.
SCORE = (
    "max(low - y, y - high); low and high the sorted quantile predictions, y = ln(people / area)"
)
RANK_RULE = "k-th smallest of the n pooled scores, k = ceil((n + 1) x level), each ward once"
GROUPING = (
    "one adjustment per outer fold and level, from every ward outside the fold, each predicted "
    "by an inner model trained on the scheme's folds other than the covered fold and its own"
)
INTERVAL_RULE = (
    "low - Q to high + Q in log density; if empty, both ends at the band midpoint; then each end "
    "moved out to the T3.2 estimate where it lies outside; never narrowed"
)
PUBLICATION_RULE = (
    "M25: settlement types under 30 wards are pooled; if that pool, any fold, province or "
    "settlement-type group, the Western Cape or the wards outside it hold fewer than 30 wards, "
    "or a province holds a single municipality, the private files are written, no breakdown "
    "row goes into results.md and the command stops for Ubayd; otherwise every breakdown is "
    "published (M27)"
)
HELD_OUT = {"district_5fold": "districts", "province_lopo": "provinces"}
SCHEME_LABELS = {
    "district_5fold": "National intervals, district-grouped 5-fold (primary)",
    "province_lopo": "National intervals, leave one province out",
}
OUTSIDE_LABEL = "Outside the Western Cape"
ALL_LABEL = "All wards"

# alpha -> predicted log density, one value per row given
BandPredictor = Callable[[pl.DataFrame], dict[float, list[float]]]
BandFitter = Callable[[pl.DataFrame], BandPredictor]


class IntervalError(ValueError):
    """The national intervals cannot be computed on these inputs, or a split would leak."""


# The fixed method ---------------------------------------------------------------------------

# Set only by tests: lets `run_national_intervals` take a stand-in band fitter. Published
# intervals come from the fixed quantile LightGBM alone (M28).
ALLOW_TEST_FITTER = False


def _source_sha256(function: Callable[..., object]) -> str:
    """SHA-256 of a function's source, newlines normalised, so any checkout gives the same."""
    text = inspect.getsource(function).replace("\r\n", "\n")
    return hashlib.sha256(text.encode()).hexdigest()


def method_document() -> dict[str, object]:
    """Everything decision M28 fixes, as plain data."""
    return {
        "schemes": list(config.NATIONAL_INTERVAL_SCHEMES),
        "levels": list(config.NATIONAL_INTERVAL_LEVELS),
        "quantiles": {
            str(level): list(pair) for level, pair in config.NATIONAL_INTERVAL_QUANTILES.items()
        },
        "params": dict(config.NATIONAL_INTERVAL_PARAMS),
        "rounds": config.NATIONAL_INTERVAL_ROUNDS,
        "score": SCORE,
        "rank_rule": RANK_RULE,
        # The rank rule as code: any change to `conformal_rank` or its slack changes the hash.
        "rank_code_sha256": _source_sha256(conformal_rank),
        "rank_slack": conformal._RANK_SLACK,
        "grouping": GROUPING,
        "interval_rule": INTERVAL_RULE,
        "reproduce_tolerance": REPRODUCE_TOLERANCE,
        "coverage_target": list(COVERAGE_TARGET),
        "target_level": HEADLINE_LEVEL,
        "publication_rule": PUBLICATION_RULE,
        "min_public_wards": MIN_PUBLIC_WARDS,
    }


def method_sha256() -> str:
    text = json.dumps(method_document(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def alphas(levels: Sequence[float] = config.NATIONAL_INTERVAL_LEVELS) -> tuple[float, ...]:
    """Every quantile the levels need, in order."""
    return tuple(sorted({a for level in levels for a in config.NATIONAL_INTERVAL_QUANTILES[level]}))


def lightgbm_band(train: pl.DataFrame) -> BandPredictor:
    """One quantile LightGBM per alpha, with the fixed settings and rounds (M28)."""
    boosters = {
        a: gbm.fit_fold(
            train, {**config.NATIONAL_INTERVAL_PARAMS, "alpha": a}, config.NATIONAL_INTERVAL_ROUNDS
        )
        for a in alphas()
    }

    def predict(rows: pl.DataFrame) -> dict[float, list[float]]:
        if TARGET in rows.columns:
            raise IntervalError("rows to predict must not carry the population column")
        matrix = gbm._matrix(rows)
        out: dict[float, list[float]] = {}
        for a, booster in boosters.items():
            if booster.feature_name() != list(MODEL_FEATURES):
                raise IntervalError("a quantile model was trained on other features than the list")
            out[a] = np.asarray(booster.predict(matrix), dtype=float).tolist()
        return out

    return predict


# Scores, rank and interval, by hand -------------------------------------------------------


def sorted_band(
    predicted: Mapping[float, Sequence[float]], level: float
) -> tuple[list[float], list[float]]:
    """The level's two quantile predictions per row, sorted into low and high."""
    a, b = config.NATIONAL_INTERVAL_QUANTILES[level]
    pairs = list(zip(predicted[a], predicted[b], strict=True))
    return [min(x, y) for x, y in pairs], [max(x, y) for x, y in pairs]


def cqr_scores(low: Sequence[float], high: Sequence[float], actual: Sequence[float]) -> list[float]:
    """max(low - y, y - high) per row: distance outside the band, negative inside it."""
    return [max(lo - y, y - hi) for lo, hi, y in zip(low, high, actual, strict=True)]


def cqr_quantile(scores: Sequence[float], level: float) -> float:
    """The k-th smallest score, k = ceil((n + 1) x level). Scores may be negative."""
    values = sorted(scores)
    for value in values:
        if not math.isfinite(value):
            raise IntervalError(f"scores must be finite, got {value}")
    try:
        k = conformal_rank(len(values), level)
    except ConformalError as err:
        raise IntervalError(str(err)) from err
    return values[k - 1]


def interval_ends(
    band_low: float, band_high: float, adjustment: float, estimate: float, area: float
) -> tuple[float, float, bool, bool]:
    """One ward's interval in people, and whether it collapsed and whether it was widened.

    The same rule as `attach_intervals`, one ward at a time, for reading and for tests.
    """
    low, high = band_low - adjustment, band_high + adjustment
    collapsed = low > high
    if collapsed:
        low = high = (band_low + band_high) / 2
    people_low, people_high = area * math.exp(low), area * math.exp(high)
    widened = estimate < people_low or estimate > people_high
    return min(people_low, estimate), max(people_high, estimate), collapsed, widened


# Splits -------------------------------------------------------------------------------------


def _check_apart(covered: pl.DataFrame, used: pl.DataFrame, what: str) -> None:
    """Refuse a set that shares a ward or a district with `covered`."""
    wards = set(covered["ward_id"].to_list()) & set(used["ward_id"].to_list())
    if wards:
        raise IntervalError(f"{what} holds {len(wards)} wards it must not see")
    districts = set(covered["district_code"].to_list()) & set(used["district_code"].to_list())
    if districts:
        raise IntervalError(f"{what} holds districts it must not see: {sorted(districts)}")


def _folds(rows: pl.DataFrame, scheme: str) -> list[int]:
    folds: list[int] = sorted(rows[scheme].unique().to_list())
    if len(folds) < 3:
        raise IntervalError(f"{scheme}: need at least three folds, found {len(folds)}")
    return folds


def _log_density(rows: pl.DataFrame) -> list[float]:
    pop, area = rows[TARGET].to_list(), rows["ward_area_km2"].to_list()
    if any(p <= 0 for p in pop) or any(a <= 0 for a in area):
        raise IntervalError("population and ward area must be above 0 for a log density")
    return [math.log(p / a) for p, a in zip(pop, area, strict=True)]


def _band_frame(
    target: pl.DataFrame,
    fold_column: str,
    predicted: Mapping[float, Sequence[float]],
    levels: Sequence[float],
) -> pl.DataFrame:
    parts = []
    for level in levels:
        low, high = sorted_band(predicted, level)
        parts.append(
            pl.DataFrame(
                {
                    "ward_id": target["ward_id"],
                    "fold": target[fold_column].cast(pl.Int8),
                    "level": pl.Series([level] * target.height, dtype=pl.Float64),
                    "band_low_log_density": pl.Series(low, dtype=pl.Float64),
                    "band_high_log_density": pl.Series(high, dtype=pl.Float64),
                }
            )
        )
    return pl.concat(parts)


def outer_bands(
    table: pl.DataFrame,
    scheme: str,
    fit: BandFitter = lightgbm_band,
    levels: Sequence[float] = config.NATIONAL_INTERVAL_LEVELS,
) -> pl.DataFrame:
    """Each fold's band, from quantile models trained on every other fold."""
    rows = table.drop_nulls(scheme)
    parts = []
    for fold in _folds(rows, scheme):
        train = rows.filter(pl.col(scheme) != fold)
        held_out = rows.filter(pl.col(scheme) == fold).sort("ward_id")
        _check_apart(held_out, train, "an outer training set")
        predict = fit(train.select("ward_id", TARGET, *MODEL_FEATURES))
        predicted = predict(held_out.select("ward_id", *MODEL_FEATURES))
        parts.append(_band_frame(held_out, scheme, predicted, levels))
    return pl.concat(parts).sort("level", "ward_id")


def calibration_scores(
    table: pl.DataFrame,
    scheme: str,
    covered: int,
    fit: BandFitter = lightgbm_band,
    levels: Sequence[float] = config.NATIONAL_INTERVAL_LEVELS,
) -> pl.DataFrame:
    """The scores that set fold `covered`'s adjustments: inner leave-one-fold-out over the rest.

    For each other fold j, quantile models trained on every fold except `covered` and j predict
    j's wards, and each ward is scored once per level.
    """
    rows = table.drop_nulls(scheme)
    folds = _folds(rows, scheme)
    if covered not in folds:
        raise IntervalError(f"{scheme}: no fold {covered}")
    covered_rows = rows.filter(pl.col(scheme) == covered)
    parts = []
    for inner in (f for f in folds if f != covered):
        train = rows.filter(~pl.col(scheme).is_in([covered, inner]))
        target = rows.filter(pl.col(scheme) == inner).sort("ward_id")
        _check_apart(covered_rows, train, "an inner training set (the covered fold)")
        _check_apart(target, train, "an inner training set (the fold it predicts)")
        _check_apart(covered_rows, target, "a calibration set")
        predict = fit(train.select("ward_id", TARGET, *MODEL_FEATURES))
        predicted = predict(target.select("ward_id", *MODEL_FEATURES))
        bands = _band_frame(target, scheme, predicted, levels)
        actual = _log_density(target)
        parts.append(
            bands.with_columns(
                pl.lit(covered, dtype=pl.Int8).alias("calibrates_fold"),
                pl.Series("actual_log_density", actual * len(levels), dtype=pl.Float64),
            )
        )
    scored = pl.concat(parts).with_columns(
        pl.max_horizontal(
            pl.col("band_low_log_density") - pl.col("actual_log_density"),
            pl.col("actual_log_density") - pl.col("band_high_log_density"),
        ).alias("score")
    )
    return scored.select(
        "ward_id",
        "fold",
        "calibrates_fold",
        "level",
        "band_low_log_density",
        "band_high_log_density",
        "actual_log_density",
        "score",
    ).sort("level", "ward_id")


@dataclass(frozen=True)
class Calibrated:
    bands: pl.DataFrame  # ward_id, fold, level, band ends (outer models)
    scores: pl.DataFrame  # every calibration score, for every covered fold
    adjustments: pl.DataFrame  # fold, level, calibration_wards, adjustment_log


def calibrate(
    table: pl.DataFrame,
    scheme: str,
    fit: BandFitter = lightgbm_band,
    levels: Sequence[float] = config.NATIONAL_INTERVAL_LEVELS,
) -> Calibrated:
    """Bands, scores and one adjustment per fold and level."""
    rows = table.drop_nulls(scheme)
    adjustments, scores = [], []
    for fold in _folds(rows, scheme):
        part = calibration_scores(rows, scheme, fold, fit, levels)
        outside = rows.filter(pl.col(scheme) != fold).height
        for level in levels:
            values = part.filter(pl.col("level") == level)["score"].to_list()
            if len(values) != outside:
                raise IntervalError(
                    f"fold {fold}: {len(values)} scores for {outside} wards outside it"
                )
            adjustments.append(
                {
                    "fold": fold,
                    "level": level,
                    "calibration_wards": len(values),
                    "adjustment_log": cqr_quantile(values, level),
                }
            )
        scores.append(part)
    frame = pl.DataFrame(
        adjustments,
        schema={
            "fold": pl.Int8,
            "level": pl.Float64,
            "calibration_wards": pl.Int64,
            "adjustment_log": pl.Float64,
        },
    )
    return Calibrated(
        bands=outer_bands(rows, scheme, fit, levels),
        scores=pl.concat(scores).sort("calibrates_fold", "level", "ward_id"),
        adjustments=frame,
    )


def attach_intervals(estimates: pl.DataFrame, calibrated: Calibrated) -> pl.DataFrame:
    """Intervals in people for `ward_id`, `fold`, `predicted`, `ward_area_km2` (rule above)."""
    joined = calibrated.bands.join(
        estimates.select(
            "ward_id", pl.col("fold").alias("estimate_fold"), "predicted", "ward_area_km2"
        ),
        on="ward_id",
        how="left",
        validate="m:1",
    ).join(calibrated.adjustments, on=["fold", "level"], how="left", validate="m:1")
    for column in ("predicted", "adjustment_log"):
        if joined[column].null_count():
            raise IntervalError(f"{joined[column].null_count()} ward intervals have no {column}")
    if (joined["fold"] != joined["estimate_fold"]).any():
        raise IntervalError("a ward's band comes from another fold than its estimate")
    low = pl.col("band_low_log_density") - pl.col("adjustment_log")
    high = pl.col("band_high_log_density") + pl.col("adjustment_log")
    middle = (pl.col("band_low_log_density") + pl.col("band_high_log_density")) / 2
    area = pl.col("ward_area_km2")
    return (
        joined.with_columns((low > high).alias("collapsed"))
        .with_columns(
            (area * pl.when(pl.col("collapsed")).then(middle).otherwise(low).exp()).alias("_low"),
            (area * pl.when(pl.col("collapsed")).then(middle).otherwise(high).exp()).alias("_high"),
        )
        .with_columns(
            (
                (pl.col("predicted") < pl.col("_low")) | (pl.col("predicted") > pl.col("_high"))
            ).alias("widened"),
            pl.min_horizontal("_low", "predicted").alias("interval_low"),
            pl.max_horizontal("_high", "predicted").alias("interval_high"),
        )
        .drop("_low", "_high", "estimate_fold")
        .sort("level", "ward_id")
    )


# Coverage -----------------------------------------------------------------------------------


def _summary(part: pl.DataFrame) -> dict[str, object]:
    below, above = int(part["is_below"].sum()), int(part["is_above"].sum())
    return {
        "wards": part.height,
        "covered": part.height - below - above,
        "below": below,
        "above": above,
        "coverage": (part.height - below - above) / part.height,
        "coverage_before_widening": int(part["is_covered_before"].sum()) / part.height,
        "median_width_pct": float(part["width"].median()),  # type: ignore[arg-type]
    }


def pooled_types(types: pl.Series, min_wards: int = MIN_PUBLIC_WARDS) -> pl.Series | None:
    """Settlement types with the small ones pooled (M25), or None if the pool is too small."""
    counts = types.value_counts()
    small = set(counts.filter(pl.col("count") < min_wards)[types.name].to_list())
    pooled = int(types.is_in(list(small)).sum())
    if 0 < pooled < min_wards:
        return None
    return pl.Series(
        types.name, [errors.POOLED if t in small else t for t in types.to_list()], dtype=pl.String
    )


COVERAGE_COLUMNS: dict[str, type[pl.DataType]] = {
    "scheme": pl.String,
    "grouping": pl.String,
    "group": pl.String,
    "level": pl.Float64,
    "wards": pl.Int64,
    "covered": pl.Int64,
    "below": pl.Int64,
    "above": pl.Int64,
    "coverage": pl.Float64,
    "coverage_before_widening": pl.Float64,
    "median_width_pct": pl.Float64,
    "calibration_wards": pl.Int64,
    "adjustment_log": pl.Float64,
}


def coverage_table(
    intervals: pl.DataFrame, wards: pl.DataFrame, adjustments: pl.DataFrame, scheme: str
) -> pl.DataFrame:
    """Coverage per grouping, group and level, in that order.

    `wards` has one row per ward: `ward_id`, `actual` (Stats SA's figure), `ward_area_km2`,
    `province_code`, `province` and `settlement_type`. A ward is covered when low <= actual <=
    high, both ends included. Width is (high - low) / estimate. Provinces come in code order,
    settlement types in the fixed order of `typology.SETTLEMENT_TYPES`, never in an order of
    coverage.

    Coverage before widening counts a ward inside low - Q to high + Q alone, before an emptied
    band goes to its midpoint and before an end moves out to the estimate; an emptied band
    covers nothing. Its ends are computed as `attach_intervals` computes them, so it is never
    above the coverage of the published interval, which contains that range.
    """
    from wardpop.validation.folds import PILOT_PROVINCE_CODE

    for column in ("actual", "ward_area_km2", "province_code", "province", "settlement_type"):
        if wards[column].null_count():
            raise IntervalError(f"{wards[column].null_count()} wards have no {column}")
    public = pooled_types(wards["settlement_type"])  # one row per ward, so counts are wards
    if public is not None:
        wards = wards.with_columns(public.alias("public_type"))
    joined = intervals.join(wards, on="ward_id", how="left", validate="m:1")
    if joined["actual"].null_count():
        raise IntervalError(f"{joined['actual'].null_count()} interval rows have no ward row")
    area = pl.col("ward_area_km2")
    low_before = area * (pl.col("band_low_log_density") - pl.col("adjustment_log")).exp()
    high_before = area * (pl.col("band_high_log_density") + pl.col("adjustment_log")).exp()
    joined = joined.with_columns(
        (pl.col("actual") < pl.col("interval_low")).alias("is_below"),
        (pl.col("actual") > pl.col("interval_high")).alias("is_above"),
        ((pl.col("interval_high") - pl.col("interval_low")) / pl.col("predicted")).alias("width"),
        (
            ~pl.col("collapsed")
            & (pl.col("actual") >= low_before)
            & (pl.col("actual") <= high_before)
        ).alias("is_covered_before"),
    )
    adjustment = {(r["fold"], r["level"]): r for r in adjustments.iter_rows(named=True)}
    provinces = wards.select("province_code", "province").unique().sort("province_code")
    present_types = set(wards["settlement_type"].to_list())
    groupings: list[tuple[str, list[tuple[str, pl.Expr]]]] = [
        ("all", [(ALL_LABEL, pl.lit(True))]),
        ("outside_western_cape", [(OUTSIDE_LABEL, pl.col("province_code") != PILOT_PROVINCE_CODE)]),
        (
            "fold",
            [(str(f), pl.col("fold") == f) for f in sorted(joined["fold"].unique().to_list())],
        ),
        ("province", [(p, pl.col("province") == p) for p in provinces["province"].to_list()]),
        (
            "settlement_type",
            [
                (t, pl.col("settlement_type") == t)
                for t in typology.SETTLEMENT_TYPES
                if t in present_types
            ],
        ),
    ]
    if public is not None:
        present = set(public.to_list())
        groupings.append(
            (
                "settlement_type_public",
                [
                    (t, pl.col("public_type") == t)
                    for t in (*typology.SETTLEMENT_TYPES, errors.POOLED)
                    if t in present
                ],
            )
        )
    levels = sorted(set(joined["level"].to_list()))
    rows = []
    for grouping, groups in groupings:
        for group, selected in groups:
            for level in levels:
                part = joined.filter(selected & (pl.col("level") == level))
                if part.height == 0:
                    continue
                extra = adjustment.get((int(group), level)) if grouping == "fold" else None
                rows.append(
                    {
                        "scheme": scheme,
                        "grouping": grouping,
                        "group": group,
                        "level": level,
                        **_summary(part),
                        "calibration_wards": None if extra is None else extra["calibration_wards"],
                        "adjustment_log": None if extra is None else extra["adjustment_log"],
                    }
                )
    validated: pl.DataFrame = schemas.NATIONAL_COVERAGE.validate(
        pl.DataFrame(rows, schema=COVERAGE_COLUMNS)
    )
    return validated


def publication_stops(coverage: pl.DataFrame, wards: pl.DataFrame) -> list[str]:
    """Why no breakdown may go into results.md (M25, which M28 follows). Empty if all may.

    `wards` has one row per ward with `province` and `muni_code`. A group under 30 wards, or a
    province of one municipality, could be singled out, so it stops publication of every
    breakdown, as M25 stops the error tables; the private files are written before this.
    """
    n = MIN_PUBLIC_WARDS
    stops = []
    if coverage.filter(pl.col("grouping") == "settlement_type_public").height == 0:
        stops.append(f"the settlement types under {n} wards hold fewer than {n} wards together")
    for grouping, what in (
        ("fold", "folds"),
        ("province", "provinces"),
        ("settlement_type_public", "settlement-type groups"),
    ):
        small = coverage.filter((pl.col("grouping") == grouping) & (pl.col("wards") < n))
        names = small["group"].unique(maintain_order=True).to_list()
        if names:
            stops.append(f"{len(names)} {what} hold fewer than {n} wards: {', '.join(names)}")
    total = int(coverage.filter(pl.col("grouping") == "all")["wards"][0])
    outside_rows = coverage.filter(pl.col("grouping") == "outside_western_cape")["wards"]
    outside = int(outside_rows[0]) if outside_rows.len() else 0
    if outside < n or total - outside < n:
        stops.append(f"the Western Cape or the wards outside it hold fewer than {n} wards")
    municipalities = wards.group_by("province").agg(pl.col("muni_code").n_unique().alias("n"))
    single = sorted(municipalities.filter(pl.col("n") < 2)["province"].to_list())
    if single:
        stops.append(f"{len(single)} provinces hold a single municipality: {', '.join(single)}")
    return stops


# Running on the stored files ---------------------------------------------------------------


def output_paths(scheme: str) -> tuple[Path, Path, Path, Path]:
    """Intervals, calibration scores, coverage and the meta file of one scheme."""
    out = config.PROCESSED_DIR / "predictions"
    stem = f"{OUTPUT_STEM}_{scheme}"
    path = out / f"{stem}.parquet"
    return (
        path,
        out / f"{stem}_calibration.parquet",
        out / f"{stem}_coverage.parquet",
        path.with_suffix(".meta.json"),
    )


def results_key(scheme: str) -> str:
    """The marker key of a national interval section in docs/results.md."""
    return f"national_intervals:{scheme}"


def reproduce_estimates(
    table: pl.DataFrame, scheme: str, chosen: Mapping[int, tuning.Setting]
) -> pl.DataFrame:
    """The T3.2 estimate of every ward, refitted from each outer fold's stored winner."""
    rows = table.drop_nulls(scheme)
    folds = sorted(rows[scheme].unique().to_list())
    if sorted(chosen) != folds:
        raise IntervalError(f"stored settings for folds {sorted(chosen)}, table has {folds}")
    parts = []
    for fold in folds:
        train = rows.filter(pl.col(scheme) != fold)
        held_out = rows.filter(pl.col(scheme) == fold).sort("ward_id")
        _check_apart(held_out, train, "an outer training set")
        predict = tuning.gbm_fitter(train.select("ward_id", TARGET, *MODEL_FEATURES), chosen[fold])
        parts.append(
            pl.DataFrame(
                {
                    "ward_id": held_out["ward_id"],
                    "fold": held_out[scheme].cast(pl.Int8),
                    "predicted": pl.Series(
                        predict(held_out.select("ward_id", *MODEL_FEATURES)), dtype=pl.Float64
                    ),
                }
            )
        )
    return pl.concat(parts).sort("ward_id")


def check_reproduces(reproduced: pl.DataFrame, stored: pl.DataFrame) -> float:
    """The largest relative difference from the stored estimates, refused above 1e-9."""
    joined = reproduced.join(
        stored.select(
            "ward_id", pl.col("fold").alias("stored_fold"), pl.col("predicted").alias("stored")
        ),
        on="ward_id",
        how="full",
        coalesce=True,
    )
    if joined["predicted"].null_count() or joined["stored"].null_count():
        raise IntervalError("the reproduced wards are not the stored estimates' wards")
    if (joined["fold"] != joined["stored_fold"]).any():
        raise IntervalError("a ward is reproduced in another fold than it was predicted in")
    relative = (joined["predicted"] - joined["stored"]).abs() / joined["stored"]
    worst = float(relative.max() or 0.0)  # type: ignore[arg-type]
    if worst > REPRODUCE_TOLERANCE:
        raise IntervalError(
            f"the code does not reproduce the stored national estimates (relative difference up "
            f"to {worst:.3g}): find out why before computing any interval"
        )
    return worst


def _province_names() -> dict[str, str]:
    groups = errors.load_ward_groups()
    return dict(groups.select("province_code", "province").unique().iter_rows())


def _stored_inputs(scheme: str) -> tuple[pl.DataFrame, dict[int, tuning.Setting], dict[str, str]]:
    """The stored T3.2 estimates, each fold's winning setting and the data hashes, all checked."""
    from wardpop.evaluate.contributions import ContributionsError, chosen_settings

    hashes = gbm.data_hashes()
    try:
        stored = errors.load_predictions(scheme, hashes)
    except errors.ErrorsError as err:
        raise IntervalError(str(err)) from err
    path = config.PROCESSED_DIR / "predictions" / f"{tuning.OUTPUT_STEM}_{scheme}_search.parquet"
    if not path.is_file():
        raise IntervalError(f"no stored search table for {scheme}: rerun the national model")
    search: pl.DataFrame = schemas.NATIONAL_SEARCH.validate(pl.read_parquet(path))
    try:
        chosen = chosen_settings(search.filter(pl.col("scheme") == scheme))
    except ContributionsError as err:
        raise IntervalError(str(err)) from err
    fixed = {s.candidate: s for s in tuning.search_settings()}
    for fold, setting in chosen.items():
        if fixed.get(setting.candidate) != setting:
            raise IntervalError(f"fold {fold}'s stored setting is not in the fixed search (M24)")
    return stored, chosen, hashes


@dataclass(frozen=True)
class IntervalRun:
    coverage: pl.DataFrame
    meta: dict[str, object]
    path: Path


def run_national_intervals(
    scheme: str, track: bool = True, fit: BandFitter | None = None
) -> IntervalRun:
    """Reproduce the estimates, then bands, adjustments, intervals and coverage, written and logged.

    With `fit` left out the fixed quantile LightGBM runs. Another fitter is refused unless a
    test sets `ALLOW_TEST_FITTER`; the meta file says which ran.
    """
    if fit is not None and not ALLOW_TEST_FITTER:
        raise IntervalError(
            "a stand-in band fitter is for tests only: national intervals come from the fixed "
            "quantile LightGBM (decision M28)"
        )
    if scheme not in config.NATIONAL_INTERVAL_SCHEMES:
        raise IntervalError(
            f"national intervals run on {', '.join(config.NATIONAL_INTERVAL_SCHEMES)}, not "
            f"{scheme!r}: random folds split every district, so no calibration ward could avoid "
            "the districts it covers (decision M28)"
        )
    sha = method_sha256()
    if sha != config.NATIONAL_INTERVAL_SHA256:
        raise IntervalError(
            f"the interval method in the code is not the one fixed in decision M28 (hash "
            f"{sha[:12]}, fixed {config.NATIONAL_INTERVAL_SHA256[:12]})"
        )
    if typology.rules_sha256() != typology.RULES_SHA256:
        raise IntervalError("the settlement-type rules are not the ones fixed in decision M25")
    stored, chosen, hashes = _stored_inputs(scheme)
    table = tuning.load_national_table(scheme)
    if set(stored["ward_id"].to_list()) != set(table.drop_nulls(scheme)["ward_id"].to_list()):
        raise IntervalError("the stored estimates cover other wards than the features table")

    # 1. The estimate the intervals surround, reproduced before any width (as M22).
    started = time.perf_counter()
    worst = check_reproduces(reproduce_estimates(table, scheme, chosen), stored)

    # 2. Bands, scores and adjustments.
    fits = 0
    band = lightgbm_band if fit is None else fit

    def counted(train: pl.DataFrame) -> BandPredictor:
        nonlocal fits
        fits += 1
        return band(train)

    calibrated = calibrate(table, scheme, counted)
    estimates = stored.select("ward_id", "fold", "predicted").join(
        table.select("ward_id", "ward_area_km2"), on="ward_id", how="left", validate="1:1"
    )
    keys = (pl.lit(2020, dtype=pl.Int16).alias("boundary_year"), pl.lit(scheme).alias("scheme"))
    intervals: pl.DataFrame = schemas.NATIONAL_INTERVALS.validate(
        attach_intervals(estimates, calibrated)
        .with_columns(*keys, pl.lit(gbm.MODEL_NAME).alias("model"))
        .select(*schemas.NATIONAL_INTERVALS.columns)
    )
    levels = config.NATIONAL_INTERVAL_LEVELS
    if intervals.height != len(levels) * stored.height:
        raise IntervalError(f"{intervals.height} interval rows for {stored.height} wards")
    calibration: pl.DataFrame = schemas.NATIONAL_CALIBRATION.validate(
        calibrated.scores.with_columns(*keys).select(*schemas.NATIONAL_CALIBRATION.columns)
    )
    seconds = time.perf_counter() - started

    # 3. Coverage against Stats SA's figures.
    try:
        types = typology.classify(table.select("ward_id", "boundary_year", *typology.INPUTS))
        names = _province_names()
    except (typology.TypologyError, errors.ErrorsError) as err:
        raise IntervalError(str(err)) from err
    unnamed = set(table["province_code"].to_list()) - set(names)
    if unnamed:
        raise IntervalError(f"province codes with no name in the ward table: {sorted(unnamed)}")
    wards = (
        table.select(
            "ward_id", pl.col(TARGET).alias("actual"), "ward_area_km2", "province_code", "muni_code"
        )
        .with_columns(
            pl.col("province_code").replace_strict(names, return_dtype=pl.String).alias("province")
        )
        .join(types.select("ward_id", "settlement_type"), on="ward_id", how="left", validate="1:1")
    )
    coverage = coverage_table(intervals, wards, calibrated.adjustments, scheme)
    counts = {
        str(level): {
            "collapsed": int(intervals.filter(pl.col("level") == level)["collapsed"].sum()),
            "widened": int(intervals.filter(pl.col("level") == level)["widened"].sum()),
        }
        for level in levels
    }
    stops = publication_stops(coverage, wards)
    paths = output_paths(scheme)
    meta: dict[str, object] = {
        "written": datetime.date.today().isoformat(),
        "task": "T4.1",
        "scheme": scheme,
        "wards": stored.height,
        "lightgbm_version": lgb.__version__,
        "method_sha256": sha,
        "method": method_document(),
        "fixed_fitter": fit is None,
        "selected": [{"fold": f, "candidate": s.candidate} for f, s in sorted(chosen.items())],
        "largest_relative_difference_from_stored": worst,
        **hashes,
        "national_predictions_sha256": baselines._sha256(errors.predictions_path(scheme)),
        "national_search_file_sha256": baselines._sha256(
            config.PROCESSED_DIR / "predictions" / f"{tuning.OUTPUT_STEM}_{scheme}_search.parquet"
        ),
        "tuning_code_sha256": errors.tuning_code_sha256(),
        "quantile_code_sha256": baselines._sha256(Path(__file__)),
        "rules_sha256": typology.RULES_SHA256,
        "band_fits": fits,
        "quantile_models": fits * len(alphas()),
        "seconds": round(seconds, 1),
        "adjustments": calibrated.adjustments.to_dicts(),
        "collapsed_and_widened": counts,
        "publication_stops": stops,
        "coverage": coverage.to_dicts(),
    }
    if track:
        from wardpop.models.tracking import log_run

        overall = coverage.filter(pl.col("grouping") == "all")
        metrics: dict[str, float] = {"seconds": seconds, "band_fits": float(fits)}
        for r in overall.iter_rows(named=True):
            tag = f"{round(100 * r['level'])}"
            metrics[f"coverage_{tag}"] = float(r["coverage"])
            metrics[f"coverage_before_widening_{tag}"] = float(r["coverage_before_widening"])
            # The coverage column holds a fraction of the estimate; the metric is in percent.
            metrics[f"median_width_pct_{tag}"] = 100 * float(r["median_width_pct"])
        for r in calibrated.adjustments.iter_rows(named=True):
            metrics[f"adjustment_fold_{r['fold']}_{round(100 * r['level'])}"] = float(
                r["adjustment_log"]
            )
        meta["mlflow_run_id"] = log_run(
            run_name=f"national-intervals-{scheme}",
            params={
                "method_sha256": sha,
                "levels": list(levels),
                "rounds": config.NATIONAL_INTERVAL_ROUNDS,
                "fixed_fitter": fit is None,
                **{f"param_{k}": v for k, v in config.NATIONAL_INTERVAL_PARAMS.items()},
            },
            tags={"scheme": scheme, "task": "T4.1", **hashes},
            metrics=metrics,
            documents={"coverage": {"rows": coverage.to_dicts()}, "method": method_document()},
        )
    # Written only after tracking succeeded, so the files and the meta never disagree.
    paths[0].parent.mkdir(parents=True, exist_ok=True)
    intervals.write_parquet(paths[0])
    calibration.write_parquet(paths[1])
    coverage.write_parquet(paths[2])
    paths[3].write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return IntervalRun(coverage, meta, paths[0])


# results.md --------------------------------------------------------------------------------


def _pct(value: float) -> str:
    return f"{100 * value:.1f}%"


def _group_table(
    coverage: pl.DataFrame, grouping: str, label: str, names: Mapping[str, str]
) -> str:
    rows = coverage.filter(pl.col("grouping") == grouping)
    levels = sorted(set(rows["level"].to_list()))
    tags = [f"{round(100 * level)}%" for level in levels]
    fold = grouping == "fold"
    header = [label, "Wards"]
    if fold:
        header += ["Calibration wards", f"Adjustment, log ({' / '.join(tags)})"]
    header += [f"{tag} interval: coverage (below, above)" for tag in tags]
    header.append(f"Coverage before widening ({' / '.join(tags)})")
    header.append(f"Median width, % of the estimate ({' / '.join(tags)})")
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    groups = list(dict.fromkeys(rows["group"].to_list()))
    for group in groups:
        by_level = {
            r["level"]: r for r in rows.filter(pl.col("group") == group).iter_rows(named=True)
        }
        first = by_level[levels[0]]
        cells = [names.get(group, group), str(first["wards"])]
        if fold:
            cells.append(str(first["calibration_wards"]))
            cells.append(" / ".join(f"{by_level[v]['adjustment_log']:+.3f}" for v in levels))
        for level in levels:
            r = by_level[level]
            cells.append(f"{_pct(r['coverage'])} ({r['below']}, {r['above']})")
        cells.append(" / ".join(_pct(by_level[v]["coverage_before_widening"]) for v in levels))
        cells.append(" / ".join(f"{100 * by_level[v]['median_width_pct']:.0f}%" for v in levels))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def width_tail(intervals: pl.DataFrame, level: float = HEADLINE_LEVEL) -> dict[str, float]:
    """Median, 90th and 99th percentile and maximum of the interval width, % of the estimate.

    Width is (high - low) / estimate, as in `coverage_table`. Percentiles are linear
    interpolations over the wards. Checked against `schemas.NATIONAL_WIDTH_TAIL`.
    """
    rows = intervals.filter(pl.col("level") == level)
    if rows.is_empty():
        raise IntervalError(f"the stored intervals have no rows at level {level}")
    width = 100 * (rows["interval_high"] - rows["interval_low"]) / rows["predicted"]
    figures = {
        "median_pct": float(width.median()),  # type: ignore[arg-type]
        "p90_pct": float(width.quantile(0.9, interpolation="linear")),  # type: ignore[arg-type]
        "p99_pct": float(width.quantile(0.99, interpolation="linear")),  # type: ignore[arg-type]
        "max_pct": float(width.max()),  # type: ignore[arg-type]
    }
    schemas.NATIONAL_WIDTH_TAIL.validate(pl.DataFrame({"wards": [rows.height], **figures}))
    return figures


def width_tail_markdown(run: IntervalRun) -> str:
    """The width tail of the stored 90% intervals, as a paragraph for results.md (G8a).

    Not part of `method_document`: it reads the stored intervals and changes none of them.
    """
    intervals = schemas.NATIONAL_INTERVALS.validate(pl.read_parquet(run.path))
    figures = width_tail(intervals)
    wards = intervals.filter(pl.col("level") == HEADLINE_LEVEL).height
    return (
        f"Width of the 90% intervals, as a share of the model estimate, over all {wards} wards: "
        f"median {figures['median_pct']:.0f}%. For 10% of wards the interval is wider than "
        f"{figures['p90_pct']:.0f}% of the estimate, and for 1% wider than "
        f"{figures['p99_pct']:.0f}%. The widest interval is {figures['max_pct'] / 100:.1f} "
        "times as wide as its estimate. The percentiles are interpolated between wards."
    )


def province_table(coverage: pl.DataFrame) -> pl.DataFrame:
    """One row per held-out province for the 90% interval: wards, coverage, median width.

    Rows keep the order of `coverage_table`'s province rows, which is province code order
    (decision W3). Nothing here sorts by coverage or width. `median_width_pct` is a fraction
    of the estimate, as in `coverage_table`.
    """
    rows = coverage.filter((pl.col("grouping") == "province") & (pl.col("level") == HEADLINE_LEVEL))
    if rows.is_empty():
        raise IntervalError("the stored coverage has no province rows at the 90% level")
    table = rows.select(pl.col("group").alias("province"), "wards", "coverage", "median_width_pct")
    validated: pl.DataFrame = schemas.NATIONAL_PROVINCE_TABLE.validate(table)
    return validated


def province_markdown(run: IntervalRun) -> str:
    """The leave one province out table for results.md (G10a, R2 item 1).

    Not part of `method_document`: it reads the stored coverage and changes no interval. Only
    written for the province scheme, where each fold is one held-out province.
    """
    table = province_table(run.coverage)
    lines = [
        "| Held-out province | Wards | 90% interval: coverage | Median width, % of the estimate |",
        "|---|---|---|---|",
    ]
    for row in table.iter_rows(named=True):
        lines.append(
            f"| {row['province']} | {row['wards']} | {_pct(row['coverage'])} | "
            f"{100 * row['median_width_pct']:.0f}% |"
        )
    return "\n".join(lines)


def coverage_markdown(run: IntervalRun) -> str:
    """The coverage tables and the sentences that must stand beside them (checklist C6).

    Refused, with the reasons, when a small group stops publication (M25): then nothing of
    this run goes into results.md, and the private files already written stay as they are.
    """
    meta, coverage = run.meta, run.coverage
    stops = meta["publication_stops"]
    assert isinstance(stops, list)
    if stops:
        raise IntervalError(
            f"no coverage breakdown can go into docs/results.md: {'; '.join(stops)}. "
            "The private files are written, and no row was added to results.md. A small group "
            "could be singled out by subtraction from the published rows, so this stops here "
            "for Ubayd (decision M25)."
        )
    scheme = str(meta["scheme"])
    held = HELD_OUT[scheme]
    overall = coverage.filter(
        (pl.col("grouping") == "all") & (pl.col("level") == HEADLINE_LEVEL)
    ).row(0, named=True)
    low, high = COVERAGE_TARGET
    verdict = "inside" if low <= overall["coverage"] <= high else "outside"
    counts = meta["collapsed_and_widened"]
    assert isinstance(counts, dict)
    levels = sorted(float(k) for k in counts)
    tags = " / ".join(f"{round(100 * v)}%" for v in levels)
    collapsed = " / ".join(str(counts[str(v)]["collapsed"]) for v in levels)
    widened = " / ".join(str(counts[str(v)]["widened"]) for v in levels)
    type_names = {**typology.TYPE_LABELS, errors.POOLED: errors.POOLED_LABEL}
    parts = [
        f"{SCHEME_LABELS[scheme]}. Out-of-fold 50%, 80% and 90% intervals for all "
        f"{meta['wards']} wards, around the national model estimates above, by conformalized "
        "quantile regression (decision M28). Coverage counts a ward when Stats SA's figure lies "
        "inside its interval, ends included. It was measured in held-out "
        f"{held}: no model behind a ward's interval or its fold's adjustment trained on the "
        "ward's fold.",
        "",
    ]
    parts += [
        _group_table(
            coverage.filter(pl.col("grouping").is_in(["all", "outside_western_cape"])).with_columns(
                pl.lit("overall").alias("grouping")
            ),
            "overall",
            "Scope",
            {},
        ),
        "",
    ]
    for grouping, label, names in (
        ("fold", "Fold", {}),
        ("province", "Province", {}),
        ("settlement_type_public", "Settlement type", type_names),
    ):
        parts += [_group_table(coverage, grouping, label, names), ""]
    parts += [
        f"Coverage of the 90% interval over all {overall['wards']} wards is "
        f"{_pct(overall['coverage'])}, {verdict} the {100 * low:.0f} to {100 * high:.0f}% target "
        "(decision M11). It is published as measured (decision M27). The 50% and 80% intervals "
        "and every breakdown have no mark.",
        "",
        "Each level has its own quantile models and its own adjustment, so a ward's narrower "
        "interval need not lie inside its wider one. Adjustments are in log density; above 0 "
        "widens the quantile band, below 0 narrows it.",
        "",
        f"Wards whose band a negative adjustment emptied, set to its midpoint ({tags}): "
        f"{collapsed}. Wards with an end moved out to the estimate ({tags}): {widened}. "
        "Coverage before widening counts a ward inside the adjusted band alone, before either "
        "step, with an emptied band covering no ward. Both steps only widen an interval, so the "
        "published coverage is never below it.",
        "",
    ]
    if scheme == "province_lopo":
        parts += ["Each fold here is one province, so the fold rows repeat the province rows.", ""]
        parts += [
            "Per held-out province, 90% interval only, in province code order. Each row is "
            "scored with no ward of that province used to train or adjust its intervals. "
            "The rows are not ranked.",
            "",
            province_markdown(run),
            "",
        ]
    parts += [width_tail_markdown(run), ""]
    parts += [
        "The interval covers model error only. It does not cover uncertainty in Stats SA's "
        "ward figures or in the census itself. A difference between a model estimate and "
        "Stats SA's figure shows that two methods disagree. It does not show which is closer.",
    ]
    return "\n".join(parts)


def overall_coverage(run: IntervalRun, level: float = HEADLINE_LEVEL) -> float:
    row = run.coverage.filter((pl.col("grouping") == "all") & (pl.col("level") == level))
    return float(row["coverage"][0])
